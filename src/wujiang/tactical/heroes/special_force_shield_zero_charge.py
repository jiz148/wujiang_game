"""R315's stepwise 2×2 charge and forced enemy push chain."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.special_force_energy import energy_of, spend_energy


_DIRECTIONS = ((-1, -1), (-1, 0), (-1, 1), (0, -1),
               (0, 1), (1, -1), (1, 0), (1, 1))


def _present(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


def _push_contact_damage(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("charge_contact_target_id") or ""))
    if (target is None or not _present(target) or not _present(actor)
            or battle.distance_between_units(actor, target) > 1):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target,
        attack_power=float(queued.payload["charge_contact_power"]),
        is_skill=True, action_name="万吨冲锋接触伤",
        tags={"skill", "zero_ton_charge", "push_contact"},
    ))


class ShieldZeroTonCharge(Skill):
    """Push every colliding enemy one step ahead of each occupied body step."""

    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("zero_ton_charge", "万吨冲锋",
                         "消耗3新能源，沿所选直线移动最多6格；逐格推动碰撞敌军，遇无敌、友军、地形或推不动时停止。结束后被推动且接触本体者受当前攻技能伤。",
                         target_mode="cell")

    def paths(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        paths = []
        for dx, dy in _DIRECTIONS:
            route: list[Position] = []
            for step in range(1, 7):
                anchor = actor.position.offset(dx * step, dy * step)
                if not all(battle.in_bounds(cell) for cell in actor.footprint_cells_at(anchor)):
                    break
                route.append(anchor)
            if route:
                paths.append(route)
        return paths

    def selected_path(self, battle: Battle, actor: Unit,
                      payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_charge_path")
        return declared or match_payload_pattern(payload, self.paths(battle, actor),
                                                 require_order=True)

    def affected_cells(self, battle: Battle, actor: Unit,
                       route: list[Position]) -> list[Position]:
        cells = {cell for anchor in route for cell in actor.footprint_cells_at(anchor)}
        return sorted(cells, key=lambda cell: (cell.x, cell.y))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if energy_of(actor) < 3:
            return False, "万吨冲锋需要3个新能源计数点。"
        if actor.cannot_move or not self.paths(battle, actor):
            return False, "当前不能向合法方向冲锋。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.selected_path(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择一条最多6格的完整直线冲锋路径。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.paths(battle, actor), ordered=True)
        cells = {cell for route in self.paths(battle, actor)
                 for cell in self.affected_cells(battle, actor, route)}
        targets = [unit.unit_id for unit in battle.effect_units_at_cells(cells)
                   if unit is not actor and battle.unit_can_be_selected(unit, actor=actor)[0]]
        result.update({"target_unit_ids": targets, "secondary_cells": [],
                       "requires_target": True})
        return result

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_charge_path": positions_to_dict(
            self.selected_path(battle, actor, payload))}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.affected_cells(battle, actor, self.selected_path(battle, actor, payload))

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.get_target_cells_for_payload(
            battle, actor, payload), ignore=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "cells": positions_to_dict(route)}
                for route in self.paths(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if energy_of(actor) < 3:
            return -1000.0
        try:
            route = self.selected_path(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        cells = self.affected_cells(battle, actor, route)
        score = -32.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if not battle.unit_can_be_selected(target, actor=actor)[0]:
                continue
            if target.player_id == actor.player_id or getattr(target, "is_terrain", False):
                score -= 75.0
                continue
            if target.magic_immunity and target.physical_immunity:
                score -= 75.0
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            score += damage * 80.0 + 32.0
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    @staticmethod
    def _pushable(actor: Unit, target: Unit) -> bool:
        return (_present(target) and target.player_id != actor.player_id
                and not getattr(target, "is_terrain", False)
                and not getattr(target, "standable_terrain", False)
                and not (target.magic_immunity and target.physical_immunity)
                and not (target.cannot_move and any(
                    getattr(status, "prevents_forced_movement", False)
                    for status in target.statuses)))

    def _plan_step(self, battle: Battle, actor: Unit, next_anchor: Position,
                   direction: tuple[int, int]) -> list[tuple[Unit, Position]] | None:
        dx, dy = direction
        if not battle.terrain_step_allowed(actor, actor.position, next_anchor,
                                           skill_displacement=True):
            return None
        actor_next = set(actor.footprint_cells_at(next_anchor))
        projected: dict[str, Position] = {}
        order: list[Unit] = []
        units = [unit for unit in battle.all_units() if unit is not actor and _present(unit)]

        def body(unit: Unit) -> set[Position]:
            return set(unit.footprint_cells_at(projected.get(unit.unit_id, unit.position)))

        def push(target: Unit, visiting: set[str]) -> bool:
            if target.unit_id in visiting or not self._pushable(actor, target):
                return False
            current = projected.get(target.unit_id, target.position)
            landing = current.offset(dx, dy)
            if not all(battle.in_bounds(cell) for cell in target.footprint_cells_at(landing)):
                return False
            visiting.add(target.unit_id)
            blockers = [unit for unit in units if unit is not target
                        and body(unit).intersection(target.footprint_cells_at(landing))]
            blockers.sort(key=lambda unit: unit.position.x * dx + unit.position.y * dy,
                          reverse=True)
            for blocker in blockers:
                if not push(blocker, visiting):
                    visiting.remove(target.unit_id)
                    return False
            visiting.remove(target.unit_id)
            projected[target.unit_id] = landing
            if target not in order:
                order.append(target)
            return True

        blockers = [unit for unit in units if body(unit).intersection(actor_next)]
        blockers.sort(key=lambda unit: unit.position.x * dx + unit.position.y * dy,
                      reverse=True)
        for blocker in blockers:
            if body(blocker).intersection(actor_next) and not push(blocker, set()):
                return None
        originals = {unit.unit_id: unit.position for unit in order}
        try:
            for unit in order:
                unit.position = projected[unit.unit_id]
            if not battle.can_place_unit(actor, next_anchor, ignore=actor, mover=actor):
                return None
            for unit in order:
                if not battle.can_place_unit(unit, unit.position, ignore=unit, mover=unit):
                    return None
        finally:
            for unit in order:
                unit.position = originals[unit.unit_id]
        return [(unit, projected[unit.unit_id]) for unit in order]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        route = self.selected_path(battle, actor, payload)
        if not spend_energy(actor, 3):
            raise ActionError("万吨冲锋没有足够新能源。")
        direction = (route[0].x - actor.position.x, route[0].y - actor.position.y)
        pushed: dict[str, Unit] = {}
        for next_anchor in route:
            plan = self._plan_step(battle, actor, next_anchor, direction)
            if plan is None:
                break
            try:
                for target, landing in plan:
                    result = battle.move_unit(
                        target, landing, via_skill=True, forced=True,
                        max_distance=1, tags={self.code, "forced_push"},
                    )
                    if result.cancelled:
                        raise ActionError("万吨冲锋的强制位移被阻止。")
                    pushed[target.unit_id] = target
                moved = battle.move_unit(actor, next_anchor, via_skill=True,
                                         max_distance=1, tags={self.code})
                if moved.cancelled:
                    break
            except ActionError:
                break
        if not _present(actor):
            return
        for target in pushed.values():
            if _present(target) and battle.distance_between_units(actor, target) <= 1:
                battle.queue_skill_effect_action(
                    actor=actor, display_name="万吨冲锋接触伤",
                    effect_code="zero_ton_charge_contact",
                    payload={"charge_contact_target_id": target.unit_id,
                             "charge_contact_power": actor.stat("attack")},
                    target_units=[target], include_cell_units=False,
                    hostile=True, effect_resolver=_push_contact_damage,
                )
