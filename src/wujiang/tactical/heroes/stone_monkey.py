"""R067 Stone Monkey's transformation, clones, and weather eligibility."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.clone_split import SplitSkill, StandardCloneSummon, maybe_swap_new_clones
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.prediction import direct_scoring


class StoneMonkeyWeatherTrait(Trait):
    def __init__(self) -> None:
        super().__init__("随天之利", "可应用任何天气对自身有利的效果，并免受天气的不利效果。")

    def accepts_favorable_weather(self, battle: Battle, weather_name: str) -> bool:
        owner = self.owner
        return bool(owner is not None and owner.alive and owner.position is not None
                    and not owner.banished and not owner.innate_traits_suppressed())

    def ignores_adverse_weather(self, battle: Battle, weather_name: str) -> bool:
        return self.accepts_favorable_weather(battle, weather_name)

    def modify_received_stat_change(self, status: Any, stat_name: str,
                                    before: float, after: float) -> float:
        if getattr(status, "weather_name", None) and after < before:
            return before
        return after

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.target is self.owner and ctx.from_field_effect and "weather" in ctx.tags
                and self.ignores_adverse_weather(battle, ctx.action_name)):
            ctx.raw_damage = 0.0
            ctx.modifier_receipts.add("stone_monkey_weather_immunity")


class StoneMonkeyForm(StatusEffect):
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("石化", "攻6守5速2、每本人轮只可普攻一次；本人轮末可解除。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return float({"attack": 6, "defense": 5, "speed": 2}.get(stat_name, value))

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return 1

    def on_before_owner_turn_end(self, battle: Battle) -> bool:
        owner = self.owner
        if owner is None or not owner.alive or owner.banished or owner.position is None:
            return False
        choice = battle.optional_position_choice(
            owner, ["use"], action_name="解除石化", kind="optional_skill_use",
            choice_context={"skill_code": "stone_form_cancel"})
        if choice == "use":
            owner.remove_status(self, battle)
            battle.log_public_event(f"{owner.name} 在本人轮末解除石化。", source=owner)
        return False

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (actor is not self.owner or prompt.get("kind") != "optional_skill_use"
                or (prompt.get("choice_context") or {}).get("skill_code") != "stone_form_cancel"
                or choice != "use"):
            return None
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        close = any(battle.distance_between_units(actor, unit) <= 2 for unit in enemies)
        return -25.0 if close and actor.current_hp <= 0.5 else 20.0


class StoneMonkeyFormSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("stone_form", "石化", "本场一次；攻6守5速2、每本人轮仅普攻一次；本人轮末可解除。",
                         max_uses_per_battle=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (ok, reason) if not ok or not actor.has_status("石化") else (False, "已经石化。")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(StoneMonkeyForm(), source=actor)
        battle.log_public_event(f"{actor.name} 进入石化形态。", source=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        threats = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None
                   and battle.distance_between_units(actor, unit) <= max(2, unit.targeting_range())]
        if not threats:
            return -50.0
        lost_attack = max(0.0, actor.attack_actions_per_turn() - 1) * 35.0
        defense_gain = max(0.0, 5.0 - actor.stat("defense")) * 27.0
        attack_gain = max(0.0, 6.0 - actor.stat("attack")) * 22.0
        risk = 45.0 if actor.current_hp <= 0.5 else 0.0
        return defense_gain + attack_gain + risk - lost_attack - 30.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class StoneMonkeyEightClones(SplitSkill):
    clone_count = 8
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "split_eight"
        self.name = "分身*8"
        self.description = "普通分身规则，费1.5魔、本人轮一次；选8个合法格，使用后本体本轮停止行动。"

    def ai_clone_placement_enemies(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if unit.alive and unit.position is not None]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        cells = self.legal_destinations(battle, actor)
        if len(cells) < self.clone_count:
            return []
        enemies = self.ai_clone_placement_enemies(battle, actor)
        ordered = sorted(cells, key=lambda cell: min(
            (battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=0))
        selected = ordered[:self.clone_count]
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "cells": positions_to_dict(selected)}]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_destinations(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        enemies = self.ai_clone_placement_enemies(battle, actor)
        if not enemies:
            return -100.0
        near = min(battle.unit_distance_to_cell(unit, cell)
                   for unit in enemies for cell in cells)
        remaining = actor.current_mana - self.mana_cost
        return 24.0 + max(0.0, 4.0 - near) * 6.0 - (20.0 if remaining < 1.0 else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class StoneMonkeyAttackClone(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True
    _prompt_name = "石猴普攻后分身：选择9×9落格"

    def __init__(self) -> None:
        super().__init__("击后分身", "本人每次完成普攻后，在周围9×9内选格生成一个普通分身。")

    def legal_destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        probe = StandardCloneSummon(actor.player_id, actor)
        return [cell for cell in square_around_cells(battle, battle.unit_cells(actor), radius=4)
                if battle.can_place_unit(probe, cell)]

    def placement_score(self, battle: Battle, actor: Unit, choice: str) -> float:
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        if cell not in self.legal_destinations(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        near = min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=5)
        return 40.0 - 5.0 * near

    def on_basic_attack_finished(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        owner = self.owner
        if (owner is None or actor is not owner or owner.is_clone or not owner.alive
                or owner.position is None or payload.get("basic_attack_cancelled")):
            return
        cells = self.legal_destinations(battle, owner)
        if not cells:
            return
        choices = [f"{cell.x},{cell.y}" for cell in cells]
        choice = battle.optional_position_choice(
            owner, choices, action_name=self._prompt_name, kind="required_placement",
            choice_context={"placement_cells": positions_to_dict(cells)})
        if choice not in choices:
            if not direct_scoring():
                return
            choice = max(choices, key=lambda option: self.placement_score(battle, owner, option))
        cell = cells[choices.index(choice)]
        clone = StandardCloneSummon(owner.player_id, owner)
        battle.summon_unit(clone, cell, summoner=owner)
        battle.log_public_event(f"{owner.name} 普攻后在 ({cell.x},{cell.y}) 生成分身。",
                                source=owner, target=clone)
        maybe_swap_new_clones(battle, owner, [clone])

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if actor is not self.owner or prompt.get("action_name") != self._prompt_name:
            return None
        return self.placement_score(battle, actor, choice)
