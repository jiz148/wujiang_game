"""R155 电锯风暴的正式回合、连锁和标准 AI 用例。"""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.chainsaw_rose import ChainsawStormField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


STORM = 'chainsaw_storm'
SHIFT = 'storm_shift'


class RoseStormAudit(GreatGodChoices):
    @staticmethod
    def area(left, top):
        return [core.Position(x, y) for x in range(left, left + 5)
                for y in range(top, top + 5)]

    def area_action(self, actor, skill, left, top):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=skill,
                    cells=[cell.to_dict() for cell in self.area(left, top)])

    def play_action(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def visible_storm(self, battle, actor, expected=None):
        fields = [effect for effect in battle.field_effects
                  if isinstance(effect, ChainsawStormField) and effect.source_id == actor.unit_id]
        self.assertEqual(len(fields), 1)
        field = fields[0]
        public = field.to_public_dict(battle)
        self.assertEqual(public['board_marker'], '锯')
        self.assertIsNone(public['duration'])
        positions = {core.Position(cell['x'], cell['y']) for cell in public['cells']}
        self.assertEqual(len(positions), 25)
        self.assertEqual(positions, field.cells)
        if expected is not None:
            self.assertEqual(positions, set(expected))
        return field

    def storm_window(self, battle, target):
        battle.perform_action({'type': 'end_turn'})
        self.assertIsNotNone(battle.pending_chain)
        action = battle.pending_chain.queued_action
        self.assertEqual(action.display_name, '电锯风暴')
        self.assertEqual(action.target_unit_ids, [target.unit_id])
        self.assertTrue(action.payload['ignore_magic_immunity'])
        return action

    def dynamic_snapshots_and_protected_pulse(self):
        rose = create_hero('excel_r155', 1)
        ally = create_hero('bard', 1)
        enemy = create_hero('bard', 2)
        other_rose = create_hero('excel_r155', 2)
        battle = self.make_board([(rose, 2, 2), (ally, 4, 2), (enemy, 5, 3), (other_rose, 2, 3)],
                                 (rose, ally, enemy, other_rose))
        ally.base_stats.speed = enemy.base_stats.speed = 5
        enemy.magic_immunity = True
        enemy.max_health = enemy.current_hp = 12
        ally.max_health = ally.current_hp = 12
        own_hp = rose.current_hp
        other_rose_hp = other_rose.current_hp
        ally_hp = ally.current_hp
        cast = self.area_action(rose, STORM, 0, 0)
        self.save_board(battle, rose, '友方和异侧同名武将在原范围内，魔免敌将在边缘外一格')
        for illegal in (self.area_action(rose, SHIFT, 5, 0), self.area_action(rose, STORM, 8, 0),
                        {**cast, 'cells': cast['cells'][:-1]}):
            with self.assertRaises(core.ActionError):
                battle.perform_action(illegal)
        self.play_action(battle, cast)
        field = self.visible_storm(battle, rose, self.area(0, 0))
        self.assertEqual((ally.stat('speed'), enemy.stat('speed')), (5, 5))
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)

        self.advance(battle, ally)
        self.assertEqual((rose.current_hp, rose.stat('speed'), other_rose.stat('speed')), (own_hp, 4, 4))
        self.assertEqual((ally.stat('speed'), enemy.stat('speed'), enemy.current_hp), (3, 5, 12))
        self.play_action(battle, dict(type='move', unit_id=ally.unit_id, x=5, y=2))
        self.assertFalse(field.contains(battle, ally))
        self.assertEqual(ally.stat('speed'), 3)
        self.advance(battle, enemy)
        self.assertEqual((ally.current_hp, ally.stat('speed'), enemy.stat('speed')), (ally_hp, 5, 5))
        self.play_action(battle, dict(type='move', unit_id=enemy.unit_id, x=4, y=3))
        self.assertTrue(field.contains(battle, enemy))
        self.assertEqual(enemy.stat('speed'), 5)

        self.storm_window(battle, enemy)
        self.settle(battle)
        raw_damage = battle.damage_rule.calculate_damage(5, enemy.stat('defense'))
        self.assertEqual(enemy.current_hp, 12 - raw_damage)
        self.assertIs(battle.current_turn_unit(), other_rose)
        self.assertEqual((other_rose.stat('speed'), enemy.stat('speed')), (4, 3))
        self.advance(battle, rose)
        self.assertEqual((other_rose.current_hp, enemy.current_hp), (other_rose_hp, 12 - raw_damage))
        self.advance(battle, enemy)
        self.assertEqual(enemy.stat('speed'), 3)
        self.play_action(battle, dict(type='move', unit_id=enemy.unit_id, x=4, y=4))
        before_protected = enemy.current_hp
        protection = enemy.get_skill('protection')
        mana = enemy.current_mana
        pulse = self.storm_window(battle, enemy)
        self.assertTrue(protection.can_react_with_payload(battle, enemy, pulse,
                                                         {'target_unit_id': enemy.unit_id})[0])
        self.play_action(battle, dict(type='chain_react', unit_id=enemy.unit_id,
                                      action_code='protection', target_unit_id=enemy.unit_id))
        self.assertEqual((enemy.current_hp, enemy.current_mana), (before_protected, mana - 1))
        self.assertEqual(protection.uses_this_battle, 1)
        self.assertIs(battle.current_turn_unit(), other_rose)

        self.advance(battle, rose)
        self.assertEqual((ally.stat('speed'), enemy.stat('speed')), (5, 3))
        old_positions = [unit.position for unit in (rose, ally, enemy, other_rose)]
        for left in (-1, 6):
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.area_action(rose, SHIFT, left, 0))
        self.play_action(battle, self.area_action(rose, SHIFT, 5, 0))
        revised = self.visible_storm(battle, rose, self.area(5, 0))
        self.assertIsNot(revised, field)
        self.assertEqual([unit.position for unit in (rose, ally, enemy, other_rose)], old_positions)
        self.assertEqual((ally.stat('speed'), enemy.stat('speed')), (5, 3))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.area_action(rose, SHIFT, 6, 0))
        self.advance(battle, ally)
        self.assertEqual((ally.stat('speed'), enemy.stat('speed')), (3, 5))
        self.assertEqual(enemy.current_hp, before_protected)
        self.advance(battle, rose)
        self.assertEqual(ally.current_hp, ally_hp - battle.damage_rule.calculate_damage(5, ally.stat('defense')))
        self.play_action(battle, self.area_action(rose, SHIFT, 10, 0))
        permanent = self.visible_storm(battle, rose, self.area(10, 0))
        for _ in range(6):
            self.advance(battle, rose)
        self.assertIs(self.visible_storm(battle, rose, self.area(10, 0)), permanent)
        self.assertEqual((rose.current_hp, other_rose.current_hp), (own_hp, other_rose_hp))
        atomic_json(Path('outcome.json'), dict(cast=cast, unprotected_damage=raw_damage,
                    protected_damage=0, protection_mana=1, old_position_slow=3,
                    new_position_slow_next_turn=3, owner_shifts=2,
                    persisted_owner_turns=6, final_cells=permanent.to_public_dict(battle)['cells']))

    def permanent_pulse_after_caster_death(self):
        rose = create_hero('excel_r155', 1)
        ally = create_hero('bard', 1)
        attacker = create_hero('bard', 2)
        battle = self.make_board([(rose, 2, 2), (ally, 8, 2), (attacker, 3, 2)], (rose, attacker, ally))
        rose.current_hp = 0.25
        attacker.base_stats.attack = 10
        attacker.max_health = attacker.current_hp = 12
        self.save_board(battle, rose, '玫瑰放置风暴后被圈内敌人普攻击破，双方仍有存活武将')
        self.play_action(battle, self.area_action(rose, STORM, 0, 0))
        storm = self.visible_storm(battle, rose, self.area(0, 0))
        self.advance(battle, attacker)
        attack = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=rose.unit_id)
        self.play_action(battle, attack)
        self.assertFalse(rose.alive)
        self.assertNotIn(rose.unit_id, battle.units)
        self.assertIsNone(battle.winner)
        self.assertIs(self.visible_storm(battle, rose), storm)
        self.storm_window(battle, attacker)
        self.settle(battle)
        expected = battle.damage_rule.calculate_damage(5, attacker.stat('defense'))
        self.assertEqual(attacker.current_hp, 12 - expected)
        self.assertIs(self.visible_storm(battle, rose), storm)
        self.assertIs(battle.current_turn_unit(), ally)
        atomic_json(Path('outcome.json'), dict(killing_action=attack, caster_destroyed=True,
                    victim_before=12, victim_after=attacker.current_hp, storm_damage=expected,
                    next_turn=ally.unit_id))

    def compare_profitable_area(self, *, shift):
        rose = create_hero('excel_r155', 1)
        ally = create_hero('bard', 1)
        east = create_hero('bard', 2)
        southeast = create_hero('bard', 2)
        x = 10 if shift else 8
        battle = self.make_board([(rose, 5, 5), (ally, 4, 4), (east, x, 4), (southeast, x, 6)],
                                 (rose, east, southeast, ally))
        rose.current_mana = 0
        if shift:
            self.play_action(battle, self.area_action(rose, STORM, 2, 3))
            self.assertTrue(self.visible_storm(battle, rose).contains(battle, ally))
        rose.attacks_used = rose.attack_actions_per_turn()
        rose.normal_move_actions_used = rose.normal_move_actions_per_turn()
        code = SHIFT if shift else STORM
        control = self.area_action(rose, code, 7 if shift else 5, 3)

        def play(board, action):
            source = board.get_unit(rose.unit_id)
            friend = board.get_unit(ally.unit_id)
            enemies = [board.get_unit(unit.unit_id) for unit in (east, southeast)]
            units = [source, friend, *enemies]
            positions = [unit.position for unit in units]
            self.play_action(board, action)
            field = self.visible_storm(board, source)
            self.assertFalse(field.contains(board, friend))
            self.assertEqual([unit.position for unit in units], positions)
            self.assertEqual(source.current_mana, 0)
            self.assertEqual(source.get_skill(code).uses_this_battle, 1)
            self.assertEqual(field.contains(board, source), not shift)
            losses = []
            for enemy in enemies:
                self.assertTrue(field.contains(board, enemy))
                if board.current_turn_unit() is not enemy:
                    self.advance(board, enemy)
                before = enemy.current_hp = enemy.max_health = 2
                self.storm_window(board, enemy)
                self.settle(board)
                expected = board.damage_rule.calculate_damage(5, enemy.stat('defense'))
                self.assertEqual(enemy.current_hp, before - expected)
                losses.append(expected)
            self.assertEqual(friend.current_hp, friend.max_health)
            return dict(enemy_ids=[enemy.unit_id for enemy in enemies], enemy_hp_losses=losses,
                        ally_covered=False, self_covered=not shift, mana_spent=0,
                        final_unit_positions=[position.to_dict() for position in positions])

        label = '把风暴移开友军并覆盖两名敌军' if shift else '让风暴覆盖玫瑰和两名敌军，避开邻近友军'
        self.compare(battle, rose, label, control, play)

    def standard_places_profitable_storm(self):
        self.compare_profitable_area(shift=False)

    def standard_shifts_profitable_storm(self):
        self.compare_profitable_area(shift=True)
