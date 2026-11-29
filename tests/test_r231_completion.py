"""R231 answered hexagram, assistant wind, and original-body return rules."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.crimson_savior_r231 import CrimsonHexagramField, CrimsonReturnField
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill

from test_r231_partial import R231ConfirmedRules


class R231Completion(unittest.TestCase):
    def board_with_allies(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r231", "elite_soldier", "elite_soldier"],
                                   ["elite_soldier", "elite_soldier", "elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r231")
        allies = [unit for unit in battle.player_units(1) if unit is not actor]
        enemies = list(battle.player_units(2))
        actor.position = Position(3, 3)
        allies[0].position, allies[1].position = Position(4, 3), Position(5, 3)
        enemies[0].position, enemies[1].position, enemies[2].position = (
            Position(6, 4), Position(8, 6), Position(9, 7))
        battle.configure_turn_order([actor.unit_id] + [unit.unit_id for unit in enemies + allies])
        battle.start_current_turn()
        return battle, actor, allies, enemies

    def test_exact_skill_and_trait_fragments_are_present(self):
        actor = create_hero("excel_r231", 1)
        self.assertEqual(len(actor.skills), 8)
        self.assertIn("crimson_hexagram", actor.skill_map())
        self.assertIn("crimson_assistant_wind", actor.skill_map())
        self.assertTrue(any(trait.name == "真红复归" for trait in actor.traits))

    def test_hexagram_is_visible_dynamic_and_unchainable(self):
        battle, actor, allies, enemies = self.board_with_allies()
        skill = actor.get_skill("crimson_hexagram")
        cells = [Position(x, y).to_dict() for y in range(3, 6) for x in range(4, 7)]
        self.assertEqual(3, skill.chain_speed)
        self.assertEqual("pattern_cells", skill.preview(battle, actor)["selection"]["mode"])
        ally_base, enemy_base = allies[0].stat("attack"), enemies[0].stat("defense")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "cells": cells})
        self.assertIsNone(battle.pending_chain)
        field = next(effect for effect in battle.field_effects if isinstance(effect, CrimsonHexagramField))
        self.assertEqual(9, len(field.affected_cells(battle)))
        self.assertEqual(ally_base + 1, allies[0].stat("attack"))
        self.assertEqual(enemy_base - 1, enemies[0].stat("defense"))
        allies[0].position = Position(2, 3)
        self.assertEqual(ally_base, allies[0].stat("attack"))
        allies[0].position = Position(4, 3)
        self.assertEqual(ally_base + 1, allies[0].stat("attack"))
        battle.round_number = field.cast_round + 1
        field.on_turn_start(battle, actor)
        self.assertNotIn(field, battle.field_effects)
        self.assertEqual(ally_base, allies[0].stat("attack"))

    def test_assistant_wind_heals_each_ally_and_owner_once(self):
        battle, actor, allies, _ = self.board_with_allies()
        skill = actor.get_skill("crimson_assistant_wind")
        self.assertFalse(skill.can_use(battle, actor, {"cells": [{"x": 0, "y": 0}]})[0])
        for unit in [actor, *allies]:
            unit.current_hp = unit.max_health / 2
            unit.current_mana = 0
        before = {unit.unit_id: (unit.current_hp, unit.current_mana) for unit in [actor, *allies]}
        cells = next(cells for cells in skill.patterns(battle, actor)
                     if all(any(cell in battle.unit_cells(ally) for cell in cells) for ally in allies))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code,
                               "cells": [cell.to_dict() for cell in cells]})
        R231ConfirmedRules.settle(battle)
        for unit in [actor, *allies]:
            old_hp, old_mana = before[unit.unit_id]
            self.assertEqual(min(unit.max_health, old_hp + unit.max_health / 4), unit.current_hp)
            self.assertEqual(old_mana + 1, unit.current_mana)

    def test_destroyed_original_returns_at_enemy_turn_end_with_zero_mana(self):
        battle, actor, allies, enemies = self.board_with_allies()
        trait = next(trait for trait in actor.traits if trait.name == "真红复归")
        field = trait.field
        self.assertIsInstance(field, CrimsonReturnField)
        actor.current_hp = 0
        actor.alive = False
        battle.cleanup_dead_units()
        body, cells = field.return_options(battle)
        self.assertIs(body, actor)
        self.assertTrue(cells)
        used_before = actor.get_skill("crimson_dragon_fire").uses_this_battle
        actor.get_skill("crimson_dragon_fire").uses_this_battle += 1
        first = cells[0]
        with mock.patch.object(battle, "optional_position_choice", return_value=f"{first.x},{first.y}"):
            battle.turn_slot_index = 1
            battle.active_turn_unit_id = enemies[0].unit_id
            battle.active_player = 2
            battle.resolve_turn_end()
        self.assertTrue(actor.alive)
        self.assertEqual(first, actor.position)
        self.assertEqual(0, actor.current_mana)
        self.assertEqual(used_before + 1, actor.get_skill("crimson_dragon_fire").uses_this_battle)
        self.assertNotIn(actor, battle.destroyed_units)

    def test_three_ai_routes_offer_legal_new_skill_payloads(self):
        for code in ("crimson_hexagram", "crimson_assistant_wind"):
            for route in ("standard", "simple", "tendency"):
                with self.subTest(code=code, route=route):
                    battle, actor, allies, enemies = self.board_with_allies()
                    for unit in [actor, *allies]:
                        unit.current_hp = unit.max_health / 2
                        unit.current_mana = 0 if unit is not actor else actor.max_mana()
                    skill = actor.get_skill(code)
                    action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                                  if item.get("code") == code)
                    if route == "standard":
                        options = build_skill_candidates(battle, actor, action,
                                                         difficulty_profile("standard"), instant_only=False)
                        self.assertTrue(options)
                        payload = max(options, key=lambda option: option.score).payload
                    elif route == "simple":
                        payload = simple_skill(battle, actor, action)
                    else:
                        payload = tendency_skill(battle, actor, action)
                    self.assertIsNotNone(payload)
                    self.assertTrue(skill.can_use(battle, actor, payload)[0])
                    battle.perform_action(payload)
                    R231ConfirmedRules.settle(battle)
                    if code == "crimson_hexagram":
                        self.assertTrue(any(isinstance(effect, CrimsonHexagramField)
                                            for effect in battle.field_effects))
                    else:
                        self.assertGreater(actor.current_hp, actor.max_health / 2)


if __name__ == "__main__":
    unittest.main()
