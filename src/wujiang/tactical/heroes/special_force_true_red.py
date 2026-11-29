"""R313 True Red Zero: public die line attack and kill-fueled blade charge."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.common import (
    ShensuSkill, match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.directional_attack_area import (
    ordinary_attack_areas, queue_repeated_basic_attacks,
)
from wujiang.tactical.heroes.hot_blood_trident import FlameChargeSkill
from wujiang.tactical.heroes.special_force_energy import energy_of, spend_energy, add_energy
from wujiang.tactical.prediction import direct_scoring


class SpecialShurikenSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("special_shuriken", "新手里剑",
                         "每本人轮一次，耗2新能源；选当前普攻可选的一处面积，公开掷六面骰并连续普攻该面积相应次数。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return ordinary_attack_areas(battle, actor)

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        if payload.get("shuriken_cells") is not None:
            return [Position(**cell) for cell in payload["shuriken_cells"]]
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if energy_of(actor) < 2:
            return False, "新手里剑需要2个新能源计数点。"
        if not self.patterns(battle, actor):
            return False, "没有合法攻击面积。"
        if payload and payload.get("cells"):
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError):
                return False, "新手里剑攻击面积不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                       "dice": "1d6"})
        return result

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.selected(battle, actor, payload)
        rolled = (3 if getattr(battle, "_ai_probe_active", False) or direct_scoring()
                  else battle.roll_die(6, action_name="新手里剑六面骰",
                                       beneficiary_player_id=actor.player_id))
        if not getattr(battle, "_ai_probe_active", False) and not direct_scoring():
            battle.log_public_event(f"{actor.name} 的新手里剑掷出{rolled}点。", source=actor)
        return {"shuriken_roll": rolled, "shuriken_cells": positions_to_dict(cells)}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.selected(battle, actor, payload), ignore=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if energy_of(actor) < 2:
            return -1000.0
        try:
            cells = self.selected(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = -28.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.physical_immunity:
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            hits = max(0.0, 3.5 - target.total_shields())
            impact = min(target.current_hp, damage * hits) * 120.0 + min(3.5, target.total_shields()) * 12.0
            value += impact if target.player_id != actor.player_id else -1.5 * impact
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def directly_damages_on_use(self) -> bool:
        return True

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not spend_energy(actor, 2):
            raise ActionError("新手里剑没有足够新能源。")
        count = int(payload.get("shuriken_roll") or battle.roll_die(
            6, action_name="新手里剑六面骰", beneficiary_player_id=actor.player_id))
        queue_repeated_basic_attacks(battle, actor, cells=self.selected(battle, actor, payload),
                                     count=count, name=self.name, code=self.code)


class SpecialDrawBladeSkill(FlameChargeSkill):
    attack_length = 4
    landing_distance = 5

    def __init__(self) -> None:
        super().__init__()
        self.code = "special_draw_blade"
        self.name = "拔刀斩"
        self.description = "每本人轮一次，耗1新能源；朝选定方向攻击前4格，随后尝试移动到第5格。"
        self.mana_cost = 0
        self.max_uses_per_turn = 1

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (ok, reason) if not ok or energy_of(actor) else (False, "拔刀斩需要1个新能源计数点。")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not energy_of(actor):
            return -1000.0
        value = super().ai_payload_value(battle, actor, payload)
        if value <= -1000:
            return value
        cells, _ = self.selected(battle, actor, payload)
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if (target.player_id == actor.player_id or target.is_summon or target.is_clone
                    or target.magic_immunity or target.total_shields()):
                continue
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
            if 0 < target.current_hp <= damage:
                value += 145.0
        return value

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not spend_energy(actor, 1):
            raise ActionError("拔刀斩没有新能源计数点。")
        super().execute(battle, actor, payload)


class SpecialDrawBladeReward(Trait):
    def __init__(self) -> None:
        super().__init__("拔刀斩击破奖励", "拔刀斩直接击破对方武将后新能源+2并重置本轮技能使用次数。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.source is not owner or "special_draw_blade" not in ctx.tags
                or ctx.target.player_id == owner.player_id or ctx.target.is_summon or ctx.target.is_clone
                or ctx.target.alive or ctx.actual_damage <= 0):
            return
        added = add_energy(owner, 2)
        for skill in owner.skills:
            skill.uses_this_turn = 0
        battle.log_public_event(f"{owner.name} 用拔刀斩击破 {ctx.target.name}，新能源+{added}，重置本轮技能次数。",
                                source=owner, target=ctx.target)


class ElectricSprintSkill(ShensuSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "special_electric_sprint"
        self.name = "电流冲刺"
        self.description = "每两本人轮一次，0魔；下次普通移动获得神速+3格。"
        self.mana_cost = 0
        self.cooldown_turns = 2

