"""R112's visible space memory, movement seal and marked-space teleport."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, QueuedAction,
    Skill, Trait, Unit,
)
from wujiang.tactical.heroes.common import payload_direction, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


def _present(unit: Unit | None) -> bool:
    return bool(unit and unit.alive and not unit.banished and unit.position is not None)


class TenmonSpaceField(BattleFieldEffect):
    """A source-owned, nonoccupying map of marked and attack-sealed cells."""

    def __init__(self, source: Unit) -> None:
        super().__init__("天门空间", "本将实际影响过的空间公开标记四本人轮；普攻格同时封锁进出。")
        self.source_unit_id = source.unit_id
        self.marked: dict[Position, int] = {}
        self.locked: dict[Position, int] = {}
        self.moving_unit_ids: set[str] = set()

    def mark(self, cells: list[Position], *, attack: bool = False) -> None:
        for cell in cells:
            self.marked[cell] = 4
            if attack:
                self.locked[cell] = 4

    def affected_cells(self, battle: Battle) -> list[Position]:
        return sorted(self.marked, key=lambda cell: (cell.y, cell.x))

    def board_marker(self, battle: Battle) -> str:
        return "空"

    def _exempt(self, unit: Unit) -> bool:
        return unit.unit_id == self.source_unit_id or unit.unit_id in self.moving_unit_ids

    def allows_unit_position(self, battle: Battle, unit: Unit,
                             position: Position) -> bool:
        if self._exempt(unit):
            return True
        before = set(battle.unit_cells(unit)) if unit.position is not None else set()
        after = set(battle.unit_cells_at(unit, position))
        return not (after - before).intersection(self.locked)

    def allows_movement_step(self, battle: Battle, unit: Unit,
                            start: Position, end: Position) -> bool:
        if self._exempt(unit):
            return True
        before = set(battle.unit_cells_at(unit, start))
        after = set(battle.unit_cells_at(unit, end))
        return not (before ^ after).intersection(self.locked)

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        source = battle.units.get(self.source_unit_id)
        if not _present(source):
            battle.remove_field_effect(self)
            return
        if ended_player_id != source.player_id or not battle.unit_belongs_to_current_turn(source):
            return
        for registry in (self.marked, self.locked):
            for cell in list(registry):
                registry[cell] -= 1
                if registry[cell] <= 0:
                    del registry[cell]
        if not self.marked:
            battle.remove_field_effect(self)

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        if destroyed_unit.unit_id == self.source_unit_id:
            battle.remove_field_effect(self)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["locked_cells"] = positions_to_dict(list(self.locked))
        data["source_unit_id"] = self.source_unit_id
        return data

    def connected_space(self, start: Position) -> list[Position]:
        if start not in self.marked:
            return [start]
        seen = {start}
        frontier = [start]
        while frontier:
            current = frontier.pop()
            for cell in (current.offset(1, 0), current.offset(-1, 0),
                         current.offset(0, 1), current.offset(0, -1)):
                if cell in self.marked and cell not in seen:
                    seen.add(cell)
                    frontier.append(cell)
        return sorted(seen, key=lambda cell: (cell.y, cell.x))

    def translate(self, cells: list[Position], dx: int, dy: int) -> None:
        previous_marked = {cell: self.marked.pop(cell, 4) for cell in cells}
        previous_locked = {cell: self.locked.pop(cell) for cell in cells if cell in self.locked}
        for cell, duration in previous_marked.items():
            moved = cell.offset(dx, dy)
            self.marked[moved] = max(self.marked.get(moved, 0), duration)
        for cell, duration in previous_locked.items():
            moved = cell.offset(dx, dy)
            self.locked[moved] = max(self.locked.get(moved, 0), duration)


def _field(battle: Battle, actor: Unit, *, create: bool = False) -> TenmonSpaceField | None:
    field = next((effect for effect in battle.field_effects
                  if isinstance(effect, TenmonSpaceField)
                  and effect.source_unit_id == actor.unit_id), None)
    if field is None and create:
        field = TenmonSpaceField(actor)
        battle.add_field_effect(field, source=actor)
    return field


def _declared_space_cells(battle: Battle, actor: Unit, action_type: str,
                          payload: dict[str, Any]) -> list[Position]:
    if action_type == "attack":
        cells = battle.payload_positions(payload, "attack_cells")
        if cells:
            return cells
        if payload.get("declared_target_x") is not None:
            return [Position(int(payload["declared_target_x"]),
                             int(payload["declared_target_y"]))]
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return battle.unit_cells(target) if target is not None else []
    if action_type != "skill" or payload.get("skill_code") == "tenmon_time_chaos":
        return []
    skill = actor.get_skill(str(payload.get("skill_code") or ""))
    if skill is None:
        return []
    try:
        cells = skill.get_target_cells_for_payload(battle, actor, payload)
    except (ActionError, KeyError, TypeError, ValueError):
        cells = []
    if cells:
        return cells
    target = battle.units.get(str(payload.get("target_unit_id") or ""))
    return battle.unit_cells(target) if target is not None else []


class TenmonSpaceMarkTrait(Trait):
    def __init__(self) -> None:
        super().__init__("攻击技能记录空间", "本将普攻或区域技能实际声明覆盖的格形成公开空间标记，持续四本人轮。")

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        owner = self.owner
        if not _present(owner):
            return
        cells = _declared_space_cells(battle, owner, action_type, payload)
        if cells:
            _field(battle, owner, create=True).mark(cells)


class TenmonSpaceLockTrait(Trait):
    def __init__(self) -> None:
        super().__init__("攻击空间封锁", "本人普攻声明开始，被攻击空间除本人外不可进入或离开，持续四本人轮。")

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        owner = self.owner
        if action_type != "attack" or not _present(owner):
            return
        cells = _declared_space_cells(battle, owner, action_type, payload)
        if cells:
            _field(battle, owner, create=True).mark(cells, attack=True)


class TenmonSpaceManaTrait(Trait):
    def __init__(self) -> None:
        super().__init__("空间自然回魔", "本人进攻回合开始若站在自己标记空间，按自然回魔获得1魔。")

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        field = _field(battle, owner) if _present(owner) else None
        if field is None or not set(battle.unit_cells(owner)).intersection(field.marked):
            return
        gained = owner.gain_mana(1)
        if gained:
            battle.log_public_event(f"{owner.name} 站在标记空间中，自然回魔{gained:g}。",
                                    source=owner, target=owner)


class TenmonSpaceEdgeSkill(Skill):
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("tenmon_space_edge", "空间末梢",
                         "每本人轮一次；瞬移到本人四轮内攻击或技能实际标记的合法空间格。",
                         max_uses_per_turn=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        field = _field(battle, actor)
        if field is None:
            return []
        return [cell for cell in field.affected_cells(battle)
                if cell != actor.position and battle.can_place_unit(
                    actor, cell, ignore=actor, mover=actor)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        choices = self.destinations(battle, actor)
        if not choices:
            return False, "没有可瞬移的已标记合法空间格。"
        if payload and "x" in payload:
            try:
                if Position(int(payload["x"]), int(payload["y"])) not in choices:
                    return False, "请选择已标记的合法空间格。"
            except (KeyError, TypeError, ValueError):
                return False, "请选择已标记的合法空间格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [Position(int(payload["x"]), int(payload["y"]))]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.destinations(battle, actor) or actor.position is None:
            return -1000.0
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id) if _present(enemy)]
        if not enemies:
            return -1000.0
        before = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        after = min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies)
        return (before - after) * 18.0 + (35.0 if before > actor.targeting_range()
                and after <= actor.targeting_range() else 0.0) if after < before else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destination = Position(int(payload["x"]), int(payload["y"]))
        if destination not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的空间末梢落格已失效。", source=actor)
            return
        battle.move_unit(actor, destination, via_skill=True, allow_anywhere=True)


def _resolve_twist_collision(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("twist_collision_target_id") or ""))
    if not _present(actor) or not _present(target):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"),
        is_skill=True, action_name="空间扭曲碰撞",
        tags={"skill", "tenmon_space_twist", "collision"},
    ))


class TenmonSpaceTwistSkill(Skill):
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("tenmon_space_twist", "空间扭曲",
                         "每本人轮一次；从本人范内选一格和方向，将该格所在连通空间直线移动最多五格；格上单位跟随，首次单位碰撞即停且双方受当前攻技能伤。",
                         max_uses_per_turn=1, target_mode="cell",
                         direction_mode="required")

    def starts(self, battle: Battle, actor: Unit) -> list[Position]:
        return [cell for cell in battle.cells_within_distance(actor, actor.targeting_range())
                if cell not in battle.unit_cells(actor)]

    def _selection(self, battle: Battle, actor: Unit,
                   payload: dict[str, Any]) -> tuple[Position, int, int]:
        try:
            start = Position(int(payload["x"]), int(payload["y"]))
            dx, dy = payload_direction(payload)
        except (ActionError, KeyError, TypeError, ValueError) as error:
            raise ActionError("空间扭曲需要合法起格及方向。") from error
        if start not in self.starts(battle, actor) or (dx, dy) not in ALL_DIRECTIONS:
            raise ActionError("空间扭曲起格不在本人当前范内，或方向非法。")
        return start, dx, dy

    def _region(self, battle: Battle, actor: Unit,
                payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_twist_space")
        if declared:
            return declared
        start, _, _ = self._selection(battle, actor, payload)
        field = _field(battle, actor)
        return field.connected_space(start) if field else [start]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.starts(battle, actor):
            return False, "本人当前范内没有可选空间格。"
        if payload and ("x" in payload or "direction" in payload):
            try:
                self._selection(battle, actor, payload)
            except ActionError as error:
                return False, str(error)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.starts(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "cell_direction", "directions": [
                    {"dx": dx, "dy": dy, "label": f"{dx:+d},{dy:+d}"}
                    for dx, dy in ALL_DIRECTIONS]}}

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_twist_space": positions_to_dict(self._region(battle, actor, payload))}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self._region(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return list(battle.effect_units_at_cells(self._region(battle, actor, payload)))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y, "direction": {"dx": dx, "dy": dy}}
                for cell in self.starts(battle, actor) for dx, dy in ALL_DIRECTIONS]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            region = self._region(battle, actor, payload)
            _, dx, dy = self._selection(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        occupants = [unit for unit in battle.effect_units_at_cells(region)
                     if _present(unit) and unit is not actor]
        if not occupants:
            return -1000.0
        score = -12.0
        moving_ids = {unit.unit_id for unit in occupants}
        for unit in occupants:
            destination = unit.position.offset(dx, dy)
            if not battle.in_bounds(destination):
                continue
            blockers = [other for other in battle.units_at_cells(
                battle.unit_cells_at(unit, destination))
                if _present(other) and other.unit_id not in moving_ids]
            if blockers:
                impact = 75.0 * min(unit.current_hp, max(0, actor.stat("attack") - unit.stat("defense")))
                score += impact if unit.player_id != actor.player_id else -impact * 1.5
                for other in blockers:
                    impact = 75.0 * min(other.current_hp, max(0, actor.stat("attack") - other.stat("defense")))
                    score += impact if other.player_id != actor.player_id else -impact * 1.5
            elif unit.player_id != actor.player_id:
                before = battle.distance_between_units(actor, unit)
                after = battle.unit_distance_to_cell(actor, destination)
                score += (before - after) * 16.0
        return score if score > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        region = self._region(battle, actor, payload)
        _, dx, dy = self._selection(battle, actor, payload)
        field = _field(battle, actor)
        if field is None or not region:
            return
        for _ in range(5):
            following = [cell.offset(dx, dy) for cell in region]
            if any(not battle.in_bounds(cell) or (cell.x, cell.y) in battle.blocked_cells
                   for cell in following):
                break
            moving = [unit for unit in battle.effect_units_at_cells(region)
                      if _present(unit)]
            moving_ids = {unit.unit_id for unit in moving}
            collisions: dict[str, Unit] = {}
            for unit in moving:
                destination = unit.position.offset(dx, dy)
                footprint = battle.unit_cells_at(unit, destination)
                if any(not battle.in_bounds(cell) or (cell.x, cell.y) in battle.blocked_cells
                       for cell in footprint):
                    collisions[unit.unit_id] = unit
                    continue
                for other in battle.units_at_cells(footprint):
                    if _present(other) and other.unit_id not in moving_ids:
                        collisions[unit.unit_id] = unit
                        collisions[other.unit_id] = other
            if collisions:
                for target in collisions.values():
                    battle.queue_skill_effect_action(
                        actor=actor, display_name="空间扭曲碰撞",
                        effect_code="tenmon_space_twist_collision",
                        payload={"twist_collision_target_id": target.unit_id},
                        target_units=[target], include_cell_units=False,
                        hostile=target.player_id != actor.player_id,
                        effect_resolver=_resolve_twist_collision,
                    )
                break
            field.moving_unit_ids.update(moving_ids)
            try:
                if any(not battle.terrain_step_allowed(
                           unit, unit.position, unit.position.offset(dx, dy),
                           skill_displacement=True)
                       or not battle.can_place_unit(
                           unit, unit.position.offset(dx, dy), ignore=unit,
                           mover=unit, ignore_units=True)
                       for unit in moving):
                    break
                ordered = sorted(moving,
                                 key=lambda unit: (-(unit.position.x * dx + unit.position.y * dy),
                                                   unit.unit_id))
                for unit in ordered:
                    battle.move_unit(unit, unit.position.offset(dx, dy), via_skill=True,
                                     forced=True, allow_anywhere=True)
                field.translate(region, dx, dy)
                region = following
            except ActionError:
                break
            finally:
                field.moving_unit_ids.difference_update(moving_ids)
