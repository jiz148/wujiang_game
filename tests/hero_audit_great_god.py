"""Formal shape, lethal-trigger, and recipient checks for 大神 (R147)."""

from pathlib import Path
import random
import time

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class GreatGodAudit(Factory):
    def make_board(self, pieces, turn_order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        for i in range(30 - len(pieces)):
            background = create_hero('elite_soldier', 1 + (i % 2))
            battle.add_unit(background, core.Position(1 + i % 13, 12 + i // 13))
        battle.configure_turn_order([unit.unit_id for unit in turn_order])
        battle.start_battle()
        return battle

    def threat_board(self, *, blocked=False):
        god = create_hero('excel_r147', 1)
        enemy = create_hero('bard', 2)
        enemy.base_stats.attack = 4
        pieces = [(god, 4, 4), (enemy, 7, 4)]
        if blocked:
            pieces.append((create_hero('elite_soldier', 1), 5, 5))
        battle = self.make_board(pieces, (enemy, god))
        god.current_hp = 0.5
        payload = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=god.unit_id)
        return battle, god, enemy, payload

    def lethal_hit_recalculates_defense(self):
        battle, god, enemy, payload = self.threat_board()
        form = god.get_skill('god_form')
        self.assertTrue(form.can_transform(battle, god))
        normal_damage = battle.damage_rule.calculate_damage(enemy.stat('attack'), god.stat('defense'))
        self.assertGreaterEqual(normal_damage, god.current_hp)
        before = god.current_hp
        wall_start, cpu_start = time.perf_counter(), time.process_time()
        battle.perform_action(payload)
        self.settle(battle)
        wall_ms = (time.perf_counter() - wall_start) * 1000
        cpu_ms = (time.process_time() - cpu_start) * 1000
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=len(battle.all_units()), selection='敌将正式普攻触发濒死神化',
            before=before, after=god.current_hp, samples_wall_cpu_ms=[[wall_ms, cpu_ms]],
            verified_components=['GodFatalTransformationTrait'], target=god.unit_id,
            action=payload, normal_damage=normal_damage, transformed=god.has_status('神化'),
        ))
        self.assertTrue(god.alive)
        self.assertTrue(god.has_status('神化'))
        self.assertEqual(form.uses_this_battle, 1)
        self.assertEqual(god.position, core.Position(4, 4))
        self.assertEqual(len(battle.unit_cells(god)), 9)
        expected_damage = battle.damage_rule.calculate_damage(enemy.stat('attack'), 8)
        self.assertAlmostEqual(before - god.current_hp, expected_damage, places=4)

    def blocked_expansion_does_not_save_hp(self):
        battle, god, _, payload = self.threat_board(blocked=True)
        form = god.get_skill('god_form')
        self.assertFalse(form.can_transform(battle, god))
        battle.perform_action(payload)
        self.settle(battle)
        self.assertFalse(god.alive)
        self.assertFalse(god.has_status('神化'))
        self.assertEqual(form.uses_this_battle, 0)

    def front_declared_recipients(self):
        god = create_hero('excel_r147', 1)
        hisoka = create_hero('excel_r156', 2)
        leaves, enters = (create_hero('elite_soldier', 2) for _ in range(2))
        ally = create_hero('elite_soldier', 1)
        pieces = [(god, 5, 5), (hisoka, 8, 5), (leaves, 10, 6), (enters, 11, 4), (ally, 9, 5)]
        battle = self.make_board(pieces, (god, hisoka))
        for unit in (hisoka, leaves, enters, ally):
            unit.max_health = unit.current_hp = 12
        battle.perform_action(dict(type='skill', unit_id=god.unit_id, skill_code='god_form'))
        self.settle(battle)
        self.assertTrue(god.has_status('神化'))
        skill = god.get_skill('god_front')
        cells = next(cells for cells in skill.patterns(battle, god) if core.Position(10, 6) in cells)
        self.assertEqual(set(cells), {core.Position(x, y) for x in range(7, 11) for y in range(4, 8)})
        payload = dict(type='skill', unit_id=god.unit_id, skill_code=skill.code,
                       cells=[cell.to_dict() for cell in cells])
        battle.perform_action(payload)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), hisoka.unit_id)
        self.assertEqual(set(battle.pending_chain.queued_action.target_unit_ids),
                         {hisoka.unit_id, leaves.unit_id, ally.unit_id})
        battle.move_unit(leaves, core.Position(11, 6), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(enters, core.Position(10, 4), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                   action_code='hisoka_reactive_move', x=8, y=6))
        self.settle(battle)
        atomic_json(Path('outcome.json'), {
            name: dict(position=unit.position.to_dict(), hp=unit.current_hp)
            for name, unit in [('stays_enemy', hisoka), ('stays_ally', ally), ('leaves', leaves), ('enters', enters)]
        })
        self.assertLess(hisoka.current_hp, 12)
        self.assertLess(ally.current_hp, 12)
        self.assertEqual(leaves.current_hp, 12)
        self.assertEqual(enters.current_hp, 12)
        self.assertEqual(skill.uses_this_turn, 1)

    def piercing_declared_recipients(self):
        god = create_hero('excel_r147', 1)
        hisoka = create_hero('excel_r156', 2)
        stays, leaves, enters = (create_hero('elite_soldier', 2) for _ in range(3))
        pieces = [(god, 5, 5), (stays, 6, 5), (leaves, 7, 5), (hisoka, 8, 5), (enters, 7, 6)]
        battle = self.make_board(pieces, (god, hisoka))
        for unit in (hisoka, stays, leaves, enters):
            unit.max_health = unit.current_hp = 12
        god.current_mana = 3
        battle.perform_action(dict(type='skill', unit_id=god.unit_id, skill_code='piercing_strike',
                                   direction={'dx': 1, 'dy': 0}))
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), hisoka.unit_id)
        self.assertEqual(set(battle.pending_chain.queued_action.target_unit_ids),
                         {hisoka.unit_id, stays.unit_id, leaves.unit_id})
        battle.move_unit(leaves, core.Position(6, 6), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(enters, core.Position(7, 5), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                   action_code='hisoka_reactive_move', x=8, y=6))
        self.settle(battle)
        atomic_json(Path('outcome.json'), {
            'stays_hp': stays.current_hp, 'leaves_hp': leaves.current_hp, 'enters_hp': enters.current_hp,
            'hisoka_hp': hisoka.current_hp, 'landing': god.position.to_dict(), 'mana': god.current_mana,
        })
        self.assertLess(stays.current_hp, 12)
        self.assertEqual(leaves.current_hp, 12)
        self.assertEqual(hisoka.current_hp, 12)
        self.assertEqual(enters.current_hp, 12)
        self.assertEqual(god.position, core.Position(9, 5))
        self.assertEqual(god.current_mana, 1.5)

    def piercing_landing_blocked_by_reaction(self):
        god = create_hero('excel_r147', 1)
        hisoka = create_hero('excel_r156', 2)
        stays = create_hero('elite_soldier', 2)
        battle = self.make_board([(god, 5, 5), (stays, 6, 5), (hisoka, 8, 5)], (god, hisoka))
        stays.max_health = stays.current_hp = 12
        god.current_mana = 3
        battle.perform_action(dict(type='skill', unit_id=god.unit_id, skill_code='piercing_strike',
                                   direction={'dx': 1, 'dy': 0}))
        self.assertEqual(battle.pending_chain.current_unit_id(), hisoka.unit_id)
        battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                   action_code='hisoka_reactive_move', x=9, y=5))
        self.settle(battle)
        self.assertLess(stays.current_hp, 12)
        self.assertEqual(hisoka.position, core.Position(9, 5))
        self.assertEqual(god.position, core.Position(5, 5))
        self.assertEqual(god.current_mana, 1.5)

    def phoenix_shared_charge(self):
        phoenix = create_hero('excel_r058', 1)
        enemy = create_hero('elite_soldier', 2)
        battle = self.make_board([(phoenix, 5, 5), (enemy, 10, 5)], (phoenix, enemy))
        enemy.max_health = enemy.current_hp = 12
        self.assertEqual(phoenix.current_mana, 5)
        phoenix.attacks_used = 1
        battle.perform_action(dict(type='skill', unit_id=phoenix.unit_id,
                                   skill_code='phoenix_fire_descent', direction={'dx': 1, 'dy': 0}))
        self.settle(battle)
        self.assertLess(enemy.current_hp, 12)
        self.assertEqual(phoenix.position, core.Position(11, 5))
        self.assertEqual(phoenix.attacks_used, 0)
        self.assertEqual(phoenix.current_mana, 0)
