"""R198 with actually granted extra attacks and the signed swordsman field."""

import gzip
import hashlib
import json
from pathlib import Path

from hero_audit_cycle_choices import CycleChoices, Position
from hero_audit_sword_synergy import Swords
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class CycleFollowup(CycleChoices, Swords):
    def sword_bond_outweighs_the_paid_native_pierce(self):
        self.granted_pierce()
        opportunity = json.loads(Path('opportunity.json').read_text(encoding='utf-8'))
        self.assertEqual(hashlib.sha256(gzip.decompress(Path('opportunity.pkl.gz').read_bytes())).hexdigest(),
                         opportunity['input_sha256'])
        board = self.restore()
        owner = board.current_turn_unit()
        self.assertEqual((owner.hero_code, len(board.all_units())), ('excel_r198', 30))
        available = {entry['code'] for entry in board.action_snapshot_for(owner)['actions'] if entry['available']}
        self.assertTrue({'pierce', 'chess_synergy_pierce'} <= available)
        mana = owner.current_mana
        targets = [board.unit_at(Position(x, 3)) for x in (3, 2)]
        self.assertTrue(all(target.player_id != owner.player_id for target in targets))
        target_ids = [target.unit_id for target in targets]
        cells = [target.position.to_dict() for target in targets]
        paid = self.skill(owner, 'pierce', cells=cells)
        free = self.skill(owner, 'chess_synergy_pierce', cells=cells)

        def finish(world, command, code):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((command.get('type'), command.get('unit_id'), command.get('skill_code')),
                             ('skill', source.unit_id, code))
            self.assertCountEqual(world.build_queued_action(command).target_unit_ids, target_ids)
            self.play(world, command)
            self.assertTrue(all(target_id not in world.units for target_id in target_ids))
            uses = [source.get_skill(which).uses_this_turn for which in ('pierce', 'chess_synergy_pierce')]
            self.assertEqual(uses, [1, 0] if code == 'pierce' else [0, 1])
            self.assertEqual((source.attacks_used, source.normal_move_actions_per_turn()), (0, 1))
            return dict(destroyed=target_ids, remaining_mana=source.current_mana, skill_uses=uses)

        hand = finish(board, free, 'chess_synergy_pierce')
        paid_outcome = finish(self.restore(), paid, 'pierce')
        self.assertEqual((hand['remaining_mana'], paid_outcome['remaining_mana']), (mana, mana - 1.5))
        trial = self.restore()
        standard = self.chosen(trial)
        self.evidence(input_sha256=opportunity['input_sha256'], manual_free=hand,
                      manual_paid=paid_outcome, standard=standard)
        actual = finish(trial, standard, 'chess_synergy_pierce')
        self.assertEqual(actual, hand)
        self.evidence(input_sha256=opportunity['input_sha256'], manual_free=hand,
                      manual_paid=paid_outcome, standard=standard, standard_result=actual)

    def shensu_enables_a_second_move_and_genuine_legacy_attack(self):
        owner, kiku, near, far = (create_hero(code, side) for code, side in (
            ('excel_r198', 1), ('excel_r379', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 3, 5), (kiku, 14, 6), (near, 6, 5), (far, 14, 5)],
                           (far, owner, near, kiku))
        board.add_unit(create_hero('bard', 1), Position(14, 14))
        self.assertEqual(len(board.all_units()), 31)
        far.current_mana = kiku.current_mana = 0
        kiku.current_hp = 0.125
        self.play(board, self.attack(far, kiku))
        self.assertNotIn(kiku.unit_id, board.units)
        self.assertTrue(owner.has_status('菊之遗击'))
        self.advance(board, owner)
        self.play(board, self.cast_at(owner, 'summon_bicycle', Position(2, 5)))
        far.current_mana = near.current_mana = 0
        near.current_hp = far.current_hp = 0.125
        near.base_stats.defense = far.base_stats.defense = 1
        far.base_stats.attack_range = 1
        owner.current_mana = 1
        for x in range(4, 15):
            board.blocked_cells.update({(x, 4), (x, 6)})
        self.play(board, self.move(owner, Position(5, 5)))
        self.assertEqual((owner.normal_move_actions_used, owner.remaining_normal_move_distance(board)), (1, 0))
        self.play(board, self.attack(owner, near))
        self.assertNotIn(near.unit_id, board.units)
        self.assertTrue(owner.move_used)
        self.assertEqual((owner.normal_move_actions_used, owner.normal_move_actions_per_turn(),
                          owner.remaining_normal_move_distance(board), owner.attacks_used), (1, 2, 5, 1))
        available = {entry['code'] for entry in board.action_snapshot_for(owner)['actions'] if entry['available']}
        self.assertIn('shensu', available)
        self.assertNotIn('summon_bicycle', available)
        mana = owner.current_mana
        self.assertGreaterEqual(mana, 1)
        self.assertEqual(len(board.all_units()), 30)
        hand = self.skill(owner, 'shensu')
        movement = self.move(owner, Position(13, 5))
        legacy = self.attack(owner, far) | {'attack_variant': 'kiku_legacy'}
        self.save_board(board, owner, '菊确已阵亡赋予额外普攻，三轮车人普通移一格以上再普攻击破首敌。第二次普通移动合法，第二名敌人须在同轮内走满八格才能普攻。')

        without = self.restore()
        source, target = without.get_unit(owner.unit_id), without.get_unit(far.unit_id)
        self.assertNotIn(Position(13, 5), without.reachable_positions(source, max_distance=5, use_movement_cost=True))
        with self.assertRaises(core.ActionError):
            without.perform_action(movement)
        self.play(without, self.move(source, Position(10, 5)))
        self.assertEqual(source.remaining_normal_move_distance(without), 0)
        self.assertFalse(without.unit_target_in_range_and_line(source, target, source.targeting_range()))
        with self.assertRaises(core.ActionError):
            without.perform_action(legacy)

        def finish(world, action, *, standard):
            source, target = world.get_unit(owner.unit_id), world.get_unit(far.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, 'shensu'))
            used_before = source.normal_move_steps_used
            self.play(world, action)
            self.assertEqual((source.current_mana, source.remaining_normal_move_distance(world),
                              source.normal_move_actions_used), (mana - 1, 8, 1))
            move = self.chosen(world) if standard else movement
            self.assertEqual((move.get('type'), move.get('unit_id')), ('move', source.unit_id))
            self.play(world, move)
            self.assertEqual((source.position, source.normal_move_steps_used - used_before), (Position(13, 5), 8))
            self.assertIsNone(source.get_status('神速'))
            self.assertTrue(world.unit_target_in_range_and_line(source, target, source.targeting_range()))
            hit = self.chosen(world) if standard else legacy
            self.assertEqual((hit.get('type'), hit.get('unit_id'), hit.get('target_unit_id'), hit.get('attack_variant')),
                             ('attack', source.unit_id, target.unit_id, 'kiku_legacy'))
            self.play(world, hit)
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual((source.attacks_used, source.normal_move_actions_used), (1, 2))
            return dict(move=move, attack=hit, target_destroyed=True, movement_steps=8)

        expected = finish(board, hand, standard=False)
        trial = self.restore()
        standard = self.chosen(trial)
        self.evidence(manual=hand, manual_result=expected, rejected_unboosted=True, standard=standard)
        actual = finish(trial, standard, standard=True)
        self.evidence(manual=hand, manual_result=expected, rejected_unboosted=True,
                      standard=standard, standard_result=actual)
