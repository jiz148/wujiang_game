"""R153 墙鬼: selected destructible maze terrain and terrain passage."""

from __future__ import annotations

from collections import deque
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, Position, Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.engine.geometry import neighbor_coordinates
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

    def __init__(self, player_id: int) -> None:
        self.is_terrain = True
        super().__init__(player_id, is_summon=True)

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
    def __init__(self) -> None:
        super().__init__("穿墙", "可以穿越但不能停留在地形。")

    def allows_normal_terrain_traversal(self, battle: Battle, actor: Unit) -> bool:
        return actor is self.owner


class WallGhostResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("穿墙后重置", "穿过墙壁后重置本轮普通移动次数。")

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        owner = self.owner
        if (owner is None or ctx.unit is not owner or ctx.via_skill or ctx.forced
                or len(ctx.path) < 3):
            return
        # Only an actual intermediate terrain crossing grants a new move.
        if any((step.x, step.y) in battle.blocked_cells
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
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("wall_ghost_maze", "创造者。迷宫",
                         "每本人轮首次免费，其余1魔；在周围17×17选12个空格召唤守7地形墙，召唤时不能封死任何范围。",
                         mana_cost=1, target_mode="cell")

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None) -> float:
        self.sync_turn_scope(battle)
        return 0.0 if self.uses_this_turn == 0 else 1.0

    def available_cells(self, battle: Battle, actor: Unit,
                        *, viewer_preview: bool = False) -> list[Position]:
        if actor.position is None:
            return []
        wall = MazeWall(actor.player_id)
        return [cell for cell in battle.cells_within_distance(actor, 8)
                if battle.can_place_unit(wall, cell, mover=wall,
                                         allow_stealth_overlap=viewer_preview)
                and not any(not (viewer_preview and other.player_id != actor.player_id
                                 and other.is_stealthed())
                            for other in battle.units_at(cell))]

    @staticmethod
    def _exits(battle: Battle, unit: Unit, walls: set[Position]) -> list[Position]:
        if unit.position is None or unit.cannot_move or unit.stat("speed") <= 0:
            return []
        return [cell for cell in battle.neighbors(unit.position)
                if battle.terrain_step_allowed(unit, unit.position, cell)
                and battle.can_place_unit(unit, cell, ignore=unit, mover=unit)
                and not any(body in walls for body in battle.unit_cells_at(unit, cell))]

    @staticmethod
    def _open_terrain_cells(battle: Battle) -> set[tuple[int, int]]:
        blocked = set(battle.blocked_cells) | set(battle.special_terrain_cells)
        for unit in battle.all_units():
            if unit.alive and not unit.banished and getattr(unit, "is_terrain", False):
                blocked.update((cell.x, cell.y) for cell in battle.unit_cells(unit))
        for effect in battle.field_effects:
            if getattr(effect, "is_terrain", False):
                blocked.update((cell.x, cell.y) for cell in effect.affected_cells(battle))
        return {(x, y) for x in range(battle.width) for y in range(battle.height)} - blocked

    @staticmethod
    def _open_regions(battle: Battle, cells: set[tuple[int, int]],
                      unit: Unit | None = None) -> list[set[tuple[int, int]]]:
        remaining = set(cells)
        regions: list[set[tuple[int, int]]] = []
        while remaining:
            start = remaining.pop()
            region = {start}
            queue = deque([start])
            while queue:
                x, y = queue.popleft()
                for next_cell in neighbor_coordinates(battle.width, battle.height, x, y):
                    if (next_cell in remaining
                            and (unit is None or battle.terrain_step_allowed(
                                unit, Position(x, y), Position(*next_cell)))):
                        remaining.remove(next_cell)
                        region.add(next_cell)
                        queue.append(next_cell)
            regions.append(region)
        return regions

    def _large_unit_regions(self, battle: Battle,
                            terrain_open: set[tuple[int, int]]) -> list[tuple[Unit, list[set[tuple[int, int]]]]]:
        result: list[tuple[Unit, list[set[tuple[int, int]]]]] = []
        for unit in battle.all_units():
            if (not unit.alive or unit.banished or unit.position is None
                    or getattr(unit, "is_terrain", False) or len(unit.footprint_offsets) <= 1
                    or getattr(unit, "has_flying", False)
                    or any(component.allows_normal_terrain_traversal(battle, unit)
                           for component in unit.iter_components())):
                continue
            anchors = {(x, y) for x in range(battle.width) for y in range(battle.height)
                       if all((body.x, body.y) in terrain_open
                              for body in battle.unit_cells_at(unit, Position(x, y)))
                       and battle.can_place_unit(unit, Position(x, y), ignore=unit,
                                                 mover=unit, ignore_units=True)}
            result.append((unit, self._open_regions(battle, anchors, unit)))
        return result

    def preserves_exits(self, battle: Battle, walls: set[Position],
                        *, baseline_regions: list[set[tuple[int, int]]] | None = None,
                        large_regions: list[tuple[Unit, list[set[tuple[int, int]]]]] | None = None) -> bool:
        if not all(not baseline or self._exits(battle, unit, walls)
                   for unit in battle.all_units()
                   if unit.alive and not unit.banished and unit.position is not None
                   and not getattr(unit, "is_terrain", False)
                   for baseline in [self._exits(battle, unit, set())]):
            return False
        # Preserve every pre-existing walkable region, including empty areas.
        # Recompute against the already summoned walls on every use.
        new_walls = {(cell.x, cell.y) for cell in walls}
        terrain_open = self._open_terrain_cells(battle) if baseline_regions is None or large_regions is None else None
        regions = baseline_regions if baseline_regions is not None else self._open_regions(battle, terrain_open)
        for region in regions:
            open_after = region - new_walls
            if open_after and len(self._open_regions(battle, open_after)) > 1:
                return False
        large = large_regions if large_regions is not None else self._large_unit_regions(battle, terrain_open)
        for unit, anchor_regions in large:
            for region in anchor_regions:
                open_after = {anchor for anchor in region
                              if all((body.x, body.y) not in new_walls
                                     for body in battle.unit_cells_at(unit, Position(*anchor)))}
                origin = (unit.position.x, unit.position.y)
                if origin in region:
                    adjacent = neighbor_coordinates(battle.width, battle.height, *origin)
                    if (any(cell in region and battle.terrain_step_allowed(
                            unit, unit.position, Position(*cell)) for cell in adjacent)
                            and not any(cell in open_after and battle.terrain_step_allowed(
                                unit, unit.position, Position(*cell)) for cell in adjacent)):
                        return False
                if open_after and len(self._open_regions(battle, open_after, unit)) > 1:
                    return False
        return True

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
            raise ActionError("迷宫墙不能封死单位出口或任何可通行区域。")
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
        terrain_open = self._open_terrain_cells(battle)
        baseline_regions = self._open_regions(battle, terrain_open)
        large_regions = self._large_unit_regions(battle, terrain_open)
        for reverse in (False, True):
            ranked = sorted(available, key=lambda cell: (
                min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=8),
                cell.y, cell.x), reverse=reverse)
            chosen: list[Position] = []
            for cell in ranked:
                if self.preserves_exits(battle, set(chosen) | {cell},
                                        baseline_regions=baseline_regions,
                                        large_regions=large_regions):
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
