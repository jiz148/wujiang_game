"""R146 Miracle Mage: stat exchange, trait rewriting, flight and focus resistance."""

from __future__ import annotations

from itertools import combinations
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, Skill, StatusEffect,
    TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.ai_candidate_plan import RANKED_CANDIDATES
from wujiang.tactical.heroes.common import (
    FlyingTrait, match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient
from wujiang.tactical.skill_damage_catalog import DAMAGE_SEGMENTS, skill_declares_damage


STAT_LABELS = {"attack": "攻", "defense": "守", "speed": "速", "attack_range": "范"}
STAT_WEIGHTS = {"attack": 24.0, "defense": 20.0, "speed": 18.0, "attack_range": 15.0}
STAT_PAIRS = tuple(combinations(STAT_LABELS, 2))
REPEAT_BLOCK_KEY = "miracle_mage_repeat_blocked_targets"


def _present(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


class MiracleTargetSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def directly_damages_on_use(self) -> bool:
        return False

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if unit is not actor and _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def selected_target(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        unit_id = str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or "")
        target = battle.units.get(unit_id)
        if target not in self.targets(battle, actor):
            raise ActionError(f"{self.name}需要选择当前范内的其他单位。")
        return target

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "当前范内没有可选单位。"
        if payload and payload.get("target_unit_id"):
            try:
                self.selected_target(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.selected_target(battle, actor, payload)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class WavelengthExchangeStatus(StatusEffect):
    """A lasting offset preserves the old temporary modifiers' own expiry clocks."""

    def __init__(self, changes: dict[str, float]) -> None:
        super().__init__("波长转化", "两项能力值已按命中时当前数值互换。")
        self.changes = changes

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + self.changes.get(stat_name, 0.0)


class WavelengthConversionSkill(MiracleTargetSkill):
    public_option_text = "{choice}。破魔，交换命中时目标的这两项有效数值，不造成伤害。"
    def __init__(self) -> None:
        super().__init__("wavelength_conversion", "波长转化",
                         "每本人轮一次；没有伤害；破魔；选择命中单位攻、守、速、范中两项，交换命中时的当前有效数值。",
                         max_uses_per_turn=1, target_mode="unit")

    @staticmethod
    def pair(payload: dict[str, Any]) -> tuple[str, str]:
        pair = tuple(str(payload.get("option_code") or "").split(":"))
        if pair not in STAT_PAIRS:
            raise ActionError("波长转化须选择两个不同的非魔能力。")
        return pair  # type: ignore[return-value]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and (payload.get("option_code") or payload.get("target_unit_id")):
            try:
                self.pair(payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["selection"] = {"mode": "option", "requires_unit": True,
                               "prompt": "先选要互换的两项能力，再点范围内单位。",
                               "options": [{"code": f"{a}:{b}", "label": f"{STAT_LABELS[a]}↔{STAT_LABELS[b]}"}
                                           for a, b in STAT_PAIRS]}
        return result

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {**super().queued_payload_metadata(battle, actor, payload), "ignore_shield": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "option_code": f"{a}:{b}",
                 "x": target.position.x, "y": target.position.y}
                for target in self.targets(battle, actor) for a, b in STAT_PAIRS]

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target = battle.effect_recipient(self.selected_target(battle, actor, payload))
            a, b = self.pair(payload)
        except ActionError:
            return -1000.0
        if (target.skill_non_damage_effects_blocked()
                or (target.player_id != actor.player_id and target.magic_immunity)):
            return -1000.0
        av, bv = target.stat(a), target.stat(b)
        gain = (bv - av) * (STAT_WEIGHTS[a] - STAT_WEIGHTS[b])
        if target.player_id != actor.player_id:
            gain = -gain
        return gain - 8.0 if gain > 8.0 else -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target = self.selected_target(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{self.name}的目标已离开有效范围。", source=actor)
            return
        a, b = self.pair(payload)
        recipient = piercing_nondamage_recipient(
            battle, actor, target, action_name=self.name, code=self.code)
        if recipient is None:
            return
        av, bv = recipient.stat(a), recipient.stat(b)
        exchange = WavelengthExchangeStatus({a: bv - av, b: av - bv})
        recipient.add_status(exchange, source=actor)
        if exchange not in recipient.statuses:
            return
        battle.log_public_event(
            f"{actor.name} 将 {recipient.name} 的{STAT_LABELS[a]}{av:g}与{STAT_LABELS[b]}{bv:g}互换。",
            source=actor, target=recipient)


class PurificationSkill(MiracleTargetSkill):
    # The first cast can consume a shield without changing any traits.
    ai_nonhostile_throttle_exempt = True

    def __init__(self) -> None:
        super().__init__("miracle_purification", "净化",
                         "费1魔；无视魔免；没有伤害；命中单位的现有特性变为仅有飞行。",
                         mana_cost=1, target_mode="unit")

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                            payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id,
                 "x": target.position.x, "y": target.position.y}
                for target in self.targets(battle, actor)]

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target = battle.effect_recipient(self.selected_target(battle, actor, payload))
        except ActionError:
            return -1000.0
        if (target.player_id == actor.player_id or target.total_shields() > 0
                or target.skill_non_damage_effects_blocked()):
            return -1000.0
        removable = [trait for trait in target.traits if not isinstance(trait, FlyingTrait)]
        return 65.0 + len(removable) * 18.0 if removable else -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target = self.selected_target(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{self.name}的目标已离开有效范围。", source=actor)
            return
        recipient = battle.effect_recipient(target)
        ctx = battle.validate_target(actor, recipient, action_name=self.name, is_skill=True,
                                     is_hostile=recipient.player_id != actor.player_id,
                                     ignore_magic_immunity=True, tags={"skill", self.code})
        if ctx.cancelled:
            battle.log_public_event(ctx.reason, source=actor, target=recipient)
            return
        recipient = ctx.target
        old = list(recipient.traits)
        for trait in old:
            trait.on_owner_removed(battle)
        recipient.traits.clear()
        recipient.traits.append(FlyingTrait().bind(recipient))
        battle.log_public_event(
            f"{actor.name} 净化 {recipient.name}，其特性只保留飞行。",
            source=actor, target=recipient)


class FlyingKingMagicSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    ai_candidate_plan = RANKED_CANDIDATES
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("flying_king_magic", "飞符。飞王魔术",
                         "本场一次；范内选6×6区域；没有伤害；区域内双方单位在本场战斗额外得到飞行。",
                         max_uses_per_battle=1, target_mode="cell")

    def directly_damages_on_use(self) -> bool:
        return False

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 6, 6)

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_flying_king_cells")
        return declared or match_payload_pattern(payload, self.patterns(battle, actor))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        targets = battle.effect_units_at_cells(self.chosen(battle, actor, payload))
        if "declared_flying_king_targets" not in payload:
            return targets
        declared = set(payload["declared_flying_king_targets"])
        return [target for target in targets if target.unit_id in declared]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.chosen(battle, actor, payload)
        return {"declared_flying_king_cells": positions_to_dict(cells),
                "declared_flying_king_targets": [unit.unit_id for unit in battle.effect_units_at_cells(cells)]}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen(battle, actor, payload)
        except ActionError:
            return -1000.0
        value = -15.0
        for unit in battle.effect_units_at_cells(cells):
            if (any(isinstance(trait, FlyingTrait) for trait in unit.traits)
                    or unit.skill_non_damage_effects_blocked()):
                continue
            if unit.player_id != actor.player_id and (unit.magic_immunity or unit.total_shields() > 0):
                continue
            value += 42.0 if unit.player_id == actor.player_id else -42.0
        return value if value > 0 else -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if any(isinstance(trait, FlyingTrait) for trait in target.traits):
                continue
            ctx = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                         is_hostile=target.player_id != actor.player_id,
                                         tags={"skill", self.code})
            if ctx.cancelled:
                battle.log_public_event(ctx.reason, source=actor, target=target)
                continue
            ctx.target.traits.append(FlyingTrait().bind(ctx.target))
            battle.log_public_event(f"{ctx.target.name} 被飞王魔术赋予飞行。", source=actor, target=ctx.target)


class MiracleFocusTrait(Trait):
    """One formal damaging declaration per source and global turn may affect this unit."""

    def __init__(self) -> None:
        super().__init__("奇迹防线", "同一单位当回合只能对本将宣言一次普攻或伤害技能。即使被连锁挡住或未命中也算。")
        self._first_declaration: dict[str, str] = {}

    def reset_use_state_for_copy(self) -> None:
        self._first_declaration = {}

    def _seen(self, battle: Battle, actor: Unit) -> bool:
        return self in battle.turn_target_rules(actor)

    @staticmethod
    def _damaging_skill(battle: Battle, actor: Unit, skill: Skill, payload: dict[str, Any]) -> bool:
        try:
            effective = skill.effective_skill_for_payload(battle, actor, payload)
        except (ActionError, KeyError, ValueError, TypeError):
            # A copied skill can still be awaiting the player's choice in the preview.
            return False
        return skill_declares_damage(effective)

    def skill_target_exclusion(self, battle: Battle, actor: Unit, skill: Skill, payload: dict[str, Any]) -> str:
        if self._damaging_skill(battle, actor, skill, payload):
            return f"受目标{self.display_label()}限制，本回合已经对该单位宣言过普攻或伤害技能。"
        return ""

    def _damaging(self, battle: Battle, actor: Unit, action_type: str, payload: dict[str, Any]) -> bool:
        if action_type == "attack":
            return True
        if action_type not in {"skill", "reaction_skill"}:
            return False
        skill = actor.skill_map().get(str(payload.get("skill_code") or payload.get("action_code") or ""))
        return skill is not None and self._damaging_skill(battle, actor, skill, payload)

    def on_target_action_declared(self, battle: Battle, actor: Unit,
                                  action_type: str, payload: dict[str, Any]) -> None:
        if self.owner is None or not self._damaging(battle, actor, action_type, payload):
            return
        self._record(battle, actor, payload)

    def on_target_reaction_declared(self, battle: Battle, actor: Unit, skill: Skill,
                                    payload: dict[str, Any]) -> None:
        if self._damaging_skill(battle, actor, skill, payload):
            self._record(battle, actor, payload)

    def on_target_skill_segment_declared(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if payload.get("effect_code") in DAMAGE_SEGMENTS:
            self._record(battle, actor, payload)

    def _record(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if self._seen(battle, actor):
            if payload.get("declaration_id") and payload["declaration_id"] == self._first_declaration.get(actor.unit_id):
                return
            blocked = payload.setdefault(REPEAT_BLOCK_KEY, [])
            if self.owner.unit_id not in blocked:
                blocked.append(self.owner.unit_id)
            return
        battle.register_turn_target_rule(actor, self)
        self._first_declaration[actor.unit_id] = str(payload.get("declaration_id") or "")

    def can_be_attack_target(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        if self._seen(battle, actor):
            return False, "本回合该施术者已普攻或以伤害技能点名奇迹法师。"
        return True, ""

    def _blocked_resolution(self, battle: Battle, actor: Unit, target: Unit,
                            *, damage_probe: bool = False) -> bool:
        queued = battle.resolving_action
        if queued is None:
            return bool(damage_probe and getattr(battle, "_ai_probe_active", False)
                        and self.owner is target and self._seen(battle, actor))
        if self.owner is not target or queued.actor_id != actor.unit_id:
            return False
        if target.unit_id in queued.payload.get(REPEAT_BLOCK_KEY, ()):
            return True
        # A child effect keeps its parent's declaration ID. All segments of
        # the first skill remain valid, including those after a response.
        if (queued.action_type == "skill_effect" and self._seen(battle, actor)
                and queued.payload.get("declaration_id")
                and queued.payload["declaration_id"] != self._first_declaration.get(actor.unit_id)):
            code = queued.payload.get("origin_skill_code")
            return self._damaging(battle, actor, "skill", {"skill_code": code})
        return False

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self._blocked_resolution(battle, ctx.actor, ctx.target,
                                    damage_probe=not ctx.is_skill or ctx.damage_target):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 本回合已被 {ctx.actor.name} 的攻或伤技点名。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is not None and self._blocked_resolution(
                battle, ctx.source, ctx.target, damage_probe=True):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 本回合已被 {ctx.source.name} 的攻或伤技点名。"
