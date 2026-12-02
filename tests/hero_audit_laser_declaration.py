"""Verify the actual recipient and the laser dragon's strict attack threshold."""

from pathlib import Path

from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LaserDragonDeclaration(GoldHornAudit):
    def machine_gun_frozen_recipients(self):
        dragon = create_hero('excel_r224', 1)
        hisoka = create_hero('excel_r156', 2)
        stays, enters = (create_hero('elite_soldier', 2) for _ in range(2))
        battle = self.make_board([(dragon, 8, 7), (hisoka, 9, 7), (stays, 10, 7), (enters, 11, 8)],
                                 (dragon, hisoka, stays, enters))
        for target in (hisoka, stays, enters):
            target.max_health = target.current_hp = 12
        stays.base_stats.attack = 3
        stays.base_stats.defense = 4
        request = dict(type='skill', unit_id=dragon.unit_id, skill_code='machine_gun',
                       cells=[core.Position(x, 7).to_dict() for x in (9, 10, 11)])
        battle.perform_action(request)
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.current_unit_id(), hisoka.unit_id)
        self.assertEqual(set(chain.queued_action.target_unit_ids), {hisoka.unit_id, stays.unit_id})
        battle.move_unit(enters, core.Position(11, 7), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                   action_code='hisoka_reactive_move', x=9, y=8))
        self.settle(battle)
        atomic_json(Path('outcome.json'), dict(stays=stays.current_hp, left=hisoka.current_hp,
                                              entrant=enters.current_hp, mana=dragon.current_mana))
        self.assertEqual(stays.current_hp, 11)
        self.assertEqual(hisoka.current_hp, 12)
        self.assertEqual(enters.current_hp, 12)
        self.assertEqual(dragon.current_mana, 0)
