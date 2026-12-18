"""R182 laying skills with attack power 4, visible point cells, and signed AI decisions."""

from collections import Counter
from pathlib import Path

from hero_audit_iro_eye_choices import IroEyeChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.firegate import blast_points
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class FiregateLayingAudit(IroEyeChoices):
    heavy = 'firegate_heavy_bomb'
    whip = 'firegate_bomb_whip'
    divine = 'firegate_divine_fire'

    @staticmethod
    def rectangle(x, y, width, height):
        return [core.Position(ix, iy) for ix in range(x, x + width) for iy in range(y, y + height)]

    def area(self, actor, code, cells):
        return self.skill(actor, code, cells=[cell.to_dict() for cell in cells])

    def points(self, battle, actor, copies):
        actual = blast_points(battle)
        self.assertCountEqual([point.cell for point in actual], copies)
        self.assertEqual(len({point.point_id for point in actual}), len(copies))
        self.assertTrue(all(point.source_id == actor.unit_id and point.board_marker(battle) == '爆' for point in actual))

    def standard_lays_heavy_bomb_on_three_enemies_and_pays_each_cast(self):
        self.laying_choice(self.heavy, ((6, 6), (7, 5), (5, 7)), self.rectangle(5, 5, 4, 4), 3)

    def standard_lays_whip_on_the_three_consecutive_targets(self):
        route = [core.Position(i, i) for i in (5, 6, 7)]
        self.laying_choice(self.whip, ((5, 5), (6, 6), (7, 7)), route, 0)

    def standard_lays_divine_fire_on_a_long_horizontal_group(self):
        self.laying_choice(self.divine, ((5, 5), (7, 5), (10, 5), (10, 6)), self.rectangle(5, 5, 6, 2), 0)

    def laying_choice(self, code, target_cells, hand_cells, mana):
        actor, friend = create_hero('excel_r182', 1), create_hero('bard', 1)
        enemies = [create_hero('bard', 2) for _ in target_cells]
        pieces = [(actor, 4, 4), (friend, 4, 5), *((unit, x, y) for unit, (x, y) in zip(enemies, target_cells))]
        board = self.allied_board(actor, pieces, (actor, enemies[0], friend))
        actor.current_mana = mana
        friend.current_hp = friend.max_health = 12
        for enemy in enemies:
            enemy.current_hp = enemy.max_health = 12
            enemy.base_stats.defense = 4
        affected = {enemy.unit_id for enemy in enemies}
        size = len(hand_cells)
        self.assertEqual(actor.targeting_range(), 1)
        self.assertNotIn(friend.position, hand_cells)
        command = self.area(actor, code, hand_cells)
        shape = actor.get_skill(code)
        self.assertIn(hand_cells, [list(group) for group in shape.patterns(board, actor)]
                      if code == self.whip else [sorted(group, key=lambda cell: (cell.x, cell.y))
                                                  for group in shape.patterns(board, actor)])
        wrong_shape = self.area(actor, code, hand_cells[:-1])
        with self.assertRaises(core.ActionError):
            board.perform_action(wrong_shape)
        self.assertEqual((actor.current_mana, shape.uses_this_battle, len(blast_points(board))), (mana, 0, 0))
        self.save_board(board, actor, '同棋盘比较完整标准AI的自由选择。目标全为守4，所选铺点技能能同时覆盖全部且不伤友军。')
        records = {}
        for mode in ('manual', 'standard'):
            trial = board if mode == 'manual' else self.restore()
            owner, safe = (trial.get_unit(unit.unit_id) for unit in (actor, friend))
            victims = [trial.get_unit(unit.unit_id) for unit in enemies]
            chosen = command if mode == 'manual' else ai.choose_turn_bundle_action(
                trial, trial.current_turn_bundle_units(), 'standard')[0]
            records[mode] = dict(action=chosen)
            atomic_json(Path('outcome.json'), records)
            self.assertEqual(chosen.get('skill_code'), code)
            receipt = trial.build_queued_action(chosen)
            self.assertEqual(set(receipt.target_unit_ids), affected)
            cells = trial.payload_positions(chosen, 'cells')
            self.assertEqual(len(cells), size)
            trial.perform_action(chosen)
            self.assertIsNotNone(trial.pending_chain)
            self.assertEqual((len(blast_points(trial)), [unit.current_hp for unit in victims]), (0, [12] * len(victims)))
            self.settle(trial)
            expected_mana = mana - (1.5 if code == self.heavy else 0)
            self.assertEqual(([unit.current_hp for unit in victims], safe.current_hp, owner.current_mana),
                             ([11.5] * len(victims), 12, expected_mana))
            self.points(trial, owner, cells)
            self.assertEqual(owner.get_skill(code).uses_this_turn, 1)
            records[mode].update(hp=[unit.current_hp for unit in victims], points=[cell.to_dict() for cell in cells])
            if code != self.heavy:
                with self.assertRaises(core.ActionError):
                    trial.perform_action(chosen)
                self.advance(trial, owner)
                self.assertEqual(owner.get_skill(code).uses_this_turn, 0)
            self.play(trial, chosen)
            self.points(trial, owner, cells + cells)
            self.assertEqual(owner.current_mana, 0)
            with self.assertRaises(core.ActionError):
                trial.perform_action(chosen)
            atomic_json(Path('outcome.json'), records)

    def remote_and_contact_skills_lay_exact_clipped_cells_and_keep_friendly_fire(self):
        actor, enemy, friend, immune, outside = (create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('bard', 2), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.allied_board(actor, [(actor, 1, 1), (enemy, 0, 0), (friend, 0, 1),
                                          (immune, 0, 4), (outside, 2, 1)], (actor, enemy))
        actor.current_mana = 1
        enemy.shields, immune.magic_immunity = 1, True
        for unit in (enemy, friend, immune, outside):
            unit.current_hp = unit.max_health = 20
        heavy_cells = self.rectangle(0, 0, 1, 3)
        heavy = self.area(actor, self.heavy, heavy_cells)
        with self.assertRaises(core.ActionError):
            board.perform_action(heavy)
        self.assertEqual((actor.current_mana, enemy.total_shields(), len(blast_points(board))), (1, 1, 0))
        actor.current_mana = 1.5
        distant = self.area(actor, self.heavy, self.rectangle(6, 6, 4, 4))
        with self.assertRaises(core.ActionError):
            board.perform_action(distant)
        self.play(board, heavy)
        self.assertEqual((actor.current_mana, enemy.current_hp, enemy.total_shields(), friend.current_hp),
                         (0, 20, 0, 19.5))
        self.points(board, actor, heavy_cells)
        divine_cells = self.rectangle(0, 0, 1, 6)
        self.play(board, self.area(actor, self.divine, divine_cells))
        self.assertEqual((enemy.current_hp, friend.current_hp, immune.current_hp, outside.current_hp), (19.5, 19, 20, 20))
        self.points(board, actor, heavy_cells + divine_cells)
        whip_cells = [core.Position(0, 0)]
        self.play(board, self.area(actor, self.whip, whip_cells))
        self.assertEqual((enemy.current_hp, friend.current_hp, immune.current_hp, outside.current_hp), (19, 19, 20, 20))
        all_cells = heavy_cells + divine_cells + whip_cells
        self.points(board, actor, all_cells)
        atomic_json(Path('outcome.json'), dict(cells=[cell.to_dict() for cell in all_cells],
                    counts={f'{cell.x},{cell.y}': n for cell, n in Counter(all_cells).items()},
                    health=[unit.current_hp for unit in (enemy, friend, immune, outside)]))
