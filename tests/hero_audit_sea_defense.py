"""R176 real enemy defense distinguishes area damage from harmless actions."""

from pathlib import Path

from hero_audit_sea_entitlement import SeaEntitlementAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.skill_damage_catalog import skill_declares_damage
from wujiang.tools.ai_stress import atomic_json


class SeaDefenseAudit(SeaEntitlementAudit):
    def standard_defender_protects_against_both_area_skills(self):
        outcomes = {}
        for code in (self.wave, "water_dragon_bomb"):
            actor, target, reserve = (create_hero(hero, side) for hero, side in (
                ("excel_r176", 1), ("excel_r175", 2), ("bard", 2)))
            board = self.make_board([(actor, 5, 5), (target, 7, 5), (reserve, 14, 4)], (actor, reserve))
            actor.current_mana, target.current_mana, target.mana_points = 2, 1, 0
            target.current_hp = 0.25
            skill = actor.get_skill(code)
            action = next(self.skill(actor, code, cells=[cell.to_dict() for cell in cells])
                          for cells in skill.patterns(board, actor)
                          if {unit.unit_id for unit in board.effect_units_at_cells(cells, ignore=actor)} == {target.unit_id})
            defensive_action = dict(type="chain_react", unit_id=target.unit_id, action_code="protection")
            self.save_board(board, actor, "真实范围伤害可击破敌军，敌方恰有一魔可用保护", area_code=code)

            def declare(world):
                world.perform_action(action)
                self.assertIsNotNone(world.pending_chain)
                defender = world.get_unit(target.unit_id)
                self.assertEqual(world.pending_chain.current_unit_id(), defender.unit_id)
                options = world.reaction_snapshot_for(defender)["actions"]
                self.assertIn("protection", {option["action_code"] for option in options})
                return defender, options

            declare(board)
            self.play(board, defensive_action)
            self.assertEqual((target.current_hp, target.current_mana), (0.25, 0))
            danger = self.restore()
            declare(danger)
            self.settle(danger)
            self.assertNotIn(target.unit_id, danger.units)
            standard = self.restore()
            defender, choices = declare(standard)
            response = ai.choose_chain_reaction(standard, defender, choices, "standard")
            if response is None:
                self.settle(standard)
            else:
                self.play(standard, response)
            outcomes[code] = dict(damaging=skill_declares_damage(skill), standard=response,
                                  surviving_hp=defender.current_hp, manual=defensive_action)
        atomic_json(Path("outcome.json"), outcomes)
        for code, outcome in outcomes.items():
            with self.subTest(skill=code):
                self.assertTrue(outcome["damaging"])
                self.assertEqual((outcome["standard"] or {}).get("action_code"), "protection")
                self.assertEqual(outcome["surviving_hp"], 0.25)
