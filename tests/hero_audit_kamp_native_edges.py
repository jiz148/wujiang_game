"""R207 native Lightning Chain and Thunder Seal in small formal battles."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class KampNativeEdges(MirrorCommonAudit):
    def arena(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=16, height=12)
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, xy in pieces:
            board.add_unit(unit, Position(*xy))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])
        return board

    @staticmethod
    def outcome(**record):
        atomic_json(Path('outcome.json'), record)

    def chain(self, actor, *units):
        return self.skill(actor, 'kamp_chain_lightning', target_unit_ids=[unit.unit_id for unit in units])

    @staticmethod
    def healthy(units):
        for unit in units:
            unit.current_hp = unit.max_health = 16
            unit.current_mana = 0
            unit.base_stats.defense = 2

    @staticmethod
    def strike(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def real_five_hops_reject_geometric_and_repeat_violations_and_transfer_two_mana(self):
        kamp, witness = create_hero('excel_r207', 1), create_hero('bard', 1)
        foes = [create_hero('excel_r162', 2) for _ in range(6)]
        board = self.arena([(kamp, (2, 5)), (witness, (2, 6)),
                            *((unit, (4+2*i, 5)) for i, unit in enumerate(foes))],
                           (kamp, *foes, witness))
        self.healthy((kamp, witness, *foes))
        kamp.current_mana = 1
        given = (3, 2, 1.5, 0, 3, 4)
        for unit, mana in zip(foes, given):
            unit.current_mana = mana
        chain = kamp.get_skill('kamp_chain_lightning')
        initial = (kamp.current_mana, chain.uses_this_turn, [u.current_hp for u in foes])
        refusals = {}
        for label, path in (('six', foes), ('repeat', [foes[0], foes[0]]),
                            ('outside_previous_5x5', [foes[0], foes[2]]),
                            ('friendly', [foes[0], witness]), ('first_out_of_range', [foes[2]])):
            with self.assertRaises(ActionError) as raised:
                board.perform_action(self.chain(kamp, *path))
            refusals[label] = str(raised.exception)
            self.assertEqual((kamp.current_mana, chain.uses_this_turn, [u.current_hp for u in foes]), initial)
        path = self.chain(kamp, *foes[:5])
        self.assertEqual(board.build_queued_action(path).target_unit_ids, [foes[0].unit_id])
        board.perform_action(path)
        self.assertEqual((kamp.current_mana, chain.uses_this_turn), (0, 1))
        seen = []
        while board.pending_chain is not None:
            pending = board.pending_chain.queued_action
            index = pending.payload.get('kamp_index')
            if index is not None and (index, tuple(pending.target_unit_ids)) not in seen:
                seen.append((index, tuple(pending.target_unit_ids)))
            board.perform_action({'type': 'chain_skip'})
        self.settle(board)
        with self.assertRaises(ActionError):
            board.perform_action(path)
        actual_hp = [u.current_hp for u in foes]
        actual_mana = [u.current_mana for u in foes]
        self.outcome(refusals=refusals, windows=seen, foe_hp=actual_hp, foe_mana=actual_mana,
                     caster_mana=kamp.current_mana, caster_hp=kamp.current_hp, bystander_hp=witness.current_hp,
                     once_per_use=chain.uses_this_turn)
        self.assertEqual(actual_hp, [7, 8, 8, 8, 8, 16])
        self.assertEqual(actual_mana, [1, 0, 0, 0, 1, 4])
        self.assertEqual((kamp.current_mana, kamp.current_hp, witness.current_hp, chain.uses_this_turn),
                         (5, 16, 15, 1))

    def selected_short_path_or_native_mid_chain_evasion_stops_extension_and_triggers_once(self):
        def replay(extend):
            kamp, witness, first, evader, last = (create_hero(code, side) for code, side in (
                ('excel_r207', 1), ('bard', 1), ('bard', 2), ('excel_r162', 2), ('bard', 2)))
            board = self.arena([(kamp, (3, 5)), (witness, (3, 4)), (first, (6, 5)),
                                (evader, (8, 5)), (last, (10, 5))],
                               (kamp, first, evader, last, witness))
            self.healthy((kamp, witness, first, evader, last))
            kamp.current_mana, first.current_mana, evader.current_mana, last.current_mana = 1, 2, 1, 3
            targets = (first, evader, last) if extend else (first,)
            board.perform_action(self.chain(kamp, *targets))
            evaded_from = evader.position
            if extend:
                for _ in range(12):
                    pending = board.pending_chain
                    self.assertIsNotNone(pending)
                    if pending.queued_action.payload.get('kamp_index') == 1:
                        break
                    board.perform_action({'type': 'chain_skip'})
                else:
                    self.fail('第二跳未给目标正式反应窗口')
                self.assertEqual(pending.current_unit_id(), evader.unit_id)
                self.assertEqual(pending.queued_action.target_unit_ids, [evader.unit_id])
                self.assertIn('evasion', {option.action_code for option in pending.options_by_unit[evader.unit_id]})
                self.assertEqual((first.current_hp, evader.current_hp, last.current_hp, witness.current_hp),
                                 (8, 16, 16, 16))
                evade = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=9, y=5)
                self.play(board, evade)
                self.assertEqual(evader.position, Position(9, 5))
                self.assertGreater(board.distance_between_units(first, evader), 2)
            else:
                self.settle(board)
                self.assertEqual(evader.position, evaded_from)
            return dict(hp=[unit.current_hp for unit in (first, evader, last, witness)],
                        mana=[unit.current_mana for unit in (first, evader, last, kamp)],
                        landing=evader.position.to_dict(),
                        aftershock_logs=[line for line in board.logs if '雷电余波' in line])

        short = replay(False)
        evaded = replay(True)
        self.outcome(no_extension_selected=short, evasion_cancels_following_links=evaded)
        self.assertEqual(short['hp'], [7, 16, 16, 15])
        self.assertEqual(evaded['hp'], [7, 16, 16, 15])
        self.assertEqual(short['mana'], [0, 1, 3, 2])
        self.assertEqual(evaded['mana'], [0, 0.5, 3, 2])

    def thunder_blocks_only_the_source_for_three_actual_receiver_turns_then_refreshes(self):
        kamp, recipient, ally, reserve = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('excel_r205', 2), ('bard', 1), ('bard', 2)))
        board = self.arena([(kamp, (4, 4)), (recipient, (6, 4)), (ally, (6, 6)), (reserve, (11, 6))],
                           (kamp, reserve, recipient, ally))
        self.healthy((kamp, ally, recipient, reserve))
        kamp.current_mana, recipient.current_mana, ally.current_mana = 2, 2, 5
        seal = kamp.get_skill('kamp_thunder_seal')
        command = self.skill(kamp, seal.code, target_unit_id=recipient.unit_id)
        against_kamp = self.skill(recipient, 'drain_mana', target_unit_id=kamp.unit_id)
        against_ally = self.skill(recipient, 'drain_mana', target_unit_id=ally.unit_id)
        incoming = self.strike(kamp, recipient)

        def reaction_codes():
            pending = board.pending_chain
            if pending is None:
                return []
            return [option.action_code for option in pending.options_by_unit.get(recipient.unit_id, [])]

        self.play(board, command)
        status = recipient.get_status('电闪雷鸣封锁')
        self.assertIsNotNone(status)
        self.assertFalse(ally.has_status('电闪雷鸣封锁'))
        self.assertEqual((status.duration, recipient.current_hp, ally.current_hp, kamp.current_mana),
                         (3, 15, 15, 2))
        board.perform_action(incoming)
        disabled_window = reaction_codes()
        self.assertNotIn('light_wall', disabled_window)
        self.settle(board)
        with self.assertRaises(ActionError):
            board.perform_action(command)
        owner_clocks, receiver_clocks = [], []
        for index in (1, 2, 3):
            self.advance(board, recipient)
            live = recipient.get_status('电闪雷鸣封锁')
            self.assertIs(live, status)
            receiver_clocks.append(live.duration)
            before_kamp = kamp.current_mana
            with self.assertRaises(ActionError):
                board.perform_action(against_kamp)
            self.assertEqual(kamp.current_mana, before_kamp)
            before_ally = ally.current_mana
            self.play(board, against_ally)
            self.assertEqual(ally.current_mana, before_ally-1)
            self.advance(board, kamp)
            owner_clocks.append(seal.cooldown_remaining)
            if index < 3:
                with self.assertRaises(ActionError):
                    board.perform_action(command)
        self.assertIsNone(recipient.get_status('电闪雷鸣封锁'))
        self.assertTrue(seal.can_use(board, kamp, command)[0])
        recipient.current_mana = 1
        board.perform_action(incoming)
        restored_window = reaction_codes()
        self.assertIn('light_wall', restored_window)
        self.settle(board)
        self.advance(board, recipient)
        before = kamp.current_mana
        self.play(board, against_kamp)
        self.outcome(receiver_remaining=receiver_clocks, caster_cooldown=owner_clocks,
                     seal_cast_single_aftershock_at_full_hp=1, ally_received_no_seal=True,
                     reaction_during=disabled_window, reaction_after=restored_window,
                     source_drained_after_expiry=before-kamp.current_mana)
        self.assertEqual((receiver_clocks, owner_clocks), ([3, 2, 1], [2, 1, 0]))
        self.assertEqual(kamp.current_mana, before-1)

