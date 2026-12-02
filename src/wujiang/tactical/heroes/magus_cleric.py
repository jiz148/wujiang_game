"""R054 魔导神官: scheduled ally transfer and battlefield support."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, HealContext, Position, Skill, StatusEffect, Unit
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, payload_position, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.hell_dog_hunter import HellTeleportSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _distance_to_body(battle: Battle, body: Unit, destination: Position, other: Unit) -> float:
    return min(a.distance_to(b) for a in battle.unit_cells_at(body, destination)
               for b in battle.unit_cells(other))


class MagusBlinkSkill(HellTeleportSkill):
    ai_pure_movement = True
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "magus_blink"
        self.name = "瞬移"
        self.description = "每2本人轮一次，瞬移到全场任意完整合法落格。"
        self.max_uses_per_battle = None
        self.cooldown_turns = 2

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.available_cells(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def landing_is_available(self, battle: Battle, actor: Unit, destination: Position) -> bool:
        return destination in self.available_cells(battle, actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.position is None:
            return -1000.0
        try:
            destination = payload_position(payload)
        except (ActionError, ValueError, TypeError, KeyError):
            return -1000.0
        if not self.landing_is_available(battle, actor, destination):
            return -1000.0
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id) if _present(enemy)
                   and battle.unit_can_be_selected(enemy, actor=actor)[0]]
        if not enemies:
            return -1000.0
        old = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        new = min(_distance_to_body(battle, actor, destination, enemy) for enemy in enemies)
        reach = max(0.0, old - new - actor.normal_move_distance()) * 12.0
        def danger(cell: Position) -> float:
            return sum(max(0.0, enemy.stat("attack") - actor.stat("defense") + 1.0)
                       for enemy in enemies if _distance_to_body(battle, actor, cell, enemy)
                       <= enemy.normal_move_distance() + enemy.targeting_range())
        rescue = max(0.0, danger(actor.position) - danger(destination)) * 28.0
        return reach + rescue - 15.0

    def ai_move_score(self, context: Any, base_score: float, destination: Position) -> float:
        return self.ai_payload_value(context.battle, context.actor,
                                     {"x": destination.x, "y": destination.y})

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destination = payload_position(payload)
        if destination not in self.available_cells(battle, actor):
            battle.log_public_event(f"{actor.name} 的瞬移落点失效。", source=actor)
            return
        battle.move_unit(actor, destination, via_skill=True, allow_anywhere=True,
                         max_distance=max(battle.width, battle.height), tags={self.code})
        battle.log_public_event(f"{actor.name} 瞬移到 ({destination.x},{destination.y})。", source=actor)


class MagusTransferStatus(StatusEffect):
    """A declared destination is attempted at the recipient's next own turn start."""

    def __init__(self, destination: Position) -> None:
        super().__init__("大魔法。传送预定", f"下次本人进攻回合开始时瞬移到 ({destination.x},{destination.y})。")
        self.destination = destination

    def on_owner_turn_start(self, battle: Battle) -> None:
        target = self.owner
        if target is None:
            return
        target.remove_status(self, battle)
        if not _present(target) or target.position == self.destination:
            return
        if not battle.can_place_unit(target, self.destination, ignore=target, mover=target):
            battle.log_public_event(f"{target.name} 的预定传送落点已被占用，传送落空。", target=target)
            return
        try:
            battle.move_unit(target, self.destination, via_skill=True, allow_anywhere=True,
                             max_distance=max(battle.width, battle.height), tags={"magus_transfer"})
        except ActionError:
            battle.log_public_event(f"{target.name} 的预定传送因位移限制落空。", target=target)
            return
        battle.log_public_event(f"{target.name} 按预定传送到 ({self.destination.x},{self.destination.y})。",
                                target=target)


class MagusTransferSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    target_unit_is_anchor = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("magus_transfer", "大魔法。传送", "2轮一次；选择己方单位和一格，目标下次本人进攻回合开始时瞬移到该格。",
                         cooldown_turns=2, target_mode="ally")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id) if _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def destinations(self, battle: Battle, target: Unit) -> list[Position]:
        if not _present(target):
            return []
        return [Position(x, y) for y in range(battle.height) for x in range(battle.width)
                if Position(x, y) != target.position
                and battle.can_place_unit(target, Position(x, y), ignore=target, mover=target)]

    def selection(self, battle: Battle, actor: Unit,
                  payload: dict[str, Any]) -> tuple[Unit, Position]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError("传送只能选择在场己方单位。")
        cell = payload_position(payload)
        if cell not in self.destinations(battle, target):
            raise ActionError("传送必须宣言当前完整合法的异位落格。")
        return target, cell

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not any(self.destinations(battle, target) for target in self.targets(battle, actor)):
            return False, "没有合法友军传送落格。"
        if payload and (payload.get("target_unit_id") or "x" in payload or "y" in payload):
            try:
                self.selection(battle, actor, payload)
            except (ActionError, ValueError, TypeError, KeyError) as exc:
                return False, str(exc)
        return True, ""

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        target, destination = self.selection(battle, actor, payload)
        return {"transfer_target_id": target.unit_id, "transfer_destination": destination.to_dict()}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("transfer_target_id") or payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for target in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(target)]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for target in targets for cell in battle.unit_cells(target)),
                "target_unit_ids": [target.unit_id for target in targets],
                "destinations_by_target": {target.unit_id: positions_to_dict(self.destinations(battle, target))
                                           for target in targets},
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates: list[tuple[float, dict[str, Any]]] = []
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id) if _present(enemy)
                   and battle.unit_can_be_selected(enemy, actor=actor)[0]]
        for target in self.targets(battle, actor):
            for cell in self.destinations(battle, target):
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": self.code, "target_unit_id": target.unit_id,
                           "x": cell.x, "y": cell.y}
                candidates.append((self._value_at(battle, target, cell, enemies), payload))
        candidates.sort(key=lambda item: item[0], reverse=True)
        return [payload for _, payload in candidates[:12]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target, cell = self.selection(battle, actor, payload)
        except (ActionError, ValueError, TypeError, KeyError):
            return -1000.0
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id) if _present(enemy)
                   and battle.unit_can_be_selected(enemy, actor=actor)[0]]
        return self._value_at(battle, target, cell, enemies)

    def _value_at(self, battle: Battle, target: Unit, cell: Position,
                  enemies: list[Unit]) -> float:
        if not enemies or target.position is None:
            return -1000.0
        before = min(battle.distance_between_units(target, enemy) for enemy in enemies)
        after = min(_distance_to_body(battle, target, cell, enemy) for enemy in enemies)
        advance = max(0.0, before - after - target.normal_move_distance()) * 9.0
        rescue = max(0.0, after - before) * (22.0 if target.current_hp <= target.max_health / 2 else 3.0)
        return max(advance, rescue) - 18.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("transfer_target_id") or payload.get("target_unit_id") or ""))
        destination = payload_position(payload.get("transfer_destination") or payload)
        if not _present(target) or target.player_id != actor.player_id:
            return
        for status in list(target.statuses):
            if isinstance(status, MagusTransferStatus):
                target.remove_status(status, battle)
        target.add_status(MagusTransferStatus(destination), source=actor)
        battle.log_public_event(f"{actor.name} 预定{target.name}下轮传送到 ({destination.x},{destination.y})。",
                                source=actor, target=target)


class MagusEmblemSkill(Skill):
    """The chosen 5×5 area restores each friendly occupant at resolution."""

    target_cells_are_geometry_only = True
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    ai_heuristic_heal_amount = 0.5

    def __init__(self) -> None:
        super().__init__("magus_emblem", "大魔法。纹章",
                         "每本人轮一次；选择范内5×5区域，其中己方单位各回1/2血、2魔。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 5, 5)

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        if "declared_emblem_cells" in payload:
            return battle.payload_positions(payload, "declared_emblem_cells")
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_emblem_cells": positions_to_dict(self.selected_cells(battle, actor, payload))}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview["requires_target"] = True
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(
            self.selected_cells(battle, actor, payload)) if unit.player_id == actor.player_id]

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            targets = self.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = sum(
            (0 if unit.cannot_heal else min(0.5, max(0.0, unit.max_health - unit.current_hp)) * 95.0)
            + min(2.0, max(0.0, unit.max_mana() - unit.current_mana)) * 22.0
            for unit in targets if _present(unit)
        )
        return value - 8.0 if value > 0 else -1000.0

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        choices = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                    "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]
        choices.sort(key=lambda payload: self.ai_payload_value(battle, actor, payload), reverse=True)
        return choices[:12]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if not _present(target):
                continue
            result = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                            is_hostile=False, record_effect_on_validation=False)
            if result.cancelled:
                continue
            actual = result.target
            battle.heal(HealContext(source=actor, target=actual, amount=0.5,
                                    action_name=self.name, tags={"skill"}, effect_source=self))
            actual.gain_mana(2.0)
            battle.record_skill_effect(actual)
