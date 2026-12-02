"""Use real attacks and spell defense to measure automatic Cat mechanics."""
from pathlib import Path
import time

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class CatTraitsAudit(Factory):
    def threat_board(self, *, cat_starts):
        battle = core.Battle(width=14, height=14)
        cat = create_hero('excel_r142', 1)
        foe = create_hero('excel_r102', 2)
        battle.add_unit(cat, core.Position(4, 4))
        battle.add_unit(foe, core.Position(5, 4) if cat_starts else core.Position(2, 4))
        for i in range(28):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(unit, core.Position(1 + i % 12, 10 + i // 12))
        first, second = (cat, foe) if cat_starts else (foe, cat)
        turn_order = [first.unit_id, second.unit_id]
        turn_order.extend(unit.unit_id for unit in battle.all_units() if unit not in (first, second))
        battle.configure_turn_order(turn_order)
        battle.start_battle()
        self.assertEqual(battle.active_turn_unit_id, first.unit_id)
        return battle, cat, foe

    def two_basic_attacks(self):
        battle, cat, foe = self.threat_board(cat_starts=True)
        foe.max_health = foe.current_hp = 10
        payload = dict(type='attack', unit_id=cat.unit_id, target_unit_id=foe.unit_id)
        self.assertEqual(cat.attack_actions_per_turn(), 2)
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(cat.attacks_used, 1)
        hp_after_first = foe.current_hp
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(payload)
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual(cat.attacks_used, 2)
        self.assertLess(foe.current_hp, hp_after_first)
        with self.assertRaises(core.ActionError):
            battle.perform_action(payload)
        self.assertEqual(cat.attacks_used, 2)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
                                               action=payload, target=foe.unit_id, before=hp_after_first,
                                               after=foe.current_hp, selection='实际第二次普通攻击',
                                               samples_wall_cpu_ms=[sample]))

    def spell_immunity_and_retaliation(self):
        battle, cat, foe = self.threat_board(cat_starts=False)
        self.assertTrue(cat.magic_immunity)
        foe.current_mana = 4
        before = dict(cat_hp=cat.current_hp, attacker_mana=foe.current_mana, attacker_cell=foe.position.to_dict())
        payload = dict(type='skill', unit_id=foe.unit_id, skill_code='pierce',
                       cells=[dict(x=3, y=4), dict(x=4, y=4)])
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(payload)
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual(cat.current_hp, before['cat_hp'])
        self.assertEqual(foe.current_mana, 1.5)
        self.assertIn(foe.position, {core.Position(3, y) for y in (3, 4, 5)})
        self.assertTrue(foe.cannot_move)
        self.assertTrue(foe.has_status('猫叔反制'))
        self.assertFalse(foe.get_skill('pierce').can_use(battle, foe)[0])
        after = dict(cat_hp=cat.current_hp, attacker_mana=foe.current_mana, attacker_cell=foe.position.to_dict())
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
                                               action=payload, target=cat.unit_id, before=before, after=after,
                                               selection='正式敌方穿刺同时触发魔免与反制', samples_wall_cpu_ms=[sample],
                                               verified_components=['PermanentMagicImmunityTrait', 'CatRetaliationTrait']))
        battle.perform_action(dict(type='end_turn'))
        self.assertFalse(foe.has_status('猫叔反制'))
        self.assertFalse(foe.cannot_move)
