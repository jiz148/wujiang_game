"""Confirmed R292 sanctuary movement rules; healing skills remain unresolved."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, HealContext, HeroUnit, MoveContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, positions_to_dict
from wujiang.tactical.heroes.mechanics.hell_dragon import HellDragonBreathSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


class HystericalDamageCastMixin:
    """Paid and additional free use pools for this angel's damage skills."""

    public_option_effects = {
        "paid": "消耗常规次数，按完整攻值结算，不占用额外次数。",
        "free": "消耗额外次数，本次技能攻值减 1，不占用常规次数。",
    }

    @property
    def public_remaining(self):
        if self.max_uses_per_turn is None:
            return ""
        free = getattr(self, "free_uses_this_turn", 0)
        paid = self.uses_this_turn - free
        return (f"本轮常规剩 {max(0, self.max_uses_per_turn - paid)} 次"
                f" · 额外剩 {max(0, self.max_uses_per_turn - free)} 次")

    ai_candidate_requires_explicit_legality = True

    def reset_turn_uses(self) -> None:
        super().reset_turn_uses()
        self.free_uses_this_turn = 0

    def turn_uses_for_payload(self, battle: Battle, actor: HeroUnit,
                              payload: dict[str, Any] | None) -> int:
        if self._free(payload):
            return getattr(self, "free_uses_this_turn", 0)
        return self.uses_this_turn - getattr(self, "free_uses_this_turn", 0)

    def prepay_resources(self, battle: Battle, actor: HeroUnit,
                         payload: dict[str, Any] | None = None) -> None:
        super().prepay_resources(battle, actor, payload)
        if self._free(payload):
            self.free_uses_this_turn = getattr(self, "free_uses_this_turn", 0) + 1

    @staticmethod
    def _free(payload: dict[str, Any] | None) -> bool:
        return bool(payload and (payload.get("choice_code") == "free"
                                 or payload.get("free_cast") is True))

    def base_mana_cost_for_payload(
        self, battle: Battle, actor: HeroUnit, payload: dict[str, Any] | None = None,
    ) -> float:
        if self._free(payload):
            return 0.0
        return super().base_mana_cost_for_payload(battle, actor, payload)

    def can_use(self, battle: Battle, actor: HeroUnit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        if payload:
            if "free_cast" in payload and type(payload["free_cast"]) is not bool:
                return False, "免费施放必须明确选择。"
            if payload.get("choice_code") not in (None, "paid", "free"):
                return False, "请选择付费或免费施放。"
            if payload.get("choice_code") == "paid" and payload.get("free_cast") is True:
                return False, "付费和免费模式不能同时选择。"
            return super().can_use(battle, actor, payload)
        paid = super().can_use(battle, actor, payload)
        if paid[0]:
            return paid
        free = super().can_use(battle, actor, {"choice_code": "free"})
        return free if free[0] else paid

    def ai_attack_power(self, battle: Battle, actor: HeroUnit,
                        payload: dict[str, Any], target: HeroUnit,
                        cells: list[Position]) -> float:
        return (actor.stat("attack") - int(self._free(payload))
                + max(0, battle.unit_hit_count_for_cells(target, cells) - 1))


class HystericalDragonBreathSkill(HystericalDamageCastMixin, HellDragonBreathSkill):
    """The native Dragon Breath with an explicit no-mana, lower-power option."""

    def __init__(self) -> None:
        super().__init__()
        self.description += " 可以不费魔使用，那次技能攻值-1。"

    def ai_payload_candidates(self, battle: Battle, actor: HeroUnit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = []
        for pattern in self.patterns(battle, actor):
            for choice in ("paid", "free"):
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": self.code, "choice_code": choice,
                           "cells": positions_to_dict(pattern)}
                if self.can_use(battle, actor, payload)[0]:
                    candidates.append(payload)
        return candidates

    def ai_payload_value(self, battle: Battle, actor: HeroUnit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, ValueError, KeyError):
            return -1000.0
        value = 0.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            hostile = target.player_id != actor.player_id
            if target.total_shields() > 0:
                value += 7.0 if hostile else -12.0
                continue
            power = actor.stat("attack") - int(self._free(payload))
            damage = battle.damage_rule.calculate_damage(
                power + max(0, battle.unit_hit_count_for_cells(target, cells) - 1),
                target.stat("defense"),
            )
            impact = max(0.0, float(damage)) * 8.0
            value += (35.0 if hostile else -55.0) * impact * max(
                1, battle.unit_hit_count_for_cells(target, cells))
        return value - self.mana_cost_for_payload(battle, actor, payload) * 7.0

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        cells = (battle.payload_positions(payload, "declared_area_cells")
                 if "declared_area_cells" in payload else self.chosen_cells(battle, actor, payload))
        power = actor.stat("attack") - int(self._free(payload))
        for target in self.declared_area_targets(battle, actor, payload, cells):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=power, is_skill=True,
                action_name=self.name,
                area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        preview = super().preview(battle, actor)
        patterns = preview["selection"]["patterns"]
        paid_cost = self.mana_cost_for_payload(battle, actor, {"choice_code": "paid"})
        free_cost = self.mana_cost_for_payload(battle, actor, {"choice_code": "free"})
        free_label = ("免费：技能攻值-1" if free_cost == 0
                      else f"基础免费，现费{free_cost:g}魔：技能攻值-1")
        preview["selection"] = {
            "mode": "choice_pattern", "ordered": False,
            "choices": [choice for choice in [
                {"code": "paid", "label": f"费{paid_cost:g}魔：完整伤害", "patterns": patterns},
                {"code": "free", "label": free_label, "patterns": patterns},
            ] if self.can_use(battle, actor, {"choice_code": choice["code"]})[0]],
            "choice_prompt": "选择龙吸费用模式。",
            "cell_prompt": "选择2×2结算区域。",
        }
        return preview


class HystericalAreaSkill(HystericalDamageCastMixin, Skill):
    """One declared area, with enemy damage and quarter-health ally healing."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    selection_cells_are_effect_cells = True
    skill_code = ""
    skill_name = ""
    size = 0
    area_label = ""
    skill_range: int | None = None
    damage_tag = ""

    def __init__(self) -> None:
        range_text = f"范{self.skill_range}" if self.skill_range is not None else "当前范内"
        area_label = self.area_label or f"{self.size}×{self.size}"
        super().__init__(self.skill_code, self.skill_name,
                         f"每本人轮一次；费0.5魔，{range_text}选{area_label}区域；"
                         "敌方受技能伤，己方每名命中者免伤并回复1/4血；"
                         "可额外免费施放一次，本次技能攻值-1，不占原付费次数。",
                         mana_cost=0.5, max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: HeroUnit) -> list[list[Position]]:
        return [cells for cells in remote_rectangle_patterns(
            battle, actor, self.size, self.size,
            attack_range=self.skill_range if self.skill_range is not None else actor.targeting_range())
            if len(cells) == self.size * self.size]

    def selected(self, battle: Battle, actor: HeroUnit,
                 payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: HeroUnit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, f"没有合法的{self.area_label or f'{self.size}×{self.size}'}区域。"
        if payload and ("cells" in payload or "pattern" in payload):
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        preview = pattern_selection_preview(patterns)
        paid_cost = self.mana_cost_for_payload(battle, actor, {"choice_code": "paid"})
        free_cost = self.mana_cost_for_payload(battle, actor, {"choice_code": "free"})
        free_label = ("免费：技能攻值-1" if free_cost == 0
                      else f"基础免费，现费{free_cost:g}魔：技能攻值-1")
        preview.update({
            "target_unit_ids": [unit.unit_id for unit in battle.all_units()
                                if unit.alive and unit.position is not None
                                and (unit.player_id == actor.player_id
                                     or battle.unit_can_be_selected(unit, actor=actor)[0])
                                and any(cell in battle.unit_cells(unit)
                                        for cells in patterns for cell in cells)],
            "secondary_cells": [], "requires_target": True,
            "selection": {"mode": "choice_pattern", "ordered": False,
                          "choices": [choice for choice in [
                              {"code": "paid", "label": f"费{paid_cost:g}魔：完整伤害",
                               "patterns": [positions_to_dict(cells) for cells in patterns]},
                              {"code": "free", "label": free_label,
                               "patterns": [positions_to_dict(cells) for cells in patterns]},
                          ] if self.can_use(battle, actor, {"choice_code": choice["code"]})[0]],
                          "choice_prompt": f"选择{self.name}费用模式。",
                          "cell_prompt": f"选择{self.area_label or f'{self.size}×{self.size}'}区域；友军回复，敌方受伤。"},
        })
        return preview

    def queued_payload_metadata(self, battle: Battle, actor: HeroUnit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.selected(battle, actor, payload)
        return {"declared_area_cells": positions_to_dict(cells),
                "hysterical_area_target_ids": [unit.unit_id for unit in
                                               battle.effect_units_at_cells(cells)]}

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: HeroUnit,
                                     payload: dict[str, Any]) -> list[Unit]:
        cells = self.selected(battle, actor, payload)
        return battle.effect_units_at_cells(cells)

    def ai_empty_payload_filter_reason(self, context: Any,
                                       preview_patterns: list[Any]) -> str | None:
        """A legal area with no damaged ally or visible enemy is not useful."""
        del preview_patterns
        return ("no_effective_visible_target_in_area"
                if not self.ai_payload_candidates(context.battle, context.actor, context.action)
                else None)

    def ai_payload_candidates(self, battle: Battle, actor: HeroUnit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = []
        visible = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None
                   and battle.unit_can_be_selected(unit, actor=actor)[0]]
        wounded = [unit for unit in battle.player_units(actor.player_id)
                   if unit.alive and unit.position is not None
                   and unit.current_hp < unit.max_health]
        useful_patterns = [cells for cells in self.patterns(battle, actor)
                           if any(set(cells).intersection(battle.unit_cells(unit))
                                  for unit in [*visible, *wounded])]
        for choice in ("paid", "free"):
            if not self.can_use(battle, actor, {"choice_code": choice})[0]:
                continue
            candidates.extend({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": self.code, "choice_code": choice,
                               "cells": positions_to_dict(cells)}
                              for cells in useful_patterns)
        return candidates

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: HeroUnit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        power = actor.stat("attack") - int(self._free(payload))
        value = 0.0
        for target in battle.effect_units_at_cells(cells):
            if target.player_id == actor.player_id:
                value += min(target.max_health - target.current_hp,
                             target.max_health / 4) * 90.0
                continue
            if target.magic_immunity:
                continue
            if not battle.unit_can_be_selected(target, actor=actor)[0]:
                continue
            if target.total_shields() > 0:
                value += 7.0
                continue
            damage = battle.damage_rule.calculate_damage(
                power + max(0, battle.unit_hit_count_for_cells(target, cells) - 1),
                target.stat("defense"))
            value += min(target.current_hp, max(0.0, damage)) * 115.0
        return (value - self.mana_cost_for_payload(battle, actor, payload) * 12.0
                if value > 0 else -1000.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: HeroUnit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        cells = battle.payload_positions(payload, "declared_area_cells")
        if not cells:
            cells = self.selected(battle, actor, payload)
        declared_ids = payload.get("hysterical_area_target_ids") or []
        power = actor.stat("attack") - int(self._free(payload))
        for target_id in declared_ids:
            target = battle.units.get(str(target_id))
            if (target is None or not target.alive or target.banished
                    or not set(battle.unit_cells(target)).intersection(cells)):
                continue
            if target.player_id == actor.player_id:
                battle.heal(HealContext(source=actor, target=target,
                                        amount=target.max_health / 4,
                                        action_name=self.name))
                continue
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=power,
                area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                is_skill=True, action_name=self.name,
                tags={"skill", self.code, *([self.damage_tag] if self.damage_tag else [])},
            ))


class HystericalHeavenFireSkill(HystericalAreaSkill):
    skill_code = "hysterical_heaven_fire"
    skill_name = "天火"
    size = 2
    skill_range = 5
    damage_tag = "fire"


class HystericalGodWindSkill(HystericalAreaSkill):
    skill_code = "hysterical_god_wind"
    skill_name = "神风"
    size = 3


class HystericalHeavenWrathSkill(HystericalAreaSkill):
    skill_code = "hysterical_heaven_wrath"
    skill_name = "天怒"
    area_label = "直线4格"

    def patterns(self, battle: Battle, actor: HeroUnit) -> list[list[Position]]:
        patterns = [*remote_rectangle_patterns(battle, actor, 4, 1),
                    *remote_rectangle_patterns(battle, actor, 1, 4)]
        return [cells for cells in patterns if len(cells) == 4]


class HystericalSanctuaryTrait(Trait):
    def __init__(self) -> None:
        super().__init__(
            "圣域机动",
            "在天空圣域中普通移动次数+1；每次位移后重置本人技能的本轮使用次数。",
        )

    def _in_sanctuary(self, battle: Battle | None = None) -> bool:
        owner = self.owner
        if owner is None or not owner.alive or owner.position is None:
            return False
        if battle is None:
            reference = getattr(owner, "_battle_ref", None)
            battle = reference() if reference is not None else None
        return battle is not None and battle.unit_in_weather("天空圣域", owner)

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        return value + int(self._in_sanctuary())

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if ctx.cancelled or owner is None or ctx.unit is not owner or ctx.start == ctx.end:
            return
        if not self._in_sanctuary(battle):
            return
        for skill in owner.skills:
            skill.reset_turn_uses()
        battle.log_public_event(
            f"{owner.name} 在天空圣域中位移，重置本人技能本轮使用次数。",
            source=owner,
        )
