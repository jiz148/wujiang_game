"""R184 Purple Flame Ashigaru: six decoys, clan assembly, cheer, and sacrifice."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, Skill, StatusEffect, Unit,
)
from wujiang.tactical.heroes.blue_bird import BirdSixClonesSkill
from wujiang.tactical.heroes.mechanics.clan_guard import (
    ClanGuardTraitBase, ClanLethalGuardField, present,
)


def named_clan(unit: Unit) -> bool:
    return "六武冢" in unit.name or "紫炎" in unit.name


class AshigaruSixClonesSkill(BirdSixClonesSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "ashigaru_six_clones"
        self.description = "花1.5魔，每本人轮一次；逐格制造六具普通分身，按既有规则随机真假换位。"


class AshigaruGatherSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    requires_direct_unit_target_line = False
    recipient_description = "合名单位"

    def __init__(self) -> None:
        super().__init__("ashigaru_gather", "六武冢的集结",
                         "3轮一次；从场上选择任意数量的六武冢/紫炎单位，逐名移到本体周围合法空格。",
                         cooldown_turns=3, target_mode="cell")

    def accepts_recipient(self, actor: Unit, unit: Unit, *, resolving: bool = False) -> bool:
        # Clan names constrain the declared target, not a mount or other redirected recipient.
        return resolving or (unit is not actor and named_clan(unit))

    def candidates(self, battle: Battle, actor: Unit) -> list[tuple[Unit, list[Position]]]:
        if not present(actor):
            return []
        surrounding = {cell for body in battle.unit_cells(actor) for cell in battle.neighbors(body)}
        result = []
        for unit in battle.all_units():
            if not self.accepts_recipient(actor, unit) or not battle.unit_can_be_selected(unit, actor=actor)[0]:
                continue
            cells = sorted((cell for cell in surrounding
                            if cell != unit.position and battle.can_place_unit(unit, cell, mover=unit)),
                           key=lambda cell: (cell.y, cell.x))
            if cells:
                result.append((unit, cells))
        return result

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        candidates = self.candidates(battle, actor)
        return {"cells": [cell.to_dict() for _, cells in candidates for cell in cells],
                "target_unit_ids": [unit.unit_id for unit, _ in candidates],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_cells", "min_targets": 1,
                              "max_targets": min(8, len(candidates)),
                              "candidates": [{"id": unit.unit_id,
                                              "cells": [cell.to_dict() for cell in cells]}
                                             for unit, cells in candidates]}}

    def placements(self, battle: Battle, actor: Unit,
                   payload: dict[str, Any]) -> list[tuple[Unit, Position]]:
        raw = payload.get("placements")
        if not isinstance(raw, list) or not 1 <= len(raw) <= 8:
            raise ActionError("集结需选择至少一名单位和其合法落格。")
        candidates = {unit.unit_id: set(cells) for unit, cells in self.candidates(battle, actor)}
        result: list[tuple[Unit, Position]] = []
        selected_ids: set[str] = set()
        occupied: set[Position] = set()
        for item in raw:
            if not isinstance(item, dict) or item.get("x") is None or item.get("y") is None:
                raise ActionError("集结的单位与落格格式无效。")
            unit_id = str(item.get("id") or "")
            cell = Position(int(item["x"]), int(item["y"]))
            if unit_id in selected_ids or cell not in candidates.get(unit_id, set()):
                raise ActionError(f"集结只能选择不同的{self.recipient_description}与合法落格。")
            unit = battle.get_unit(unit_id)
            footprint = set(battle.unit_cells_at(unit, cell))
            if footprint & occupied:
                raise ActionError("集结后的单位不能相互重叠。")
            occupied.update(footprint)
            selected_ids.add(unit_id)
            result.append((unit, cell))
        return result

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.candidates(battle, actor):
            return False, f"当前没有可集结的{self.recipient_description}及合法落格。"
        if payload and "placements" in payload:
            try:
                self.placements(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit, _ in self.placements(battle, actor, payload)]

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for _, cell in self.placements(battle, actor, payload)]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_gather_placements": [
            {"id": unit.unit_id, "x": cell.x, "y": cell.y,
             "source_cells": [source.to_dict() for source in battle.unit_cells(unit)]}
            for unit, cell in self.placements(battle, actor, payload)]}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        declared = payload.get("declared_gather_placements") or payload.get("placements") or []
        for item in declared:
            target = battle.units.get(str(item.get("id") or ""))
            if (target is None or not self.accepts_recipient(actor, target, resolving=True)
                    or not battle.unit_can_be_selected(target, actor=actor)[0]):
                continue
            sources = battle.payload_positions(item, "source_cells")
            if sources and set(sources).isdisjoint(battle.unit_cells(target)):
                continue
            cell = Position(int(item["x"]), int(item["y"]))
            if not battle.can_place_unit(target, cell, mover=target):
                continue
            checked = battle.validate_target(actor, target, action_name=self.name,
                                             is_skill=True, is_hostile=target.player_id != actor.player_id,
                                             damage_target=False, tags={"skill", self.code, "movement"})
            if checked.cancelled or not present(checked.target) or checked.target.skill_non_damage_effects_blocked():
                continue
            if checked.target is not target and not self.accepts_recipient(actor, checked.target, resolving=True):
                continue
            try:
                battle.move_unit(checked.target, cell, via_skill=True, forced=True,
                                 allow_anywhere=True, tags={self.code, "movement"})
            except ActionError:
                battle.log_public_event(f"{checked.target.name} 的集结落格已失效。",
                                        source=actor, target=checked.target)

    def _value(self, battle: Battle, actor: Unit, unit: Unit, cell: Position) -> float:
        if unit.player_id != actor.player_id:
            return self._enemy_placement_value(battle, actor, unit, cell)
        if unit.is_clone:
            return -15.0
        before = battle.distance_between_units(actor, unit)
        after = min((cell.distance_to(body) for body in battle.unit_cells(actor)), default=before)
        return 10.0 + max(0, before - after) * 8.0 + unit.level * 3.0

    def _enemy_placement_value(self, battle: Battle, actor: Unit, target: Unit, cell: Position) -> float:
        attack = {"attack_variant": "default"}
        if (actor.cannot_attack or target.is_clone or target.magic_immunity or target.physical_immunity
                or target.skill_non_damage_effects_blocked() or target.total_shields() > 0 or target.dodge_charges > 0
                or not battle.basic_attack_resource_allowed(actor, attack)[0]
                or battle.attack_target_allowed(actor, target, payload=attack)[0]):
            return -100.0
        in_range = any(origin.distance_to(landing) <= actor.targeting_range()
                       and battle.cells_are_straight_aligned(origin, landing)
                       for origin in battle.unit_cells(actor) for landing in battle.unit_cells_at(target, cell))
        power = battle.basic_attack_preview_power(actor, attack)
        damage = battle.damage_rule.calculate_damage(power, target.stat("defense"))
        return 64.0 + target.level * 8.0 if in_range and damage >= target.current_hp else -100.0

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        choices = sorted(((self._value(battle, actor, unit, cell), unit, cell)
                          for unit, cells in self.candidates(battle, actor) for cell in cells),
                         key=lambda item: item[0], reverse=True)
        selected: list[dict[str, int | str]] = []
        seen_ids: set[str] = set()
        occupied: set[Position] = set()
        payloads: list[dict[str, Any]] = []
        for value, unit, cell in choices:
            footprint = set(battle.unit_cells_at(unit, cell))
            if value <= 0 or unit.unit_id in seen_ids or footprint & occupied:
                continue
            selected.append({"id": unit.unit_id, "x": cell.x, "y": cell.y})
            seen_ids.add(unit.unit_id)
            occupied.update(footprint)
            payloads.append({"type": "skill", "unit_id": actor.unit_id,
                             "skill_code": self.code, "placements": list(selected)})
            if len(selected) == 8:
                break
        return payloads

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            placements = self.placements(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        return sum(self._value(battle, actor, unit, cell) for unit, cell in placements) - 24.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class AshigaruCheerStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("六武冢的应援", "攻守各+1，持续3个本人进攻轮。",
                         duration=3, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in {"attack", "defense"} else value


class AshigaruCheerSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("ashigaru_cheer", "六武冢的应援",
                         "3轮一次；周围合名单位攻守各+1，持续3个本人进攻轮。",
                         cooldown_turns=3, target_mode="self")

    def recipients(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.effect_units(battle.all_units(), ignore=actor)
                if present(unit) and named_clan(unit)
                and battle.distance_between_units(actor, unit) <= 1]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if self.recipients(battle, actor) else (False, "周围没有可应援的合名单位。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        units = self.recipients(battle, actor)
        return {"cells": [cell.to_dict() for unit in units for cell in battle.unit_cells(unit)],
                "target_unit_ids": [unit.unit_id for unit in units],
                "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.recipients(battle, actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_cheer_ids": [unit.unit_id for unit in self.recipients(battle, actor)]}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        declared = payload.get("declared_cheer_ids") or []
        for unit_id in declared:
            unit = battle.units.get(str(unit_id))
            if unit not in self.recipients(battle, actor):
                continue
            checked = battle.validate_target(actor, unit, action_name=self.name,
                                             is_skill=True, is_hostile=unit.player_id != actor.player_id,
                                             damage_target=False, tags={"skill", self.code})
            if checked.cancelled or checked.target.skill_non_damage_effects_blocked():
                continue
            for old in list(checked.target.statuses):
                if isinstance(old, AshigaruCheerStatus):
                    checked.target.remove_status(old, battle)
            checked.target.add_status(AshigaruCheerStatus(), source=actor)
            battle.record_skill_effect(checked.target)
            battle.log_public_event(f"{checked.target.name} 得到六武冢应援，攻守各+1。",
                                    source=actor, target=checked.target)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = 0.0
        for unit in self.recipients(battle, actor):
            if unit.magic_immunity or unit.skill_non_damage_effects_blocked() or unit.has_status("六武冢的应援"):
                continue
            if unit.is_clone and unit.clone_dissolves_from_skill_effect():
                value -= 35.0 if unit.player_id == actor.player_id else -15.0
                continue
            weight = unit.level * (8.0 if not unit.is_clone else 1.0)
            value += weight if unit.player_id == actor.player_id else -weight
        return value - 18.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class AshigaruGuardField(ClanLethalGuardField):
    def own_clones(self, battle: Battle, owner: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(owner.player_id)
                if present(unit) and unit.is_clone and unit.summoner_id == owner.unit_id]

    def lethal_damage_substitute(self, battle: Battle, ctx: DamageContext,
                                *, clone_destruction: bool = False) -> Unit | None:
        owner = self.eligible_guard_target(battle, ctx)
        if owner is None:
            return None
        clones = [unit for unit in self.own_clones(battle, owner) if unit is not ctx.target]
        options = ["protect", *(unit.unit_id for unit in clones)]
        labels = {"protect": f"由{owner.name}代受全部伤害/破坏"}
        labels.update({unit.unit_id: f"破坏{unit.name}分身，救下{ctx.target.name}" for unit in clones})
        choice = battle.optional_position_choice(
            owner, options, action_name="足轻代受致命伤", kind="optional_unit_selection",
            choice_context={"target_unit_id": ctx.target.unit_id, "source_unit_id": owner.unit_id,
                            "damage": ctx.raw_damage, "clone_destruction": clone_destruction,
                            "option_labels": labels})
        if choice == "protect":
            return owner
        return next((unit for unit in clones if unit.unit_id == choice), None)


class AshigaruGuardTrait(ClanGuardTraitBase):
    def __init__(self) -> None:
        super().__init__("足轻代受", "周围11×11合名单位将被破坏时，可由本体或一具自己的分身代受。")

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = AshigaruGuardField(self.owner.unit_id)
        battle.add_field_effect(self.field, source=self.owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        base = super().ai_optional_choice_score(battle, actor, prompt, choice)
        if base is not None:
            return base
        context = prompt.get("choice_context") or {}
        if (prompt.get("kind") != "optional_unit_selection" or actor is not self.owner
                or context.get("source_unit_id") != actor.unit_id):
            return None
        target = battle.units.get(str(context.get("target_unit_id") or ""))
        clone = battle.units.get(choice)
        if (target is None or target.player_id != actor.player_id or clone is None
                or not clone.is_clone or clone.summoner_id != actor.unit_id or not present(clone)):
            return -100.0
        return 80.0 + target.level * (24.0 if not target.is_clone else 2.0)
