"""Cross-team skill, reaction and AI checks for battles with multiple opponents."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Battle, DamageContext, Position
from wujiang.tactical.heroes.registry import create_hero


class MultigroupHeroTests(unittest.TestCase):
    def setUp(self):
        self.battle = Battle(width=12, height=12)
        self.battle.team_ids = (1, 2, 3, 4)

    def add(self, code, team, x, y):
        unit = create_hero(code, team)
        unit.owner_seat_id = 5 - team
        self.battle.add_unit(unit, Position(x, y))
        return unit

    def test_ship_can_be_previewed_and_summoned_by_teams_three_and_four(self):
        for team, code, x in ((3, "excel_r328", 2), (4, "excel_r329", 8)):
            actor = self.add(code, team, x, 5)
            skill = actor.get_skill("flying_dragon_ship")
            destination = skill.preview(self.battle, actor)["cells"][0]
            skill.execute(self.battle, actor, destination)
            ships = [unit for unit in self.battle.player_units(team)
                     if unit.hero_code == "flying_dragon_ship_atlanta"]
            self.assertEqual(len(ships), 1)
            self.assertEqual(len(self.battle.unit_cells(ships[0])), 6)
            self.assertFalse(skill.destinations(self.battle, actor))

    def test_transfer_uses_first_present_opposing_hero_and_keeps_turn_slot(self):
        actor = self.add("excel_r080", 3, 1, 1)
        absent = self.add("bard", 1, 3, 5)
        absent.banished = True
        recipient = self.add("ellie", 4, 9, 9)
        other = self.add("bard", 2, 10, 10)
        self.battle.configure_turn_order([actor.unit_id, recipient.unit_id, other.unit_id, absent.unit_id])
        self.battle.start_current_turn()
        original_slot = self.battle.unit_turn_slot_id(actor)
        self.battle.perform_action({"type": "skill", "unit_id": actor.unit_id, "skill_code": "camp_transfer"})
        self.assertEqual(actor.player_id, recipient.player_id)
        self.assertEqual(actor.owner_seat_id, recipient.owner_seat_id)
        self.assertEqual(self.battle.unit_turn_slot_id(actor), original_slot)

    def test_shadow_probability_opens_one_event_for_all_opposing_reactors(self):
        victim = self.add("bard", 1, 1, 1)
        self.add("excel_r369", 1, 2, 1)
        reactors = [self.add("excel_r369", team, team, 5) for team in (3, 4)]
        ctx = DamageContext(reactors[0], victim, 4, False, "普攻", actual_damage=0.25)
        for reactor in reactors:
            reactor.get_skill("shadow_probability").on_battle_damage(self.battle, ctx)
        self.assertEqual(len(self.battle.pending_followup_actions), 1)
        event = self.battle.pending_followup_actions[0]
        self.assertEqual(event.target_unit_ids, [unit.unit_id for unit in reactors])

    def test_crimson_return_counts_opponents_across_camps(self):
        actor = self.add("excel_r231", 3, 2, 2)
        self.add("bard", 3, 3, 4)
        self.add("bard", 1, 10, 5)
        other = self.add("bard", 4, 5, 10)
        field = next(trait.field for trait in actor.traits if trait.name == "真红复归")
        actor.alive = False
        actor.current_hp = 0
        self.battle.cleanup_dead_units()
        body, cells = field.return_options(self.battle)
        self.assertIs(body, actor)
        self.assertTrue(cells)
        other.banished = True
        self.assertEqual(field.return_options(self.battle), (None, []))

    def test_commander_weather_value_includes_third_party_skills(self):
        actor = self.add("excel_r271", 1, 2, 2)
        enemy = self.add("bard", 2, 9, 9)
        skill = actor.get_skill("melee_warfare")
        prompt = {"kind": "optional_skill_use", "choice_context": {
            "turn_on": True, "skill_code": skill.code, "active_enemy_id": enemy.unit_id,
        }}
        before = skill.ai_optional_choice_score(self.battle, actor, prompt, "use")
        self.add("ellie", 4, 10, 10)
        self.assertGreater(skill.ai_optional_choice_score(self.battle, actor, prompt, "use"), before)

    def test_devour_blast_is_chosen_from_the_original_owners_perspective(self):
        actor = self.add("excel_r351", 3, 1, 1)
        target = self.add("bard", 4, 7, 6)
        self.add("bard", 3, 4, 6)
        self.add("bard", 2, 6, 4)
        trait = next(trait for trait in actor.traits if trait.name == "热源死爆")
        prompt = {"kind": "required_placement", "action_name": "吞噬：选择范内破魔伤害格",
                  "choice_context": {"phase": "blast", "target_unit_id": target.unit_id, "x": 5, "y": 5}}
        self.assertGreater(trait.ai_optional_choice_score(self.battle, actor, prompt, "7,6"), 0)
        self.assertGreater(trait.ai_optional_choice_score(self.battle, actor, prompt, "6,4"), 0)
        self.assertLess(trait.ai_optional_choice_score(self.battle, actor, prompt, "4,6"), 0)

    def test_failure_rerolls_benefit_the_actor_on_failure_and_all_enemies_on_success(self):
        from wujiang.tactical.engine.core import DamageChoiceRequired, MoveContext
        from wujiang.tactical.heroes.disorder_wisp import PoltergeistStatus
        from wujiang.tactical.heroes.mechanics.ice_emperor import FloatingCraneCityField
        from wujiang.tactical.heroes.mechanics.wuchang import WuchangMistField
        from wujiang.tactical.heroes.red_dragon import HotWindStatus
        from wujiang.tactical.rooms.ai import choose_damage_choice_action

        battle = self.battle
        actor = self.add("elite_soldier", 3, 4, 4)
        gamblers = [self.add("excel_r357", team, team, 8) for team in battle.team_ids]
        battle.configure_turn_order([actor.unit_id, *(unit.unit_id for unit in gamblers)])
        city = FloatingCraneCityField()
        battle.add_field_effect(city)
        mist = WuchangMistField(gamblers[0].unit_id)
        wind = HotWindStatus().bind(actor)
        haunt = PoltergeistStatus().bind(actor)
        end = Position(5, 4)
        checks = {
            "poltergeist": lambda: haunt.on_before_move(battle, MoveContext(actor, actor.position, end, [end])),
            "hot_wind": lambda: wind.on_owner_action_declared(battle, "attack", {"unit_id": actor.unit_id}),
            "mist": lambda: mist.on_owner_action_declared(battle, "attack", {"unit_id": actor.unit_id}),
            "crane_city": lambda: city.on_owner_action_declared(
                battle, "skill", {"unit_id": actor.unit_id, "skill_code": "headshot"}),
        }
        battle._damage_choice_active = True
        for name, declare in checks.items():
            for failed in (True, False):
                for index, gambler in enumerate(gamblers):
                    with self.subTest(effect=name, failed=failed, team=gambler.player_id):
                        battle._damage_choice_decisions = ["decline"] * index
                        battle._damage_choice_event_index = 0
                        with patch("wujiang.tactical.prediction.random.random", return_value=0.1 if failed else 0.9), \
                                self.assertRaises(DamageChoiceRequired) as raised:
                            declare()
                        prompt = raised.exception
                        self.assertEqual(prompt.unit_id, gambler.unit_id)
                        self.assertEqual(prompt.kind, "probability_reroll")
                        battle.pending_damage_choice = vars(prompt)
                        helpful = failed == (gambler.player_id == actor.player_id)
                        context = prompt.choice_context
                        self.assertEqual(context["expected_score"] - context["current_score"], 50 if helpful else -50)
                        self.assertEqual(choose_damage_choice_action(battle)["target_unit_id"],
                                         "reroll" if helpful else "decline")
                        battle.pending_damage_choice = None


if __name__ == "__main__":
    unittest.main()
