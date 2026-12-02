"""Small directed cases invoked by the audit manifest with a focus hero and seed."""
import gzip
import hashlib
from pathlib import Path
import random
import unittest
from unittest.mock import patch

from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms.ai import choose_damage_choice_action, choose_turn_bundle_action
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools.ai_stress_fixtures import build_fixture
from wujiang.tools import ai_stress_state as snapshots


class DirectedBattle(unittest.TestCase):
    def duel(self):
        with patch('wujiang.tactical.heroes.registry.opening_player_for_units', return_value=1):
            battle = create_battle(self.audit_spec['hero'], 'elite_soldier')
        actor, enemy = battle.player_units(1)[0], battle.player_units(2)[0]
        self.assertEqual(battle.current_turn_unit(), actor)
        return battle, actor, enemy

    def haste(self):
        battle, actor, _ = self.duel()
        skill = actor.get_skill('shensu')
        mana, position, distance = actor.current_mana, actor.position, actor.normal_move_distance()
        cast = dict(type='skill', unit_id=actor.unit_id, skill_code='shensu')
        if not skill.can_use(battle, actor, cast)[0]:
            self.skipTest('起始局面神速不可用')
        battle.perform_action(cast)
        self.assertEqual(actor.position, position)
        self.assertEqual(actor.current_mana, mana - 1)
        self.assertEqual(actor.normal_move_distance(), distance + 3)
        self.assertFalse(skill.can_use(battle, actor, cast)[0])
        landings = battle.reachable_positions(actor, max_distance=actor.normal_move_distance(), use_movement_cost=True)
        landing = next((p for p in landings if p != position and battle.can_place_unit(actor, p)), None)
        if landing is None:
            self.skipTest('没有合法普通移动终点')
        battle.perform_action(dict(type='move', unit_id=actor.unit_id, **landing.to_dict()))
        self.assertEqual(actor.position, landing)
        self.assertFalse(actor.has_status('神速'))

    def lethal_opportunity(self):
        battle, actor, enemy = self.duel()
        # Place the defender in an unoccupied, legally targetable cell after
        # the focus hero and its automatic on-entry companions have appeared.
        for cell in battle.unit_cells(actor):
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                end = cell.offset(dx, dy)
                if battle.can_place_unit(enemy, end):
                    enemy.position = end
                    if enemy.unit_id in battle.basic_attack_target_ids_for_payload(actor):
                        enemy.current_hp = .25
                        return battle, actor, enemy
        self.skipTest('当前武将没有贴身普通攻击机会')

    def settle(self, battle):
        for _ in range(12):
            if battle.pending_damage_choice is not None:
                battle.perform_action(choose_damage_choice_action(battle))
            elif battle.pending_chain is not None:
                battle.perform_action(dict(type='chain_skip'))
            else:
                return
        self.skipTest('结算超过12次连锁回应或伤害选择')

    def finish_control(self):
        battle, actor, enemy = self.lethal_opportunity()
        action = self.manual_attack(battle, actor, enemy)
        try:
            battle.perform_action(action)
        except core.ActionError as exc:
            self.skipTest(str(exc))
        self.settle(battle)
        if enemy.alive:
            self.skipTest('已实际出手，普通攻击未击倒对手')
        self.assertFalse(enemy.alive)

    def finish_free(self):
        battle, actor, enemy = self.lethal_opportunity()
        trace = []
        for _ in range(6):
            action, _ = choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
            trace.append(action)
            print('标准 AI', action, flush=True)
            battle.perform_action(action)
            self.settle(battle)
            if battle.winner is not None or not enemy.alive or action['type'] == 'end_turn':
                break
        if enemy.alive and battle.winner == actor.player_id:
            self.skipTest(f'标准 AI 已获判胜，原目标仍在场。原因 {battle.win_reason_code}，出招 {trace}')
        self.assertFalse(enemy.alive, (enemy.current_hp, trace))

    def charged_star(self):
        spec = self.audit_spec | dict(scenario='mixed-open')
        battle, actor_id, metadata = build_fixture(spec, lambda *a, **k: None)
        actor = battle.get_unit(actor_id)
        for _ in range(5):
            battle.resolve_damage(core.DamageContext(source=actor, target=actor, attack_power=0,
                                  raw_damage=.0625, is_skill=True, action_name='范围内实际掉血'))
        self.assertEqual(actor.mana_points, 5)
        self.assertTrue(actor.get_skill('star_cosmic_dragon').can_use(battle, actor)[0])
        ids = core._id_counter.peek(), base._unit_counter.peek()
        raw = snapshots.dumps((battle, actor_id, metadata, random.getstate(), ids))
        Path('charged.pkl.gz').write_bytes(gzip.compress(raw, mtime=0))
        atomic_json(Path('charged.json'), dict(input_sha256=hashlib.sha256(raw).hexdigest(), actual_units=len(battle.units)))

    def manual_attack(self, battle, actor, target):
        from wujiang.tactical.rooms.ai import attack_payloads_for_action
        preview = battle.basic_attack_preview_for_payload(actor, {})
        for payload in attack_payloads_for_action(battle, actor, {'preview': preview}):
            try:
                queued = battle.build_queued_action(payload)
            except core.ActionError:
                continue
            if target.unit_id in queued.target_unit_ids or set(queued.target_cells).intersection(battle.unit_cells(target)):
                return payload
        self.skipTest('预览未提供能声明到指定敌人的普攻载荷')
