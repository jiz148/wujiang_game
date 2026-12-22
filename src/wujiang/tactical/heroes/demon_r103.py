"""R103 魔人：掷骰连击、魔力转化与法师骑乘来源。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, BattleComponent, DamageContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, positions_to_dict
from wujiang.tactical.heroes.mechanics.directional_attack_area import (
    ordinary_attack_areas, queue_repeated_basic_attacks,
)
from wujiang.tactical.prediction import direct_scoring


class DemonMountEligibilityTrait(Trait):
    """One-cell allied mages may mount by ordinary overlap movement."""

    def __init__(self) -> None:
        super().__init__("魔人骑乘", "己方一格法师可通过重合移动乘骑魔人。")

    def can_be_mounted_by(self, battle: Battle, mount: Unit, rider: Unit) -> bool:
        return (mount is self.owner and rider.player_id == mount.player_id
                and rider.role == "法师" and len(rider.footprint_offsets) == 1)

    def can_source_mounted_skill(self, battle: Battle, mount: Unit,
                                 rider: Unit, skill: Skill) -> bool:
        return (mount is self.owner and rider.mounted_on_unit_id == mount.unit_id
                and rider.player_id == mount.player_id and rider.role == "法师"
                and len(rider.footprint_offsets) == 1)


class DemonDamageLearningTrait(Trait):
    """Keep an independent battle-local copy of each skill that hurts the demon."""

    def __init__(self) -> None:
        super().__init__("魔人习得受伤技能", "本场战斗中受到技能实际伤害后，获得并可使用该技能。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.target is not owner or not ctx.is_skill
                or ctx.actual_damage <= 0 or direct_scoring()
                or getattr(battle, "_ai_probe_active", False)):
            return
        action = battle.resolving_action
        if action is not None:
            source = battle.units.get(action.actor_id)
            code = str(action.payload.get("origin_skill_code")
                       or action.payload.get("skill_code")
                       or action.payload.get("action_code") or "")
        else:
            source = ctx.source
            code = ""
        if source is None:
            return
        definition = source.skill_map().get(code) if code else None
        if definition is None:
            definition = next((skill for skill in source.skills
                               if skill.name == ctx.action_name), None)
        if definition is None or definition.code in owner.skill_map():
            return
        memo = {id(battle): battle}
        memo.update({id(unit): unit for unit in battle.all_units()})
        learned = deepcopy(definition, memo)
        BattleComponent.__init__(learned, definition.name, definition.description)
        learned.uses_this_turn = 0
        learned.uses_this_battle = 0
        learned.cooldown_remaining = 0
        learned._uses_turn_number = None
        owner.skills.append(learned.bind(owner))
        battle.log_public_event(f"{owner.name} 受到技能伤害，习得【{learned.name}】。",
                                source=owner, target=owner)


class FrenzyComboSkill(Skill):
    """Repeat one selected ordinary attack area, rather than sweeping a ray."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("frenzy_combo", "狂暴连击",
                         "本场一次；选择原有普攻的一处攻击面积，公开掷六面骰，向同一面积逐次普攻。",
                         max_uses_per_battle=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return ordinary_attack_areas(battle, actor)

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_frenzy_cells")
        return declared or match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有可攻击的方向。"
        if payload and (payload.get("cells") or payload.get("declared_frenzy_cells")):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                       "dice": "1d6"})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_frenzy_cells": positions_to_dict(self.chosen_cells(battle, actor, payload))}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        rolled = (3 if direct_scoring() or getattr(battle, "_ai_probe_active", False)
                  else battle.roll_die(6, action_name="狂暴连击六面骰",
                                       beneficiary_player_id=actor.player_id))
        battle.log_public_event(f"{actor.name} 的狂暴连击掷出 {rolled} 点。", source=actor)
        queue_repeated_basic_attacks(battle, actor, cells=cells, count=rolled,
                                     name=self.name, code=self.code)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = -24.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.physical_immunity:
                continue
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
            landed = min(target.current_hp, damage * max(0.0, 3.5 - target.total_shields()))
            impact = landed * 120.0 + min(3.5, target.total_shields()) * 12.0
            value += impact if target.player_id != actor.player_id else -1.5 * impact
        return value if value > 0 else -1000.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class CrudeManaConversionSkill(Skill):
    """选择实际消耗的魔，按每魔1/8回复生命。"""
    public_option_text = "{choice}，每消耗 1 魔回复 1/8 自身生命。"

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("crude_mana_conversion", "拙劣魔力转化",
                         "每本人轮一次；选择并消耗魔，按消耗魔量×1/8回复自身生命。",
                         max_uses_per_turn=1, target_mode="self")

    @staticmethod
    def amounts(actor: Unit) -> list[float]:
        available = max(0.0, float(actor.current_mana))
        amounts = [step / 2.0 for step in range(1, int(available * 2 + 1e-9) + 1)]
        if available > 0 and not any(abs(value - available) < 1e-9 for value in amounts):
            amounts.append(available)
        return amounts

    @staticmethod
    def chosen_amount(payload: dict[str, Any]) -> float:
        try:
            amount = float(payload.get("option_code") or payload.get("mana_amount") or 0.0)
        except (ValueError, TypeError) as exc:
            raise ActionError("请选择合法的魔力转化消耗量。") from exc
        if amount <= 0 or not (amount < float("inf")):
            raise ActionError("魔力转化必须消耗正数魔力。")
        return amount

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        return self.chosen_amount(payload) if payload and (
            payload.get("option_code") or payload.get("mana_amount")) else 0.5

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        if actor.current_mana < 0.5:
            return False, "至少需要0.5魔。"
        if payload and (payload.get("option_code") or payload.get("mana_amount")):
            try:
                amount = self.chosen_amount(payload)
            except ActionError as exc:
                return False, str(exc)
            if amount > actor.current_mana + 1e-9:
                return False, "选择的魔量超过当前魔。"
        return super().can_use(battle, actor, payload)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        options = [{"code": f"{amount:g}", "label": f"消耗 {amount:g} 魔 · 回血 {amount / 8:g}"}
                   for amount in self.amounts(actor)]
        return {"cells": [], "target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": False,
                              "prompt": "选择要转化为生命的魔力数量。", "options": options}}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        amount = self.chosen_amount(payload)
        before = actor.current_hp
        actor.heal_fraction(amount / 8.0)
        battle.log_public_event(
            f"{actor.name} 消耗 {amount:g} 魔施展拙劣魔力转化，生命恢复 {actor.current_hp - before:g}。",
            source=actor, target=actor,
        )

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "option_code": f"{amount:g}"} for amount in self.amounts(actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            amount = self.chosen_amount(payload)
        except ActionError:
            return -1000.0
        if amount > actor.current_mana + 1e-9:
            return -1000.0
        missing_hp = max(0.0, actor.max_health - actor.current_hp)
        healed = min(missing_hp, amount / 8.0)
        return healed * 100.0 - amount * 7.0 - 6.0 if healed > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

