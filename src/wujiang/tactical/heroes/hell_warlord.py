"""R241 地狱的军神。XILWA: sacrifice and source-sensitive rebirth."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.ai_impact_rule import R18_IMPACT
from wujiang.tactical.heroes.mechanics.hell_core import HellShuffleSkill
from wujiang.tactical.heroes.mechanics.hell_dragon import HellDragonBreathSkill
from wujiang.tactical.heroes.mechanics.hell_rebirth import HellRebirthTrait


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class WarlordOrbSkill(HellDragonBreathSkill):
    """The source says 龙吸, so preserve its near-body 2×2 area."""

    ai_area_bonus_codes = frozenset({"hell_warlord_orb", "hell_warlord_orb_free"})
    ai_damage_probe_ignore_targeting_restrictions = True
    ai_effective_impact_rule = R18_IMPACT
    ai_payload_value_owned = True

    def __init__(self, *, free: bool = False) -> None:
        super().__init__()
        self.free = free
        self.code = "hell_warlord_orb_free" if free else "hell_warlord_orb"
        self.name = "魔动球（0魔免费）" if free else "魔动球"
        self.description = ("当前魔恰为0时，每本人轮额外免费使用一次近身龙吸。" if free
                            else "沿用龙吸：费2魔，每本人轮最多两次，近身2×2按攻造成技能伤。")
        if free:
            self.mana_cost = 0
            self.max_uses_per_turn = 1

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if ok and self.free and actor.current_mana != 0:
            return False, "当前魔必须为0才能免费使用魔动球。"
        return ok, reason

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except ActionError:
            return -1000.0
        value = -8.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            impact = 25.0 if target.total_shields() else damage * 100.0
            value += impact if target.player_id != actor.player_id else -impact * 1.5
        return value


class HellFeastSkill(HellShuffleSkill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "hell_feast"
        self.name = "地狱界的盛会"
        self.description = "本场一次；选择己方显示名含「地狱」的在场单位并将其视作技能破坏。"

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return max(battle.width, battle.height)

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id)
                if _present(unit) and "地狱" in unit.name
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = {unit.unit_id for unit in self.targets(battle, actor)}
        if not targets:
            return False, "场上没有可牺牲的己方地狱单位。"
        if payload and payload.get("target_unit_id") not in (None, *targets):
            return False, "请选择己方显示名含地狱的单位。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target in self.targets(battle, actor) else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        recipient = battle.effect_recipient(target)
        if (recipient.total_shields() > 0 or recipient.dodge_charges > 0
                or recipient.skill_non_damage_effects_blocked()
                or not battle.hell_rebirth_options_for(recipient)):
            return -1000.0
        if target is actor:
            if not any(unit is not actor and _present(unit) and not unit.is_summon
                       for unit in battle.player_units(actor.player_id)):
                return -1000.0
            return 45.0 if actor.current_hp <= 0.25 else -100.0
        rebirth = any(isinstance(component, HellRebirthTrait)
                      for component in target.iter_components())
        if not rebirth:
            return -1000.0
        return 60.0 if target.current_hp <= 0.25 else -75.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

class WarlordRebirthTrait(HellRebirthTrait):
    """The death source changes both return anchors and the followup count."""

    ai_optional_choice_owned = True
    ai_rescue_bonus = True
    respawn_pressure = 18.0

    def __init__(self) -> None:
        super().__init__("excel_r241")
        self.name = "军神再临"
        self.description = "己方技能击毁后任意单位周围回场并位移1人；敌方技能击毁后敌方单位周围回场并位移2人。"
        self.death_side = "ally"

    @property
    def rebirth_enemy_anchors_only(self) -> bool:
        return self.death_side == "enemy"

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.target is not owner or owner.alive or not ctx.is_skill
                or ctx.from_field_effect or ctx.source is None):
            return
        self.death_side = "ally" if ctx.source.player_id == owner.player_id else "enemy"
        super().on_after_damage(battle, ctx)

    def on_hell_forced_skill_death(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        # Ordinary skill damage already recorded the source side before the
        # destruction pipeline invokes this fallback callback.
        if owner.unit_id in battle.hell_rebirth_unit_ids:
            return
        action = battle.resolving_action
        source = battle.units.get(action.actor_id) if action is not None else None
        self.death_side = "ally" if source is None or source.player_id == owner.player_id else "enemy"
        super().on_hell_forced_skill_death(battle)

    def _destinations(self, battle: Battle, target: Unit) -> list[Position]:
        if target.position is None:
            return []
        return battle.reachable_positions(target, max_distance=7, exact_distance=7)

    def _targets(self, battle: Battle, excluded: set[str]) -> list[Unit]:
        owner = self.owner
        if owner is None or owner.position is None:
            return []
        body = battle.unit_cells(owner)
        return [unit for unit in battle.effect_units(battle.all_units())
                if _present(unit) and unit.unit_id not in excluded
                and (self.death_side == "enemy" or not unit.magic_immunity)
                and any(a.distance_to(b) <= 3 for a in body for b in battle.unit_cells(unit))
                and self._destinations(battle, unit)]

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if actor is not self.owner or context.get("hell_warlord") is not True:
            return None
        if context.get("stage") == "target":
            target = battle.units.get(choice)
            if target is None:
                return -1000.0
            return (45.0 if target.player_id != actor.player_id else 8.0) + target.stat("attack") * 3
        if context.get("stage") == "landing":
            target = battle.units.get(str(context.get("target_unit_id") or ""))
            if target is None:
                return -1000.0
            try:
                x, y = (int(part) for part in choice.split(",", 1))
            except ValueError:
                return -1000.0
            cell = Position(x, y)
            distance = min((cell.distance_to(enemy.position) for enemy in
                            battle.enemy_units(target.player_id) if enemy.position), default=7)
            return float(distance * 8 if target.player_id != actor.player_id else -distance * 8)
        return None

    def on_hell_rebirth(self, battle: Battle) -> None:
        super().on_hell_rebirth(battle)
        owner = self.owner
        if owner is None:
            return
        chosen: set[str] = set()
        for index in range(2 if self.death_side == "enemy" else 1):
            candidates = self._targets(battle, chosen)
            if not candidates:
                break
            ids = [unit.unit_id for unit in candidates]
            selected = battle.optional_position_choice(
                owner, ids, action_name=f"军神再临第{index + 1}名位移受体",
                kind="required_unit_selection",
                choice_context={"hell_warlord": True, "stage": "target", "index": index})
            if selected not in ids:
                return
            target = battle.units.get(selected)
            if target is None:
                return
            chosen.add(target.unit_id)
            options = [f"{cell.x},{cell.y}" for cell in self._destinations(battle, target)]
            destination = battle.optional_position_choice(
                owner, options, action_name=f"军神再临第{index + 1}名位移落点",
                kind="required_placement",
                choice_context={"hell_warlord": True, "stage": "landing",
                                "target_unit_id": target.unit_id, "index": index})
            if destination not in options:
                return
            battle.queue_skill_effect_action(
                actor=owner, display_name="军神再临位移",
                effect_code="hell_warlord_displace",
                payload={"target_unit_id": target.unit_id, "destination": destination,
                         "ignore_magic_immunity": self.death_side == "enemy"},
                target_units=[target], target_cells=battle.unit_cells(target),
                include_cell_units=False, hostile=target.player_id != owner.player_id,
                effect_resolver=self._resolve_displacement)

    @staticmethod
    def _resolve_displacement(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
        if not _present(target):
            return
        ignore_magic = bool(queued.payload.get("ignore_magic_immunity"))
        if target.magic_immunity and not ignore_magic:
            return
        result = battle.validate_target(
            actor, target, action_name="军神再临位移", is_skill=True,
            is_hostile=target.player_id != actor.player_id,
            ignore_magic_immunity=ignore_magic, ignore_targeting_restrictions=True)
        if result.cancelled or result.target is not target:
            return
        try:
            x, y = (int(part) for part in str(queued.payload["destination"]).split(",", 1))
            cell = Position(x, y)
            if cell not in battle.reachable_positions(target, max_distance=7, exact_distance=7):
                return
            battle.move_unit(target, cell, via_skill=True, forced=True,
                             max_distance=7, exact_distance=7,
                             tags={"hell_warlord_displace", f"source:{actor.unit_id}"})
        except (ActionError, ValueError):
            return


__all__ = ["WarlordOrbSkill", "HellFeastSkill", "WarlordRebirthTrait"]
