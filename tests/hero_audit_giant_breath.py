"""Giant Dragon's remote breath with ordinary shields, Guard Roar and Frost."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


BREATH = 'giant_remote_breath'


class GiantBreath(GoldHornAudit):
    compare = GreatGodChoices.compare

    @staticmethod
    def breath(actor, columns, rows):
        return {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': BREATH,
                'cells': [core.Position(x, y).to_dict() for x in columns for y in rows]}

    def breath_free_choice(self):
        actor = create_hero('excel_r154', 1)
        first, second, edge, outside = (create_hero('elite_soldier', 2) for _ in range(4))
        battle = self.make_board([(actor, 1, 5), (first, 4, 5), (second, 5, 6), (edge, 0, 5), (outside, 8, 5)],
                                 (actor, first, second, edge, outside))
        actor.current_hp, actor.current_mana = 0.25, 3
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        first.current_hp = second.current_hp = 0.5
        edge.current_hp = edge.max_health = 12
        edge.shields = 1
        outside_hp = outside.current_hp
        cast = self.breath(actor, (4, 5), (5, 6))
        clipped = self.breath(actor, (0,), (5, 6))
        far = self.breath(actor, (7, 8), (5, 6))
        with self.assertRaises(core.ActionError):
            battle.perform_action(far)
        self.assertEqual(actor.current_mana, 3)

        def play(board, action):
            source, guarded, distant = (board.get_unit(unit.unit_id) for unit in (actor, edge, outside))
            skill = source.get_skill(BREATH)
            self.assertEqual({(cell['x'], cell['y']) for cell in action['cells']}, {(4, 5), (4, 6), (5, 5), (5, 6)})
            board.perform_action(action)
            self.settle(board)
            self.assertNotIn(first.unit_id, board.units)
            self.assertNotIn(second.unit_id, board.units)
            self.assertEqual((source.current_mana, skill.uses_this_turn, distant.current_hp), (3, 1, outside_hp))
            board.perform_action(clipped)
            self.settle(board)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1, 2))
            self.assertEqual((guarded.current_hp, guarded.total_shields()), (12, 0))
            source.current_mana = 2
            with self.assertRaises(core.ActionError):
                board.perform_action(clipped)
            self.assertEqual((source.current_mana, guarded.current_hp, skill.uses_this_turn), (2, 12, 2))
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            source.current_mana = 0
            board.perform_action(clipped)
            self.settle(board)
            damage = board.damage_rule.calculate_damage(source.stat('attack'), guarded.stat('defense'))
            self.assertEqual((source.current_mana, skill.uses_this_turn, guarded.current_hp), (0, 1, 12 - damage))
            return dict(defeated=[first.unit_id, second.unit_id], edge_hp=guarded.current_hp, mana=source.current_mana)

        self.compare(battle, actor, '斜对角两残血均在一个远程2×2，另有盾目标在可截断的棋盘左缘', cast, play)

    def roar_breath_free_choice(self):
        actor, target = create_hero('excel_r154', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 5, 5), (target, 8, 5)], (actor, target))
        actor.current_hp, actor.current_mana = 0.25, 0
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        target.base_stats.defense = 2
        target.shields = 1
        damage = battle.damage_rule.calculate_damage(actor.stat('attack') - 1, target.stat('defense'))
        self.assertGreater(battle.damage_rule.calculate_damage(actor.stat('attack'), target.stat('defense')), damage)
        target.current_hp = damage
        cast = self.breath(actor, (7, 8), (5, 6))

        self.save_board(battle, actor, '龙吼前普通护盾对照')
        plain = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        ordinary = plain.get_unit(target.unit_id)
        plain.perform_action(cast)
        self.settle(plain)
        self.assertEqual((ordinary.current_hp, ordinary.total_shields()), (damage, 0))
        self.assertTrue(ordinary.alive)

        battle.perform_action({'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'giant_guard_roar'})
        self.settle(battle)
        self.assertTrue(actor.has_status('龙吼。守'))
        self.assertTrue(battle.build_queued_action(cast).payload['half_ignore_shield'])

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            victim = board.get_unit(target.unit_id)
            self.assertIn(victim.position.to_dict(), action['cells'])
            self.assertEqual(victim.total_shields(), 1)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((victim.current_hp, victim.total_shields(), source.current_mana), (0, 0, 0))
            self.assertNotIn(victim.unit_id, board.units)
            return dict(defeated=victim.unit_id, half_pierce_damage=damage, mana=source.current_mana)

        self.compare(battle, actor, '实际龙吼后，场上唯一可命中的残血敌人戴盾，半破魔仍可击破', cast, play)

    def frost_adds_to_both_breath_costs(self):
        actor, frost, target = (create_hero(code, side) for code, side in
                                (('excel_r154', 1), ('excel_r216', 2), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 5, 5), (frost, 11, 5), (target, 8, 5)], (frost, actor, target))
        target.current_hp = target.max_health = 12
        battle.perform_action({'type': 'skill', 'unit_id': frost.unit_id, 'skill_code': 'frost_weather'})
        self.settle(battle)
        self.assertTrue(battle.unit_in_weather('寒霜', actor))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), actor)
        skill = actor.get_skill(BREATH)
        actor.current_mana = 0
        cast = self.breath(actor, (7, 8), (5, 6))
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        self.assertEqual((actor.current_mana, target.current_hp, skill.uses_this_turn), (0, 12, 0))
        actor.current_mana = 1
        battle.perform_action(cast)
        self.settle(battle)
        damage = battle.damage_rule.calculate_damage(actor.stat('attack'), target.stat('defense'))
        self.assertEqual((actor.current_mana, target.current_hp, skill.uses_this_turn), (0, 12 - damage, 1))
        actor.current_mana = 2
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        self.assertEqual((actor.current_mana, target.current_hp, skill.uses_this_turn), (2, 12 - damage, 1))
        actor.current_mana = 3
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual((actor.current_mana, target.current_hp, skill.uses_this_turn), (0, 12 - 2 * damage, 2))
