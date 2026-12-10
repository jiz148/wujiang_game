"""R208 actual attachment, host payment roles, detachment and return."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class EdNativeEdges(MirrorCommonAudit):
    def arena(self, pieces, order, *, width=12, height=12):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=width, height=height)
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

    @staticmethod
    def strike(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    @staticmethod
    def stat_triple(ed):
        return [ed.stat(stat) for stat in ('attack', 'defense', 'speed')]

    def attach(self, board, ed, host):
        self.play(board, self.skill(ed, 'ed_possess', target_unit_id=host.unit_id))

    def attach_obeys_existing_defenses_and_attached_body_is_excluded_from_actual_area(self):
        protected = {}
        for kind, code in (('normal_shield', 'excel_r031'), ('innate_magic', 'excel_r088')):
            ed, host = create_hero('excel_r208', 1), create_hero(code, 2)
            board = self.arena([(ed, (4, 4)), (host, (5, 4))], (ed, host))
            host.current_hp = host.max_health = 16
            host.current_mana, host.shields = 2, 1
            self.assertEqual(host.magic_immunity, kind == 'innate_magic')
            self.attach(board, ed, host)
            recorded = (host.current_hp, host.total_shields(), ed.has_status('埃德附体'),
                        ed.get_skill('ed_possess').uses_this_turn)
            protected[kind] = recorded
            self.assertEqual(recorded, (16, int(kind == 'innate_magic'), False, 1))

        ed, host, caster, aid = (create_hero(code, side) for code, side in (
            ('excel_r208', 1), ('excel_r031', 2), ('excel_r207', 1), ('excel_r205', 2)))
        board = self.arena([(ed, (4, 4)), (host, (5, 4)), (caster, (8, 4)), (aid, (5, 6))],
                           (ed, caster, host, aid))
        host.current_hp = host.max_health = 16
        host.current_mana, aid.current_mana, caster.current_mana = 2, 2, 2
        ed_hp = ed.current_hp
        board.perform_action(self.skill(ed, 'ed_possess', target_unit_id=host.unit_id))
        self.assertIsNone(board.pending_chain)
        self.assertEqual((ed.attached_to_unit_id, host.current_hp), (host.unit_id, 16))
        self.assertFalse(board.unit_can_be_selected(ed, actor=host)[0])
        self.assertFalse(board.blocks_position_for(ed, mover=host))
        self.advance(board, caster)
        blast = self.skill(caster, 'kamp_lightning_blast',
                           cells=[dict(x=x, y=y) for y in (3, 4, 5) for x in (4, 5, 6)])
        declaration = board.build_queued_action(blast)
        self.assertEqual(declaration.target_unit_ids, [host.unit_id])
        board.perform_action(blast)
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        available = {unit_id: [action.action_code for action in options]
                     for unit_id, options in pending.options_by_unit.items()}
        self.assertIn('natsume_wind_wall', available[host.unit_id])
        self.assertIn('light_wall', available[aid.unit_id])
        self.settle(board)
        self.outcome(defended=protected, area_targets=declaration.target_unit_ids,
                     ed_untargetable=True, ed_hp=ed.current_hp, host_hp=host.current_hp,
                     target_and_support_had_control_windows=available)
        self.assertEqual(ed.current_hp, ed_hp)
        self.assertLess(host.current_hp, 16)

    def host_public_heads_tails_repeat_and_no_extra_coins_for_free_or_passive_actions(self):
        ed, host, enemy = (create_hero(code, side) for code, side in (
            ('excel_r208', 1), ('excel_r031', 2), ('bard', 1)))
        board = self.arena([(ed, (4, 4)), (host, (5, 4)), (enemy, (6, 4))], (ed, host, enemy))
        host.current_hp = host.max_health = 10
        host.current_mana = 3
        enemy.current_mana, enemy.base_stats.attack = 0, 6
        self.attach(board, ed, host)
        self.assertEqual((host.current_hp, host.current_mana, self.stat_triple(ed)), (10, 3, [1, 1, 1]))
        self.advance(board, host)
        swift = self.skill(host, 'shensu')

        def coin_count():
            return sum('掷埃德免魔硬币' in log for log in board.logs)

        def state():
            return (host.current_hp, host.current_mana, self.stat_triple(ed), coin_count())

        random.seed(1)  # First fair random draw < 0.5.
        self.play(board, swift)
        heads = state()
        self.assertEqual(heads, (5, 3, [2, 2, 2], 1))
        rng_before_reject = random.getstate()
        with self.assertRaises(ActionError):
            board.perform_action(swift)
        self.assertEqual(random.getstate(), rng_before_reject)
        self.play(board, self.skill(host, 'natsume_dispel'))
        free = state()
        self.assertEqual(free, heads)
        self.advance(board, enemy)
        board.perform_action(self.strike(enemy, host))
        self.assertEqual(board.pending_chain.current_unit_id(), host.unit_id)
        self.assertIn('natsume_wind_wall', {action.action_code
                    for action in board.pending_chain.options_by_unit[host.unit_id]})
        self.play(board, dict(type='chain_react', unit_id=host.unit_id, action_code='natsume_wind_wall',
                              target_unit_ids=[host.unit_id]))
        passive = state()
        self.assertEqual(passive, (5, 2, [2, 2, 2], 1))
        self.advance(board, host)
        random.seed(2)  # First fair random draw >= 0.5.
        self.play(board, swift)
        tails = state()
        self.assertEqual(tails, (5, 1, [2, 2, 2], 2))
        self.advance(board, host)
        random.seed(1)
        self.play(board, swift)
        repeated_heads = state()
        self.assertEqual(repeated_heads, (2.5, 1, [3, 3, 3], 3))
        self.advance(board, host)
        host.current_mana = 0
        random.seed(1)
        unavailable = random.getstate()
        with self.assertRaises(ActionError):
            board.perform_action(swift)
        self.assertEqual(random.getstate(), unavailable)
        self.outcome(heads=heads, zero_cost_active=free, paid_passive=passive, tails=tails,
                     repeat_heads=repeated_heads, unaffordable_before_randomness=state(),
                     public_results=[log for log in board.logs if '掷埃德免魔硬币' in log])
        self.assertEqual(state(), (2.5, 0, [3, 3, 3], 3))

    def only_ed_own_turn_can_choose_detachment_after_host_moves_and_he_can_act_immediately(self):
        ed, host = create_hero('excel_r208', 1), create_hero('excel_r031', 2)
        board = self.arena([(ed, (4, 4)), (host, (5, 4))], (ed, host))
        host.current_hp = host.max_health = 10
        host.current_mana, host.base_stats.defense = 2, 2
        ed.current_hp, ed.max_health = 5, 10
        slot = board.unit_turn_slot_id(ed)
        self.attach(board, ed, host)
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(ed, 'ed_detach', x=5, y=5))
        self.advance(board, host)
        self.play(board, self.move(host, 6, 4))
        self.assertEqual((ed.position, host.position, board.unit_turn_slot_id(ed), ed.player_id),
                         (Position(6, 4), Position(6, 4), slot, 1))
        self.assertFalse(board.blocks_position_for(ed, mover=host))
        detach = self.skill(ed, 'ed_detach', x=6, y=5)
        with self.assertRaises(ActionError):
            board.perform_action(detach)
        self.assertNotIn('ed_detach', host.skill_map())
        self.advance(board, ed)
        no_landing = {(cell.x, cell.y) for cell in board.neighbors(host.position)}
        board.blocked_cells.update(no_landing)
        with self.assertRaises(ActionError):
            board.perform_action(detach)
        self.assertTrue(ed.has_status('埃德附体'))
        self.assertEqual(ed.get_skill('ed_detach').uses_this_turn, 0)
        board.blocked_cells.remove((6, 5))
        self.play(board, detach)
        self.assertEqual((ed.position, board.unit_turn_slot_id(ed), ed.player_id), (Position(6, 5), slot, 1))
        self.assertFalse(ed.has_status('埃德附体'))
        self.assertFalse(host.has_status('埃德附体宿主'))
        self.assertTrue(ed.can_take_turn_actions(board))
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(ed, 'ed_possess', target_unit_id=host.unit_id))
        board.perform_action(self.strike(ed, host))
        self.assertIsNone(board.pending_chain)
        self.assertEqual((ed.current_hp, ed.attacks_used, host.current_hp), (5.25, 1, 9.75))
        self.outcome(followed_host_to=host.position.to_dict(), returned_to=ed.position.to_dict(),
                     original_slot=slot, native_attack_on_same_turn=True, source_lifesteal=0.25,
                     same_turn_detach_and_reattach_denied=True, host_turn_denied=True,
                     no_space_did_not_consume_use=True)

    def kill_host(self, *, open_after_death):
        ed, host, killer, reserve = (create_hero(code, side) for code, side in (
            ('excel_r208', 1), ('bard', 1), ('bard', 2), ('bard', 1)))
        board = self.arena([(ed, (4, 4)), (host, (5, 4)), (killer, (6, 4)), (reserve, (1, 1))],
                           (ed, killer, host, reserve), width=9, height=9)
        host.current_hp, host.current_mana = 0.5, 0
        killer.base_stats.attack, killer.current_mana, reserve.current_mana = 8, 0, 0
        self.attach(board, ed, host)
        self.advance(board, killer)
        # Controlled blocked board after the successful attachment. Existing units may still be
        # attacked on their occupied cell, but nobody can be newly placed on a blocked cell.
        board.blocked_cells.update((x, y) for x in range(board.width) for y in range(board.height)
                                   if Position(x, y) not in open_after_death)
        self.play(board, self.strike(killer, host))
        self.assertNotIn(host.unit_id, board.units)
        self.assertTrue(ed.alive)
        self.assertFalse(ed.has_status('埃德附体'))
        self.assertFalse(getattr(ed, 'attached_to_unit_id', None))
        return board, ed, host

    def actual_host_destruction_returns_at_original_or_nearest_legal_cell(self):
        death_cell, nearby, farther = Position(5, 4), Position(5, 5), Position(8, 8)
        _, normal, _ = self.kill_host(open_after_death={death_cell, nearby, farther})
        _, blocked, _ = self.kill_host(open_after_death={nearby, farther})
        self.outcome(before_death=death_cell.to_dict(), free_original=normal.position.to_dict(),
                     nearest_when_original_closed=blocked.position.to_dict(), farther_also_open=farther.to_dict(),
                     live_in_both=normal.alive and blocked.alive)
        self.assertEqual((normal.position, normal.banished), (death_cell, False))
        self.assertEqual((blocked.position, blocked.banished), (nearby, False))

    def actual_host_destruction_waits_when_no_cell_and_retries_on_ed_turn(self):
        board, ed, _ = self.kill_host(open_after_death=set())
        self.assertTrue(ed.banished)
        self.assertEqual(board.respawn_options_for(ed), [])
        self.assertIsNone(board.winner)
        self.advance(board, ed)
        self.assertIsNone(board.current_respawn_prompt())
        self.assertFalse(ed.can_take_turn_actions(board))
        first_wait_turn = board.turn_number
        available = Position(5, 5)
        board.blocked_cells.remove((available.x, available.y))
        self.advance(board, ed)
        prompt = board.current_respawn_prompt()
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt.unit_id, prompt.player_id, prompt.options),
                         (ed.unit_id, ed.player_id, [available]))
        self.play(board, dict(type='respawn_select', unit_id=ed.unit_id, **available.to_dict()))
        self.assertEqual((ed.position, ed.banished, ed.can_take_turn_actions(board)), (available, False, True))
        self.outcome(own_turn_waited=first_wait_turn, restored_turn=board.turn_number, owner=ed.player_id,
                     chosen_cell=ed.position.to_dict(), remained_alive=True, can_act=True)

