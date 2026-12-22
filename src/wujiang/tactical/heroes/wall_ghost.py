"""R153 墙鬼: selected destructible maze terrain and terrain passage."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, Position, Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import positions_to_dict


class MazeWall(AbstractHero):
    hero_code = "wall_ghost_maze_wall"
    hero_name = "迷宫之墙"
    role = "地形单位"
    attribute = "暗"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=0, defense=7, speed=0, attack_range=0, mana=0)
    stat_minimums = {"attack": 0.0, "speed": 0.0, "attack_range": 0.0, "mana": 0.0}
    raw_skill_text = ""
    raw_trait_text = "被视为地形；不能附身、停留或独立行动。"
    ai_avoid_as_target = True

    def __init__(self, player_id: int, *, unit_id: str | None = None) -> None:
        self.is_terrain = True
        super().__init__(player_id, unit_id=unit_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []

    def can_take_turn_actions(self, battle: Battle) -> bool:
        return False


class WallGhostFormStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("墙鬼变身", "四个本人轮内守固定为4。", duration=4,
                         tick_scope="owner_turn_end")

    def finalize_stat(self, stat_name: str, value: float) -> float:
        return 4.0 if stat_name == "defense" else value


class WallGhostFormSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("wall_ghost_form", "变身", "本场一次；守变为4，持续4个本人轮。",
                         max_uses_per_battle=1, target_mode="self")
        self.is_ultimate = True

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(WallGhostFormStatus())

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.stat("defense") >= 4:
            return -1000.0
        nearest = min((battle.distance_between_units(actor, enemy)
                       for enemy in battle.enemy_units(actor.player_id)
                       if enemy.alive and enemy.position is not None), default=99)
        return 70.0 if nearest <= 4 else 15.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class WallGhostTerrainTrait(Trait):
    def __init__(self, *, forbid_special_landing: bool = False) -> None:
        super().__init__("穿墙", "可以穿越但不能停留在地形。")
        self.forbid_special_landing = forbid_special_landing

    def allows_normal_terrain_traversal(self, battle: Battle, actor: Unit) -> bool:
        return actor is self.owner

    def normal_move_destination_allowed(self, battle: Battle, actor: Unit, destination: Position) -> bool:
        forbid_landing = getattr(self, "forbid_special_landing", getattr(actor, "hero_code", "") == "excel_r153")
        return not forbid_landing or all(
            (cell.x, cell.y) not in battle.special_terrain_cells for cell in battle.unit_cells_at(actor, destination)
        )


class WallGhostResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("穿墙后重置", "穿过墙壁后重置本轮普通移动次数。")

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        owner = self.owner
        if (owner is None or ctx.unit is not owner or ctx.via_skill or ctx.forced
                or len(ctx.path) < 3):
            return
        # Only an actual intermediate terrain crossing grants a new move.
        if any((step.x, step.y) in battle.blocked_cells or (step.x, step.y) in battle.special_terrain_cells
               or any(getattr(other, "is_terrain", False)
                      for other in battle.units_at(step, ignore=owner))
               or any(getattr(effect, "is_terrain", False)
                      and step in effect.affected_cells(battle)
                      for effect in battle.field_effects)
               for step in ctx.path[1:-1]):
            owner.normal_move_actions_used = 0
            owner.normal_move_steps_used = 0
            owner.move_used = False
            battle.log_public_event(f"{owner.name} 穿过地形，重置本轮普通移动次数。", source=owner)


class WallGhostMazeSkill(Skill):
    public_summon_type = MazeWall
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("wall_ghost_maze", "创造者。迷宫",
                         "每本人轮首次免费，其余1魔。在周围17×17选12个空格召唤守7地形墙，保留现存单位至少一个原有移动出口。",
                         mana_cost=1, target_mode="cell")

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        self.sync_turn_scope(battle)
        return 0.0 if self.uses_this_turn == 0 else 1.0

    def available_cells(self, battle: Battle, actor: Unit,
                        *, viewer_preview: bool = False) -> list[Position]:
        if actor.position is None:
            return []
        wall = MazeWall(actor.player_id, unit_id="wall_ghost_maze_wall-placement-probe")
        return [cell for cell in battle.cells_within_distance(actor, 8)
                if battle.can_place_unit(wall, cell, mover=wall,
                                         allow_stealth_overlap=viewer_preview)
                and not any(not (viewer_preview and other.player_id != actor.player_id
                                 and other.is_stealthed())
                            for other in battle.units_at(cell))]

    @staticmethod
    def _exits(battle: Battle, unit: Unit) -> list[Position]:
        if unit.position is None or unit.cannot_move or unit.cannot_normal_move:
            return []
        distance = unit.normal_move_distance()
        if distance <= 0:
            return []
        components = tuple(unit.iter_components())
        if any(not effect.can_use_normal_move(battle, unit)[0] for effect in (*components, *battle.field_effects)):
            return []
        # For units that can traverse the new walls, a valid endpoint can
        # lie beyond a neighbor where the unit cannot stop.
        if battle.unit_passes_through_units(unit) or any(
                component.allows_normal_terrain_traversal(battle, unit) for component in components):
            return [cell for cell in battle.reachable_positions(unit, max_distance=distance, use_movement_cost=True)
                    if all(component.normal_move_destination_allowed(battle, unit, cell) for component in components)]
        return [cell for cell in battle.neighbors(unit.position)
                if battle.terrain_step_allowed(unit, unit.position, cell)
                and battle.normal_movement_step_cost(unit, unit.position, cell) <= distance
                and battle.can_place_unit(unit, cell, ignore=unit, mover=unit)
                and all(component.normal_move_destination_allowed(battle, unit, cell) for component in components)]

    def _exit_footprints(self, battle: Battle) -> list[list[set[Position]]]:
        result = []
        for unit in battle.all_units():
            if not unit.alive or unit.banished or unit.position is None or getattr(unit, "is_terrain", False):
                continue
            exits = self._exits(battle, unit)
            if exits:
                result.append([set(battle.unit_cells_at(unit, cell)) for cell in exits])
        return result

    def preserves_exits(self, battle: Battle, walls: set[Position],
                        *, exit_footprints: list[list[set[Position]]] | None = None) -> bool:
        if exit_footprints is None:
            exit_footprints = self._exit_footprints(battle)
        return all(any(walls.isdisjoint(footprint) for footprint in exits) for exits in exit_footprints)

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        try:
            selected = battle.payload_positions(payload, "cells")
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("请选择十二个合法的迷宫墙落格。") from exc
        if len(selected) != 12 or len(set(selected)) != 12:
            raise ActionError("须选择十二个不同的迷宫墙落格。")
        available = set(self.available_cells(battle, actor))
        if any(cell not in available for cell in selected):
            raise ActionError("迷宫墙落格被占用或超出周围17×17。")
        if not self.preserves_exits(battle, set(selected)):
            raise ActionError("迷宫墙不能封死现存单位的全部原有移动出口。")
        return selected

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if len(self.available_cells(battle, actor)) < 12:
            return False, "周围不足十二个合法迷宫墙空格。"
        if payload and "cells" in payload:
            try:
                self.selected_cells(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.available_cells(battle, actor, viewer_preview=True)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "pattern_cells", "patterns": [],
                              "ordered": False, "required_cells": 12}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def _ai_groups(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        available = self.available_cells(battle, actor, viewer_preview=True)
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None and not unit.banished
                   and battle.unit_can_be_selected(unit, actor=actor)[0]]
        if len(available) < 12:
            return []
        groups: list[list[Position]] = []
        exit_footprints = self._exit_footprints(battle)
        for reverse in (False, True):
            ranked = sorted(available, key=lambda cell: (
                min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=8),
                cell.y, cell.x), reverse=reverse)
            chosen: list[Position] = []
            for cell in ranked:
                if self.preserves_exits(battle, set(chosen) | {cell},
                                        exit_footprints=exit_footprints):
                    chosen.append(cell)
                if len(chosen) == 12:
                    groups.append(chosen)
                    break
        return [group for group in groups
                if self.can_use(battle, actor, {"cells": positions_to_dict(group)})[0]]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "cells": positions_to_dict(group)}
                for group in self._ai_groups(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_cells(battle, actor, payload)
        except ActionError:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None
                   and battle.unit_can_be_selected(unit, actor=actor)[0]]
        proximity = sum(max(0, 5 - min((battle.unit_distance_to_cell(enemy, cell)
                                        for enemy in enemies), default=8)) for cell in cells)
        return 35.0 + proximity * 1.5 - 5.0 * sum(
            isinstance(unit, MazeWall) and unit.summoner_id == actor.unit_id
            for unit in battle.all_units() if unit.alive)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for cell in self.selected_cells(battle, actor, payload):
            battle.summon_unit(MazeWall(actor.player_id), cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 召唤十二座迷宫之墙。", source=actor)
