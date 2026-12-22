"""R180 六武冢。矢一: hollow wooden fences and clan rescue."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, MoveContext, Position, QueuedAction, Skill, Stats, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, payload_position, positions_to_dict
from wujiang.tactical.heroes.magus_cleric import MagusBlinkSkill
from wujiang.tactical.heroes.mechanics.clan_guard import ClanGuardTraitBase, clan_neighbors, present
from wujiang.tactical.heroes.mechanics.foundation import PermanentMagicImmunityTrait


def _lethal_basic_attack(battle: Battle, enemy: Unit, friend: Unit) -> bool:
    return (not enemy.cannot_attack and not friend.total_shields() and not friend.physical_immunity
            and battle.damage_rule.calculate_damage(enemy.stat("attack"), friend.stat("defense")) >= friend.current_hp)


class WoodFenceLifetime(Trait):
    def __init__(self) -> None:
        super().__init__("木篱期限", "施术者的第三个本人回合结束时消散。")
        self.owner_turns = 0

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        fence = self.owner
        if fence is None or not fence.alive:
            return
        owner = battle.units.get(fence.summoner_id)
        if owner is None or not battle.unit_belongs_to_current_turn(owner):
            return
        self.owner_turns += 1
        if self.owner_turns >= 3:
            fence.alive = False
            battle.remove_unit(fence)
            battle.log_public_event(f"{fence.name} 持续三轮后消散。", source=fence)


class YaichiWoodFence(AbstractHero):
    hero_code = "yaichi_wood_fence"
    hero_name = "六五冢的木篱"  # The current source row spells this 六五冢.
    role = "地形单位"
    attribute = "木"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=0, defense=5, speed=0, attack_range=0, mana=0)
    stat_minimums = {"attack": 0.0, "speed": 0.0, "attack_range": 0.0, "mana": 0.0}
    raw_skill_text = ""
    raw_trait_text = "守5，魔免，既是可攻击单位也是可站立地形；持续3轮。"

    def __init__(self, player_id: int) -> None:
        self.is_terrain = True
        self.standable_terrain = True
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [PermanentMagicImmunityTrait(), WoodFenceLifetime()]

    def can_take_turn_actions(self, battle: Battle) -> bool:
        return False


class YaichiTeleport(MagusBlinkSkill):
    ai_reaction_score_phase = "after_hidden_source"

    def __init__(self) -> None:
        super().__init__()
        self.code = "yaichi_teleport"
        self.description = "随时使用；每4本人轮一次，瞬移到全场合法空格。"
        self.cooldown_turns = 4
        self.timing = "instant"

    def landing_is_available(self, battle: Battle, actor: Unit, destination: Position) -> bool:
        return (actor.position is not None and not actor.cannot_move and not getattr(actor, "standable_terrain", False)
                and destination != actor.position and battle.in_bounds(destination)
                and battle.terrain_step_allowed(actor, actor.position, destination)
                and battle.can_place_unit(actor, destination, ignore=actor, mover=actor))

    def can_use(self, battle: Battle, actor: Unit, payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = Skill.can_use(self, battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and any(key in payload for key in ("x", "y", "cells")):
            return ((True, "") if self.declared_reaction_landing_valid(battle, actor, payload)
                    else (False, "请选择完整合法的瞬移落点。"))
        return (True, "") if self.available_cells(battle, actor) else (False, "当前没有合法瞬移落点。")

    def can_react_to(self, battle: Battle, actor: Unit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        return (True, "") if self.available_cells(battle, actor) else (False, "当前没有合法瞬移落点。")

    def declared_reaction_landing_valid(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> bool:
        try:
            return self.landing_is_available(battle, actor, payload_position(payload))
        except (ActionError, KeyError, TypeError, ValueError):
            return False

    def can_react_with_payload(self, battle: Battle, actor: Unit, queued_action: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        return ((True, "") if self.declared_reaction_landing_valid(battle, actor, payload or {})
                else (False, "请选择完整合法的瞬移落点。"))

    def reaction_preview(self, battle: Battle, actor: Unit, queued_action: QueuedAction) -> dict[str, Any]:
        return self.preview(battle, actor)

    def ai_reaction_score(self, context: Any) -> float:
        destination = context.destination()
        threat = context.threat(context.proxy_target())
        if (context.actor.unit_id not in context.queued_action.target_unit_ids or threat <= 0
                or destination is None or context.destination_still_targeted(destination)):
            return -1000.0
        return threat + max(0.0, self.ai_payload_value(context.battle, context.actor, context.payload))


class YaichiWoodBow(Skill):
    public_summon_type = YaichiWoodFence
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("yaichi_wood_bow", "六武冢的木弓",
                         "每3本人轮一次；范内选完整空的n×n口字区域，边框召唤守5魔免地形木篱3轮；紫炎的霞城中每轮一次。",
                         cooldown_turns=3, max_uses_per_turn=1, target_mode="cell")

    @staticmethod
    def _border(x: int, y: int, size: int) -> list[Position]:
        return [Position(xx, yy) for yy in range(y, y + size)
                for xx in range(x, x + size)
                if xx in (x, x + size - 1) or yy in (y, y + size - 1)]

    def patterns(self, battle: Battle, actor: Unit, *, viewer_preview: bool = False) -> list[list[Position]]:
        if actor.position is None:
            return []
        fence = YaichiWoodFence(actor.player_id)
        max_size = min(battle.width, battle.height)
        if max_size < 3:
            return []

        # Each prefix table counts tiles in the rectangle above and left of an edge.
        reach = actor.targeting_range()
        in_range = [[0] * (battle.width + 1) for _ in range(battle.height + 1)]
        occupied = [[0] * (battle.width + 1) for _ in range(battle.height + 1)]
        for y in range(battle.height):
            row_in_range = row_occupied = 0
            for x in range(battle.width):
                cell = Position(x, y)
                row_in_range += battle.unit_distance_to_cell(actor, cell) <= reach
                row_occupied += any(not (viewer_preview and unit.player_id != actor.player_id
                                         and unit.is_stealthed()) for unit in battle.units_at(cell))
                in_range[y + 1][x + 1] = in_range[y][x + 1] + row_in_range
                occupied[y + 1][x + 1] = occupied[y][x + 1] + row_occupied

        def square_count(prefix: list[list[int]], x: int, y: int, size: int) -> int:
            left, right = x, x + size
            top, bottom = y, y + size
            return prefix[bottom][right] - prefix[top][right] - prefix[bottom][left] + prefix[top][left]

        result: list[list[Position]] = []
        can_place: dict[Position, bool] = {}
        for size in range(3, max_size + 1):
            for y in range(battle.height - size + 1):
                for x in range(battle.width - size + 1):
                    if not square_count(in_range, x, y, size) or square_count(occupied, x, y, size):
                        continue
                    border = self._border(x, y, size)
                    for cell in border:
                        if cell not in can_place:
                            can_place[cell] = battle.can_place_unit(fence, cell, mover=fence,
                                                                    allow_stealth_overlap=viewer_preview)
                        if not can_place[cell]:
                            break
                    else:
                        result.append(border)
        return result

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def allows_additional_use_during_cooldown(self, battle: Battle, actor: Unit) -> bool:
        self.sync_turn_scope(battle)
        return battle.unit_in_weather("紫炎的霞城", actor) and self.uses_this_turn == 0

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        patterns = self.patterns(battle, actor)
        if not patterns:
            return False, "范内没有完整空的口字形区域。"
        if payload and "cells" in payload:
            try:
                match_payload_pattern(payload, patterns)
            except (ActionError, TypeError, ValueError, KeyError):
                return False, "请选择完整空的n×n口字形区域。"
        return True, ""

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        self.selected_cells(battle, actor, payload or {})
        super().prepay_resources(battle, actor, payload)
        if battle.unit_in_weather("紫炎的霞城", actor):
            self.cooldown_remaining = 1

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor, viewer_preview=True))
        return {**result, "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def modify_skill_action_entry(self, battle: Battle, actor: Unit, skill: Skill, entry: dict[str, Any]) -> None:
        if skill is self and entry["preview"]["cells"] and actor.can_take_turn_actions(battle):
            entry["available"] = super().can_use(battle, actor, {})[0]

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        patterns = self.patterns(battle, actor, viewer_preview=True)
        routes = self._attack_routes(battle, actor)
        ranked = sorted(patterns, key=lambda cells: self._pattern_value(battle, actor, cells, routes), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in ranked[:4]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    @staticmethod
    def _attack_routes(battle: Battle, actor: Unit) -> list[tuple[Position, dict[Position, set[Position]], set[Position], float]]:
        routes = []
        allies = [unit for unit in battle.player_units(actor.player_id)
                  if present(unit) and not getattr(unit, "standable_terrain", False)]
        for enemy in battle.enemy_units(actor.player_id):
            if (not present(enemy) or enemy.has_flying or enemy.cannot_normal_move or enemy.cannot_move
                    or not battle.unit_can_be_selected(enemy, actor=actor)[0]):
                continue
            distance, attack_range = enemy.normal_move_distance(), enemy.targeting_range()
            threatened = [ally for ally in allies if _lethal_basic_attack(battle, enemy, ally)
                          and battle.distance_between_units(enemy, ally) <= distance + attack_range
                          and not battle.unit_target_in_range_and_line(enemy, ally, attack_range)]
            if not threatened:
                continue
            reachable = battle.reachable_positions(enemy, max_distance=distance, use_movement_cost=True)
            footprints = {cell: set(battle.unit_cells_at(enemy, cell)) for cell in reachable}
            for ally in threatened:
                targets = battle.unit_cells(ally)
                launch = {cell for cell, body in footprints.items()
                          if any(start.distance_to(target) <= attack_range and battle.cells_are_straight_aligned(start, target)
                                 for start in body for target in targets)}
                if launch:
                    routes.append((enemy.position, footprints, launch, 135.0 + 32.0 * ally.level))
        return routes

    @staticmethod
    def _blocked_routes(battle: Battle, cells: list[Position], routes: list[tuple[Position, dict[Position, set[Position]], set[Position], float]]) -> float:
        fence = set(cells)
        value = 0.0
        for start, footprints, launch, benefit in routes:
            allowed = {cell for cell, body in footprints.items() if body.isdisjoint(fence)}
            if len(allowed) == len(footprints):
                continue
            # If none of the firing positions can be reached even along the
            # unrestricted remaining adjacency graph, the fence really cuts the approach.
            frontier = [start]
            while frontier:
                current = frontier.pop()
                if current in launch:
                    break
                neighbors = set(battle.neighbors(current)) & allowed
                allowed.difference_update(neighbors)
                frontier.extend(neighbors)
            else:
                value += benefit
        return value

    def _pattern_value(self, battle: Battle, actor: Unit, cells: list[Position],
                       routes: list[tuple[Position, dict[Position, set[Position]], set[Position], float]]) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None
                   and battle.unit_can_be_selected(unit, actor=actor)[0]]
        if not enemies:
            return -100.0
        nearest = min(battle.unit_distance_to_cell(enemy, cell)
                      for enemy in enemies for cell in cells)
        owned = sum(unit.hero_code == YaichiWoodFence.hero_code
                    and unit.summoner_id == actor.unit_id and unit.alive
                    for unit in battle.all_units())
        return 34.0 + max(0.0, 5.0 - nearest) * 7.0 - owned * 1.5 + self._blocked_routes(battle, cells, routes)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            return self._pattern_value(battle, actor, self.selected_cells(battle, actor, payload), self._attack_routes(battle, actor))
        except (ActionError, TypeError, ValueError, KeyError):
            return -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for cell in self.selected_cells(battle, actor, payload):
            battle.summon_unit(YaichiWoodFence(actor.player_id), cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 召唤六五冢的木篱。", source=actor)


class YaichiClanTrait(ClanGuardTraitBase):
    def __init__(self) -> None:
        super().__init__("矢一六武冢", "周围11×11同族使魔上限+1，并可代受真正致命伤。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None)
        battle = ref() if callable(ref) else None
        return value + 1 if (stat_name == "mana" and owner is not None and owner.alive
                             and battle is not None and clan_neighbors(battle, owner)) else value

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        if present(self.owner):
            self.owner.clamp_mana()

    def on_unit_destroyed(self, battle: Battle, unit: Unit) -> None:
        if present(self.owner):
            self.owner.clamp_mana()
