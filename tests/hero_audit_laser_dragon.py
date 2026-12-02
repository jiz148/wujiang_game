"""Keep a signed 30-unit machine-gun input and its formal legal actions."""

from pathlib import Path

from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LaserDragonAudit(GoldHornAudit):
    def machine_gun_before_simplification(self):
        dragon = create_hero('excel_r224', 1)
        focus = [create_hero('elite_soldier', 2) for _ in range(7)]
        guard = create_hero('elite_soldier', 1)
        positions = [(7, 6), (8, 6), (9, 6), (6, 7), (10, 7), (8, 9), (6, 9)]
        pieces = [(dragon, 8, 7), (guard, 7, 8)]
        pieces.extend((unit, x, y) for unit, (x, y) in zip(focus, positions))
        battle = self.make_board(pieces, (dragon, *focus))
        for unit in (*focus, guard):
            unit.max_health = unit.current_hp = 12
            unit.base_stats.defense = 3
        for unit in focus[:3]:
            unit.current_hp = 0.25
        focus[3].shields = 1
        guard.shields = 1
        focus[4].base_stats.defense = 8
        original_mana = dragon.current_mana
        self.assertEqual(original_mana, 0)
        self.save_board(battle, dragon, '30单位，短横线三名残血敌将，另有盾、友军及高守目标供粗排对照')
        self.record_legal_machine_gun(battle, dragon)
        row = [core.Position(x, 6).to_dict() for x in (7, 8, 9)]
        request = dict(type='skill', unit_id=dragon.unit_id, skill_code='machine_gun', cells=row)
        battle.perform_action(request)
        self.settle(battle)
        self.assertEqual(dragon.current_mana, original_mana)
        self.assertEqual(dragon.get_skill('machine_gun').uses_this_turn, 1)
        for unit in focus[:3]:
            self.assertNotIn(unit.unit_id, battle.units)
        self.assertEqual(guard.current_hp, 12)
        self.assertFalse(dragon.get_skill('machine_gun').can_use(battle, dragon, request)[0])

    def record_legal_machine_gun(self, battle, dragon):
        action = next(action for action in battle.action_snapshot_for(dragon)['actions']
                      if action.get('code') == 'machine_gun')
        payloads = ai.skill_payloads_for_action(battle, dragon, action)
        legal = [payload for payload in payloads if ai.payload_is_legal(battle, payload)]
        self.assertGreater(len(legal), 4)
        atomic_json(Path('legal.json'), dict(count=len(legal), legal=legal))
