"""R181 Iro: conditional shield pressure, the Purple Flame stance, and Eye bind."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    Battle, MoveContext, Position, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.mechanics.clan_guard import ClanGuardTraitBase, clan_neighbors, present


class IroEyeBindStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("六武冢之眼束缚", "3个本人轮无法移动或使用位移技能。",
                         duration=3, tick_scope="owner_turn_end")

    @property
    def prevents_movement(self) -> bool:
        return True

    def can_use_normal_move(self, battle: Battle, actor: Unit,
                            destination: Position | None = None) -> tuple[bool, str]:
        return (False, "六武冢之眼期间不能移动。") if actor is self.owner else (True, "")

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.is_displacement_skill:
            return True, "六武冢之眼期间不能使用位移技能。"
        return False, ""

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is self.owner:
            ctx.cancelled = True
            ctx.reason = "六武冢之眼期间不能移动。"


class IroEyeSkill(Skill):
    ai_payload_value_owned = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("iro_eye", "六武冢之眼",
                         "3轮一次；范12单体破魔、不可回避；命中后3个本人轮禁止移动及位移技能。",
                         cooldown_turns=3, target_mode="enemy")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 12

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if present(unit) and battle.distance_between_units(actor, unit) <= 12
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "六武冢之眼范内没有合法敌人。"
        if payload and payload.get("target_unit_id") not in (None, ""):
            if str(payload["target_unit_id"]) not in {unit.unit_id for unit in self.targets(battle, actor)}:
                return False, "六武冢之眼目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": [cell.to_dict() for unit in targets for cell in battle.unit_cells(unit)],
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "target_unit_id": unit.unit_id}
                for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if (target not in self.targets(battle, actor) or target.magic_immunity
                or target.skill_non_damage_effects_blocked() or target.has_status("六武冢之眼束缚")):
            return -100.0
        has_move = target.stat("speed") > 0
        has_displacement = any(skill.is_displacement_skill for skill in target.skill_map().values())
        return 36.0 + (28.0 if has_move else 0.0) + (22.0 if has_displacement else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        if target not in self.targets(battle, actor):
            return
        checked = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=True, ignore_shield=True,
                                         cannot_evade=True, damage_target=False,
                                         tags={"skill", self.code})
        if checked.cancelled or not present(checked.target) or checked.target.skill_non_damage_effects_blocked():
            return
        for status in list(checked.target.statuses):
            if isinstance(status, IroEyeBindStatus):
                checked.target.remove_status(status, battle)
        checked.target.add_status(IroEyeBindStatus(), source=actor)
        battle.log_public_event(f"{checked.target.name} 被六武冢之眼束缚3轮，不能移动或使用位移技能。",
                                source=actor, target=checked.target)


class IroFullPierceTrait(Trait):
    def __init__(self) -> None:
        super().__init__("伊郎破盾", "普攻守低于本人攻的单位时破魔。")

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        target = battle.units.get(str((payload or {}).get("target_unit_id") or ""))
        if not present(target):
            return {}
        if target.stat("defense") < actor.stat("attack"):
            return {"ignore_shield": True}
        return {}


class IroHalfPierceTrait(Trait):
    def __init__(self) -> None:
        super().__init__("伊郎半破盾", "普攻攻低于本人攻的单位时半破魔。")

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        target = battle.units.get(str((payload or {}).get("target_unit_id") or ""))
        if not present(target):
            return {}
        if target.stat("attack") < actor.stat("attack"):
            return {"half_ignore_shield": True}
        return {}


class IroPurpleWeatherTrait(Trait):
    def __init__(self) -> None:
        super().__init__("紫炎之眼", "紫炎的霞城中速+2，获得魔免。")

    def _in_weather(self, battle: Battle | None) -> bool:
        return self.owner is not None and battle is not None and battle.unit_in_weather("紫炎的霞城", self.owner)

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = ref() if ref is not None else None
        return value + 2 if stat_name == "speed" and self._in_weather(battle) else value

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner and self._in_weather(battle)


class IroClanGuardTrait(ClanGuardTraitBase):
    def __init__(self) -> None:
        super().__init__("六武冢协同", "11×11内有其他六武冢/紫炎单位时范+1，并可代受其真正致命伤。")

    def modify_targeting_range(self, value: int) -> int:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = ref() if ref is not None else None
        return value + 1 if battle is not None and present(owner) and clan_neighbors(battle, owner) else value
