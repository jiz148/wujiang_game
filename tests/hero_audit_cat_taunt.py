"""Exercise Cat's Taunt through declaration, reactions and the victim's turn."""
from pathlib import Path

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class CatTauntAudit(Factory):
    def declared_recipients_and_turn(self):
        battle = core.Battle(width=14, height=14)
        cat = create_hero('excel_r142', 1)
        ally = create_hero('elite_soldier', 1)
        stay = create_hero('excel_r031', 2)
        leave, enter = (create_hero('elite_soldier', 2) for _ in range(2))
        for unit, coordinates in ((cat, (4, 4)), (stay, (6, 4)), (ally, (5, 5)),
                                  (leave, (7, 5)), (enter, (8, 5))):
            battle.add_unit(unit, core.Position(*coordinates))
        for i in range(25):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(unit, core.Position(1 + i % 12, 10 + i // 12))
        battle.configure_turn_order([unit.unit_id for unit in battle.all_units()])
        battle.start_battle()
        stay.shields = 1
        cat_mana = cat.current_mana
        before = {unit.unit_id: unit.current_hp for unit in (cat, stay, ally, leave, enter)}
        payload = dict(type='skill', unit_id=cat.unit_id, skill_code='cat_taunt_roar')
        battle.perform_action(payload)
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(set(chain.queued_action.target_unit_ids) - {cat.unit_id},
                         {stay.unit_id, ally.unit_id, leave.unit_id})
        self.assertEqual(len(chain.queued_action.payload['declared_area_cells']), 49)
        battle.move_unit(leave, core.Position(8, 4), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(enter, core.Position(7, 5), via_skill=True, forced=True, triggered_by_reaction=True)
        self.settle(battle)
        statuses = {label: unit.has_status('嘲讽之吼')
                    for label, unit in [('cat', cat), ('stay', stay), ('ally', ally), ('leave', leave), ('enter', enter)]}
        atomic_json(Path('cat-roar.json'), dict(taunted=statuses, stay_shields=stay.total_shields()))
        self.assertEqual(statuses, dict(cat=False, stay=True, ally=True, leave=False, enter=False))
        self.assertEqual({unit.unit_id: unit.current_hp for unit in (cat, stay, ally, leave, enter)}, before)
        self.assertEqual(stay.total_shields(), 0)
        self.assertEqual(cat.current_mana, cat_mana)
        with self.assertRaises(core.ActionError):
            battle.perform_action(payload)

        battle.perform_action(dict(type='end_turn'))
        self.assertEqual(battle.active_turn_unit_id, stay.unit_id)
        battle.perform_action(dict(type='move', unit_id=stay.unit_id, x=5, y=4))
        self.assertEqual(stay.position, core.Position(5, 4))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='attack', unit_id=stay.unit_id, target_unit_id=ally.unit_id))
        taunt = stay.get_status('嘲讽之吼')
        self.assertFalse(taunt.requirement_satisfied)
        before_mana = stay.current_mana
        battle.perform_action(dict(type='attack', unit_id=stay.unit_id, target_unit_id=cat.unit_id))
        self.settle(battle)
        self.assertTrue(taunt.requirement_satisfied)
        self.assertEqual(stay.current_mana, before_mana - 1)
        self.assertTrue(stay.has_status('猫叔反制'))
        self.assertTrue(stay.cannot_move)
        self.assertFalse(stay.get_skill('shensu').can_use(battle, stay)[0])
        battle.perform_action(dict(type='end_turn'))
        self.assertFalse(stay.has_status('嘲讽之吼'))
        self.assertFalse(stay.has_status('猫叔反制'))
        self.assertFalse(stay.cannot_move)
        atomic_json(Path('cat-roar.json'), dict(taunted=statuses, stay_shields=0, no_hp_loss=True,
                                               forced_attack_resolved=True, retaliation_mana=1, locks_expired=True))
