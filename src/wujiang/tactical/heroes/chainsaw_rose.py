"""R155 弑神者。玫瑰：可移动的电锯风暴与区域内战斗特性。"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, HealContext,
    Position, QueuedAction, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _storm_immune(unit: Unit) -> bool:
    return (not unit.innate_traits_suppressed()
            and any(isinstance(trait, StormSelfImmunityTrait) for trait in unit.traits))


def _storm_for(battle: Battle, actor: Unit) -> ChainsawStormField | None:
    return next((field for field in battle.field_effects
                 if isinstance(field, ChainsawStormField)
                 and field.source_id == actor.unit_id), None)


def _storm_damage(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("storm_target_id") or ""))
    field = _storm_for(battle, actor)
    if not _present(target) or field is None or not field.contains(battle, target):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=5, is_skill=True,
        ignore_magic_immunity=True, from_field_effect=True,
        action_name="电锯风暴", tags={"skill", "chainsaw_storm"},
    ))


class ChainsawStormField(BattleFieldEffect):
    """The same owned cells drive visual coverage, turn effects, and AI previews."""

    def __init__(self, source_id: str, cells: list[Position]) -> None:
        super().__init__("电锯风暴", "可见5×5区域；轮初速−2，受体本人轮末威力5且无视魔免。")
        self.source_id = source_id
        self.cells = frozenset(cells)
        self._slowed_ids: set[str] = set()

    def affected_cells(self, battle: Battle) -> list[Position]:
        return sorted(self.cells, key=lambda cell: (cell.y, cell.x))

    def board_marker(self, battle: Battle) -> str:
        return "锯"

    def contains(self, battle: Battle, unit: Unit) -> bool:
        return _present(unit) and any(cell in self.cells for cell in battle.unit_cells(unit))

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        self._slowed_ids = {
            unit.unit_id for unit in battle.all_units()
            if self.contains(battle, unit) and not _storm_immune(unit)
        }

    def replace_cells(self, battle: Battle, actor: Unit,
                      cells: list[Position]) -> None:
        """Keep this turn's already applied slow when the visible field moves."""
        replacement = ChainsawStormField(self.source_id, cells)
        replacement._slowed_ids = set(self._slowed_ids)
        battle.remove_field_effect(self)
        battle.add_field_effect(replacement, source=actor)

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        if stat_name == "speed" and unit.unit_id in self._slowed_ids:
            return value - 2
        return value

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        source = battle.units.get(self.source_id)
        if source is not None:
            for unit in battle.current_turn_bundle_units():
                if self.contains(battle, unit) and not _storm_immune(unit):
                    battle.queue_skill_effect_action(
                        actor=source, display_name="电锯风暴", effect_code="chainsaw_storm",
                        payload={"storm_target_id": unit.unit_id,
                                 "ignore_magic_immunity": True},
                        target_units=[unit], include_cell_units=False,
                        hostile=unit.player_id != source.player_id,
                        effect_resolver=_storm_damage,
                    )
        self._slowed_ids.clear()


class StormSelfImmunityTrait(Trait):
    def __init__(self) -> None:
        super().__init__("电锯风暴适应", "不受电锯风暴的减速和伤害影响。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is not None and ctx.target is owner and ctx.is_skill
                and "chainsaw_storm" in ctx.tags and not ctx.cancelled):
            ctx.cancelled = True
            ctx.preserve_followup_effects = True
            ctx.reason = f"{owner.name} 不受电锯风暴影响。"


class ChainsawRoseTrait(Trait):
    def __init__(self) -> None:
        super().__init__(
            "电锯风暴内战斗",
            "身在风暴中免技能伤、攻2次，普攻实伤后回最大血量1/2。",
        )

    def _in_storm(self, battle: Battle) -> bool:
        owner = self.owner
        return bool(owner is not None and any(
            isinstance(field, ChainsawStormField) and field.contains(battle, owner)
            for field in battle.field_effects))

    def modify_attack_actions_per_turn(self, value: int) -> int:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = ref() if ref is not None else None
        return max(value, 2) if battle is not None and self._in_storm(battle) else value

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if owner is None or ctx.target is not owner or not ctx.is_skill or ctx.cancelled:
            return
        if not self._in_storm(battle):
            return
        ctx.cancelled = True
        ctx.preserve_followup_effects = True
        ctx.reason = f"{owner.name} 身在电锯风暴中，不受技能伤害。"
        battle.emit_defense_visual_event(
            source=ctx.source, target=owner, action_name=ctx.action_name,
            defense_reason="chainsaw_storm_guard",
        )

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.source is not owner or ctx.is_skill
                or "attack" not in ctx.tags or ctx.cancelled or ctx.actual_damage <= 0
                or not self._in_storm(battle)):
            return
        battle.heal(HealContext(
            source=owner, target=owner, amount=owner.max_health / 2,
            action_name="电锯风暴普攻吸血", effect_source=self,
        ))


class _StormAreaSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def ignores_magic_immunity_for_payload(
        self, battle: Battle, actor: Unit, payload: dict[str, Any],
    ) -> bool:
        return True

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        raise NotImplementedError

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有完整合法的电锯风暴落区。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择完整合法的5×5落区。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update(target_unit_ids=[], secondary_cells=[], requires_target=True)
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.can_use(battle, actor)[0]:
            return []
        ranked = []
        for cells in self.patterns(battle, actor):
            payload = {"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": self.code, "cells": positions_to_dict(cells)}
            value = self.ai_payload_value(battle, actor, payload)
            if value > 0:
                ranked.append((value, payload))
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        return [payload for _, payload in ranked[:24]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_empty_payload_filter_reason(self, context: Any, patterns: list) -> str | None:
        return "no_profitable_storm_area" if not self.ai_candidate_payloads(context) else None

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        score = -15.0
        for unit in battle.effect_units_at_cells(cells):
            if unit is actor:
                score += 18.0
            elif _storm_immune(unit):
                continue
            else:
                value = 36.0 + (20.0 if unit.player_id != actor.player_id else 0.0)
                score += value if unit.player_id != actor.player_id else -value * 1.5
        if isinstance(self, StormShiftSkill):
            current = _storm_for(battle, actor)
            if current is None or frozenset(cells) == current.cells:
                return -1000.0
            old = sum(1 if unit.player_id != actor.player_id else -1
                      for unit in battle.effect_units_at_cells(current.affected_cells(battle))
                      if unit is not actor and not _storm_immune(unit))
            score -= old * 45.0
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class ChainsawStormSkill(_StormAreaSkill):
    def __init__(self) -> None:
        super().__init__(
            "chainsaw_storm", "电锯风暴",
            "本场一次；范3选完整5×5可见区域，轮初减速，受体本人轮末威力5伤且无视魔免。",
            max_uses_per_battle=1, target_mode="cell",
        )

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [cells for cells in remote_rectangle_patterns(
            battle, actor, 5, 5, attack_range=3) if len(cells) == 25]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        existing = _storm_for(battle, actor)
        if existing is not None:
            existing.replace_cells(battle, actor, cells)
        else:
            battle.add_field_effect(ChainsawStormField(actor.unit_id, cells), source=actor)


class StormShiftSkill(_StormAreaSkill):
    def __init__(self) -> None:
        super().__init__(
            "storm_shift", "风暴移动",
            "每本人轮一次；在旧风暴中心5格内选择新中心，完整5×5区域随之移动，单位留在原位。",
            max_uses_per_turn=1, target_mode="cell",
        )

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        current = _storm_for(battle, actor)
        if current is None:
            return []
        left = min(cell.x for cell in current.cells)
        top = min(cell.y for cell in current.cells)
        old_center = Position(left + 2, top + 2)
        patterns = []
        for x in range(0, battle.width - 4):
            for y in range(0, battle.height - 4):
                if Position(x + 2, y + 2).distance_to(old_center) > 5:
                    continue
                cells = [Position(xx, yy) for xx in range(x, x + 5)
                         for yy in range(y, y + 5)]
                if frozenset(cells) != current.cells:
                    patterns.append(cells)
        return patterns

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        current = _storm_for(battle, actor)
        if current is None:
            raise ActionError("场上没有可移动的电锯风暴。")
        current.replace_cells(battle, actor, cells)
