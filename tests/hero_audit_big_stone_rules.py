"""大石块人的正式出招、轮转与裂变结算。"""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.common import BlockCounterTrait, PassiveEvasionSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BigStoneRuleTests(GreatGodChoices):
    @staticmethod
    def stones(board, code):
        return [unit for unit in board.all_units() if unit.hero_code == code]

    @staticmethod
    def summon(source, level, x, y):
        return dict(type='skill', unit_id=source.unit_id, skill_code=f'summon_{level}_stone', x=x, y=y)

    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    def play(self, board, action):
        board.perform_action(action)
        self.settle(board)

    def test_medium_placement_cooldown_and_lineage(self):
        large, enemy = create_hero('excel_r197', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(large, 4, 4), (enemy, 7, 4)], (large, enemy))
        large.current_hp = large.max_health = 10
        large.current_mana = 0
        board.blocked_cells.add((4, 2))
        self.assertEqual(len(board.unit_cells(large)), 9)
        self.assertEqual(tuple(large.stat(name) for name in ('attack', 'defense', 'speed', 'attack_range')), (4, 5, 1, 1))
        self.assertEqual(large.max_mana(), 3)
        legal = self.summon(large, 'medium', 4, 7)
        for x, y in ((10, 8), (7, 4), (4, 2), (4, 5)):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.summon(large, 'medium', x, y))
        self.play(board, legal)
        medium, = self.stones(board, 'medium_stone')
        medium_skill = medium.get_skill('summon_small_stone')
        large_skill = large.get_skill('summon_medium_stone')
        small_action = self.summon(medium, 'small', 4, 9)
        self.assertEqual((medium.position, medium.player_id, medium.summoner_id, len(board.unit_cells(medium))),
                         (core.Position(4, 7), 1, large.unit_id, 4))
        self.assertEqual((medium.stat('attack'), medium.stat('defense'), medium.stat('speed'),
                          medium.targeting_range(), medium.max_mana(), large.current_mana), (3, 5, 1, 1, 0, 0))
        self.assertEqual((large_skill.cooldown_remaining, large_skill.uses_this_battle), (2, 1))
        self.assertEqual(board.unit_turn_slot_id(medium), large.unit_id)
        self.assertFalse(medium.turn_ready)
        with self.assertRaises(core.ActionError):
            board.perform_action(small_action)
        self.advance(board, large)
        self.assertEqual(large_skill.cooldown_remaining, 1)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.summon(large, 'medium', 7, 6))
        self.assertTrue(medium.turn_ready)
        self.play(board, small_action)
        small, = self.stones(board, 'small_stone')
        self.assertEqual((small.position, small.player_id, small.summoner_id, small.turn_ready),
                         (core.Position(4, 9), 1, medium.unit_id, False))
        self.assertEqual((len(board.unit_cells(small)), small.stat('attack'), small.stat('defense'),
                          small.stat('speed'), small.targeting_range(), small.max_mana(),
                          small.skill_map(), medium_skill.uses_this_turn), (1, 2, 4, 1, 1, 0, {}, 1))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.summon(medium, 'small', 5, 9))
        self.advance(board, large)
        self.assertEqual((large_skill.cooldown_remaining, medium_skill.uses_this_turn), (0, 0))
        self.assertTrue(small.turn_ready)
        self.play(board, self.summon(medium, 'small', 5, 9))
        self.play(board, self.summon(large, 'medium', 7, 6))
        self.assertEqual((len(self.stones(board, 'medium_stone')), len(self.stones(board, 'small_stone'))), (2, 2))
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), enemy)
        enemy.base_stats.attack = 10
        large.current_hp = 0.25
        self.play(board, self.attack(enemy, large))
        self.assertFalse(large.alive)
        self.assertEqual((self.stones(board, 'medium_stone'), self.stones(board, 'small_stone')), ([], []))

    def test_enemy_hits_and_shields_split_each_generation_once(self):
        large, enemy = create_hero('excel_r197', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(large, 4, 4), (enemy, 7, 4)], (enemy, large))
        large.current_hp = large.max_health = 10
        large.shields = 1
        enemy.base_stats.attack = 5
        enemy.base_attack_actions_per_turn = 3
        initial = len(board.all_units())
        action = self.attack(enemy, large)
        wall, cpu = perf_counter(), process_time()
        self.play(board, action)
        samples = [[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]]
        self.assertEqual((large.current_hp, large.total_shields()), (10, 0))
        medium, = self.stones(board, 'medium_stone')
        self.assertEqual((medium.player_id, medium.summoner_id, medium.turn_ready), (1, large.unit_id, False))
        self.assertIn(medium.unit_id, board.basic_attack_target_ids_for_payload(enemy))
        medium.current_hp = medium.max_health = 10
        action_medium = self.attack(enemy, medium)
        wall, cpu = perf_counter(), process_time()
        self.play(board, action_medium)
        medium_sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual(medium.current_hp, 10 - board.damage_rule.calculate_damage(5, 5))
        small, = self.stones(board, 'small_stone')
        self.assertEqual((small.player_id, small.summoner_id, small.turn_ready), (1, medium.unit_id, False))
        self.assertIn(small.unit_id, board.basic_attack_target_ids_for_payload(enemy))
        small.current_hp = small.max_health = 10
        self.play(board, self.attack(enemy, small))
        self.assertLess(small.current_hp, 10)
        self.assertEqual((len(self.stones(board, 'medium_stone')), len(self.stones(board, 'small_stone'))), (1, 1))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=initial,
                    selection='敌方普攻真实消盾，大石生成一名中石', action=action,
                    samples_wall_cpu_ms=samples, verified_components=['StoneOnEnemyAttackTrait']))
        atomic_json(Path('medium-trigger.json'), dict(requested_units=30, actual_units=initial + 1,
                    selection='敌方普攻真实扣血，中石生成一名小石', action=action_medium,
                    samples_wall_cpu_ms=[medium_sample], verified_components=['medium_stone/StoneOnEnemyAttackTrait']))

    def test_friendly_skill_dodge_and_lethal_do_not_split(self):
        large = create_hero('excel_r197', 1)
        ally, caster = create_hero('elite_soldier', 1), create_hero('excel_r197', 2)
        dodge = PassiveEvasionSkill()
        dodge.owner = large
        large.skills.append(dodge)
        board = self.make_board([(large, 4, 4), (ally, 3, 4), (caster, 7, 4)], (ally, caster, large))
        large.current_hp = large.max_health = 10
        large.current_mana = 0
        ally.base_stats.attack = 5
        self.play(board, self.attack(ally, large))
        self.assertEqual(large.current_hp, 10 - board.damage_rule.calculate_damage(5, 5))
        self.assertEqual(self.stones(board, 'medium_stone'), [])
        self.play(board, {'type': 'end_turn'})
        caster.current_mana = 3
        before = large.current_hp
        cells = next(pattern for pattern in caster.get_skill('pierce').patterns(board, caster)
                     if core.Position(6, 4) in pattern and core.Position(5, 4) in pattern)
        self.play(board, dict(type='skill', unit_id=caster.unit_id, skill_code='pierce',
                              cells=[cell.to_dict() for cell in cells]))
        self.assertLess(large.current_hp, before)
        self.assertEqual(self.stones(board, 'medium_stone'), [])

        # A one-cell strike is declared against the east edge of the 3×3 body.
        arm = create_hero('elite_soldier', 2)
        large = create_hero('excel_r197', 1)
        dodge = PassiveEvasionSkill()
        dodge.owner = large
        large.skills.append(dodge)
        board = self.make_board([(large, 4, 4), (arm, 7, 4)], (arm, large))
        large.current_hp, large.current_mana = 1, 1
        arm.base_stats.attack, arm.base_attack_actions_per_turn = 10, 2
        board.perform_action(self.attack(arm, large) | dict(x=6, y=4))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), large.unit_id)
        self.assertEqual(board.declared_target_position(board.pending_chain.queued_action.payload), core.Position(6, 4))
        self.play(board, dict(type='chain_react', unit_id=large.unit_id, action_code='evasion', x=3, y=4))
        self.assertEqual((large.position, large.current_hp, dodge.uses_this_turn), (core.Position(3, 4), 1, 1))
        self.assertEqual(self.stones(board, 'medium_stone'), [])
        self.play(board, dict(type='move', unit_id=arm.unit_id, x=6, y=4))
        self.play(board, self.attack(arm, large) | dict(x=5, y=4))
        self.assertFalse(large.alive)
        self.assertEqual(self.stones(board, 'medium_stone'), [])

    def test_no_space_has_no_deferred_spawn(self):
        large, enemy = create_hero('excel_r197', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(large, 4, 4), (enemy, 7, 4)], (enemy, large))
        around = {(x, y) for x in range(3, 8) for y in range(3, 8)
                  if x in (3, 7) or y in (3, 7)} - {(7, 4)}
        board.blocked_cells.update(around)
        large.current_hp = large.max_health = 10
        large.shields = 1
        self.assertFalse(large.get_skill('summon_medium_stone').available_cells(board, large))
        self.play(board, self.attack(enemy, large))
        self.assertEqual(large.total_shields(), 0)
        self.assertEqual(self.stones(board, 'medium_stone'), [])
        self.assertTrue(any('无合法空位' in line for line in board.logs))
        board.blocked_cells.difference_update(around)
        self.play(board, {'type': 'end_turn'})
        self.assertTrue(large.get_skill('summon_medium_stone').available_cells(board, large))
        self.assertEqual(self.stones(board, 'medium_stone'), [])

    def test_placement_probe_preserves_unit_ids(self):
        large, enemy = create_hero('excel_r197', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(large, 4, 4), (enemy, 7, 4)], (large, enemy))
        board.record_live_visual_events = True
        skill = large.get_skill('summon_medium_stone')
        before = base._unit_counter.peek()
        self.assertTrue(skill.preview(board, large)['cells'])
        action = self.summon(large, 'medium', 4, 7)
        self.assertTrue(skill.can_use(board, large, action)[0])
        self.assertEqual(base._unit_counter.peek(), before)
        self.play(board, action)
        medium, = self.stones(board, 'medium_stone')
        self.assertEqual(medium.unit_id, f'medium_stone-{before}')
        self.assertEqual(base._unit_counter.peek(), before + 1)

    def test_active_anchor_must_be_in_targeting_range(self):
        large, enemy = create_hero('excel_r197', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(large, 4, 4), (enemy, 7, 4)], (large, enemy))
        skill = large.get_skill('summon_medium_stone')
        outside, inside = core.Position(2, 4), core.Position(3, 7)
        self.assertEqual((board.unit_distance_to_cell(large, outside),
                          board.unit_distance_to_cell(large, inside), large.targeting_range()), (2, 1, 1))
        self.assertTrue(board.can_place_unit(skill.child(large), outside))
        self.assertIn(core.Position(3, 4), board.unit_cells_at(skill.child(large), outside))
        self.assertNotIn(outside.to_dict(), skill.preview(board, large)['cells'])
        with self.assertRaises(core.ActionError):
            board.perform_action(self.summon(large, 'medium', outside.x, outside.y))
        self.play(board, self.summon(large, 'medium', inside.x, inside.y))
        medium, = self.stones(board, 'medium_stone')
        self.assertEqual(medium.position, inside)

    def test_enemy_counterattack_splits_the_attacking_large_stone(self):
        large, enemy = create_hero('excel_r197', 1), create_hero('bard', 2)
        enemy.traits.append(BlockCounterTrait().bind(enemy))
        board = self.make_board([(large, 4, 4), (enemy, 7, 4)], (large, enemy))
        large.current_hp = large.max_health = 10
        enemy.current_hp = enemy.max_health = 10
        large.current_mana, enemy.current_mana = 0, 1
        enemy.base_stats.attack = 5
        board.perform_action(self.attack(large, enemy))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), enemy.unit_id)
        self.assertIn('counter', {o.action_code for o in board.pending_chain.options_by_unit[enemy.unit_id]})
        self.play(board, dict(type='chain_react', unit_id=enemy.unit_id, action_code='counter'))
        medium, = self.stones(board, 'medium_stone')
        self.assertEqual((medium.player_id, medium.summoner_id, medium.turn_ready), (1, large.unit_id, False))
        self.assertEqual(large.current_hp, 10 - board.damage_rule.calculate_damage(5, 5))
        self.assertEqual((enemy.attacks_used, large.attacks_used), (0, 1))

    def test_hidden_enemy_blocks_full_summon_body_without_exposing_identity(self):
        from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer

        large = create_hero('excel_r197', 1)
        enemy, hidden = create_hero('bard', 2), create_hero('elite_soldier', 2)
        board = self.make_board([(large, 4, 4), (enemy, 7, 4), (hidden, 5, 8)], (large, enemy))
        hidden.add_status(core.StatusEffect('隐身'))
        forbidden = self.summon(large, 'medium', 4, 7)
        allowed = self.summon(large, 'medium', 7, 6)
        view = battle_state_for_viewer(board, large.player_id)
        active = next(unit for unit in view['active_units'] if unit['unit_id'] == large.unit_id)
        preview = next(action['preview'] for action in active['actions']['actions']
                       if action['code'] == 'summon_medium_stone')
        self.assertNotIn(hidden.unit_id, {unit['id'] for unit in view['units']})
        self.assertNotIn(hidden.unit_id, str(preview))
        skill = large.get_skill('summon_medium_stone')
        with self.assertRaises(core.ActionError):
            board.perform_action(forbidden)
        self.assertEqual((skill.uses_this_battle, self.stones(board, 'medium_stone')), (0, []))
        self.play(board, allowed)
        medium, = self.stones(board, 'medium_stone')
        self.assertEqual(medium.position, core.Position(7, 6))
        self.assertTrue(hidden.is_stealthed())
        self.assertNotIn(hidden.position, board.unit_cells(medium))
