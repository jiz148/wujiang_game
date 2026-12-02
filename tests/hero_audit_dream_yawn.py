"""Exercise Dream Demon's yawn and its end condition through battle actions."""
from pathlib import Path

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DreamYawn(Factory):
    def resource_cycle_and_hits(self):
        observations = []
        for hit_caster in (True, False):
            with self.subTest(hit_caster=hit_caster):
                battle = core.Battle(width=10, height=10)
                caster, enemy = create_hero('excel_r095', 1), create_hero('excel_r031', 2)
                battle.add_unit(caster, core.Position(3, 3))
                battle.add_unit(enemy, core.Position(4, 3))
                battle.configure_turn_order([caster.unit_id, enemy.unit_id])
                battle.start_battle()
                enemy.base_stats.attack = 2
                enemy.base_stats.defense = 3
                caster.current_mana, enemy.current_mana, enemy.current_hp = 3, 2, 0.5
                payload = dict(type='skill', unit_id=caster.unit_id, skill_code='yawn',
                               target_unit_id=enemy.unit_id)
                battle.perform_action(payload)
                self.settle(battle)
                self.assertTrue(enemy.has_status('哈欠'))
                self.assertEqual((enemy.current_hp, enemy.current_mana, caster.current_mana), (0.5, 2, 2))
                with self.assertRaises(core.ActionError):
                    battle.perform_action(payload)
                self.assertEqual(caster.current_mana, 2)

                battle.perform_action(dict(type='end_turn'))
                self.assertEqual(battle.active_turn_unit_id, enemy.unit_id)
                self.assertEqual((enemy.current_hp, enemy.current_mana, caster.current_mana), (0.75, 1, 3))
                self.assertTrue(enemy.cannot_move)
                with self.assertRaises(core.ActionError):
                    battle.perform_action(dict(type='move', unit_id=enemy.unit_id, x=5, y=3))
                self.assertEqual(enemy.position, core.Position(4, 3))

                if not hit_caster:
                    battle.perform_action(dict(type='end_turn'))
                    self.assertEqual(battle.active_turn_unit_id, caster.unit_id)
                    self.assertTrue(enemy.has_status('哈欠'))
                    self.assertEqual((enemy.current_hp, enemy.current_mana), (0.75, 1))
                attacker, defender = (enemy, caster) if hit_caster else (caster, enemy)
                hp = defender.current_hp
                battle.perform_action(dict(type='attack', unit_id=attacker.unit_id,
                                           target_unit_id=defender.unit_id))
                self.settle(battle)
                self.assertTrue(defender.alive)
                self.assertLess(defender.current_hp, hp)
                self.assertFalse(enemy.has_status('哈欠'))
                self.assertFalse(enemy.cannot_move)
                observations.append(dict(hit_caster=hit_caster, hp_before=hp,
                                         hp_after=defender.current_hp, yawn_ended=True))
        atomic_json(Path('yawn.json'), dict(hit_results=observations, turn_start=[0.75, 1, 3]))
