"""MoveCandidateBuilder for the shared AI candidate pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Iterable, Optional, Protocol
from wujiang.tactical.engine.core import ActionError, Battle, Position, QueuedAction, Unit
from wujiang.tactical.prediction import forecasting_active, note, record_move_shortlist
from wujiang.tactical.heroes.ai_policy import AIReactionCandidateContext
from wujiang.tactical.heroes.ai_candidate_plan import DEFAULT_CANDIDATES
from wujiang.tactical.rooms.ai_targets import living_hostile_combatants
from wujiang.tactical.rooms.ai_formation_scoring import offensive_positioning_plan
from wujiang.tactical.rooms.ai_acceleration import ordered_move_candidates

if TYPE_CHECKING:
    from wujiang.tactical.rooms.ai import AICandidate, DifficultyProfile


@dataclass(frozen=True)
class NormalMoveShortlist:
    detailed: tuple[Position, ...]
    offense: Position | None
    retreat: Position | None


def normal_move_details(battle: Battle, actor: Unit, cells: list[Position],
                        offensive_values: dict[Position, float]) -> NormalMoveShortlist:
    origin = actor.position
    if origin is None or not cells:
        return NormalMoveShortlist(tuple(cells), None, None)
    threats = [(battle.unit_cells(enemy), enemy.normal_move_distance() + enemy.targeting_range())
               for enemy in living_hostile_combatants(battle, actor.player_id)
               if not enemy.is_stealthed()]

    def threat_at(cell: Position) -> tuple[int, int, int]:
        body = battle.unit_cells_at(actor, cell)
        distances = [(min(source.distance_to(target) for source in body for target in targets), reach)
                     for targets, reach in threats if targets]
        return (sum(distance <= reach for distance, reach in distances),
                min((distance - reach for distance, reach in distances), default=0),
                min((distance for distance, reach in distances), default=0))

    exposure = {cell: threat_at(cell) for cell in cells}

    def priority(cell: Position) -> tuple:
        count, margin, distance = exposure[cell]
        return (-offensive_values.get(cell, 0), count, distance, -margin,
                cell.distance_to(origin), cell.y, cell.x)

    ordered = sorted(cells, key=priority)
    offense = ordered[0] if offensive_values.get(ordered[0], 0) > 0 else None
    original_count, original_margin, _ = threat_at(origin)
    safe = [cell for cell in cells if threats and (exposure[cell][0] == 0
            or (exposure[cell][0], -exposure[cell][1]) < (original_count, -original_margin))]
    retreat = min(safe, default=None, key=lambda cell: (exposure[cell][0], -exposure[cell][1], priority(cell)))
    preferred = [cell for cell in (offense, retreat) if cell is not None]
    detailed = set(list(dict.fromkeys([*preferred, *ordered]))[:8])
    return NormalMoveShortlist(tuple(cell for cell in cells if cell in detailed), offense, retreat)


class MoveCandidateBuilderServices(Protocol):
    AICandidate: Any
    DifficultyProfile: Any
    FAST_AI_MOVE_LIMIT: Any
    blind_paid_move_score: Any
    distance_to_position: Any
    hero_style: Any
    judgment_stone_collision_move_score: Any
    payload_is_legal: Any
    preview_positions: Any
    score_move_destination: Any
    wyvern_move_score: Any
    zero_path_effect_score: Any

class MoveCandidateBuilder:
    """Own move candidates construction."""

    def __init__(self, services: MoveCandidateBuilderServices) -> None:
        self.services = services

    def fast_move_shortlist(self, battle: Battle, actor: Unit, cells: list[Position], role: str) -> list[Position]:
        """Keep a bounded set of destinations instead of scoring the whole board.

        Melee steps toward the nearest enemy, ranged heroes look for their
        preferred distance, and support hangs back. The rest of the reachable
        area is ignored.
        """
        if len(cells) <= self.services.FAST_AI_MOVE_LIMIT or actor.position is None:
            return cells
        enemies = living_hostile_combatants(battle, actor.player_id)
        if not enemies:
            return cells[:self.services.FAST_AI_MOVE_LIMIT]
        preferred, shapes, _ = offensive_positioning_plan(battle, actor)
        origin = actor.position
        target_cells = [target_cell for enemy in enemies for target_cell in battle.unit_cells(enemy)] if shapes else []

        def rank(cell: Position) -> tuple[float, int]:
            enemy_distance = min(self.services.distance_to_position(battle, enemy, cell) for enemy in enemies)
            step = cell.distance_to(origin)
            if role == "support":
                return (abs(enemy_distance - (preferred + 2)), step)
            if preferred <= 1:
                return (float(enemy_distance), step)
            return (abs(enemy_distance - preferred), step)

        shortlist = sorted(cells, key=rank)
        if preferred > 1 and target_cells:
            # Keep directional firing positions as well as the distance picks.
            # The full move scorer will compare these bounded candidates.
            def shape_rank(cell: Position) -> tuple[int, float, int]:
                hits = sum(any((target.x - cell.x, target.y - cell.y) in shape
                               for target in target_cells) for shape in shapes)
                return (-hits, rank(cell)[0], cell.distance_to(origin))

            shaped = sorted(cells, key=shape_rank)
            half = max(1, self.services.FAST_AI_MOVE_LIMIT // 2)
            shortlist = list(dict.fromkeys([*shortlist[:half], *shaped, *shortlist]))
        move_policy = getattr(actor, "ai_policy", None)
        focused = move_policy.focused_move_shortlist(battle, actor, cells) if move_policy is not None else None
        if focused is not None:
            return list(dict.fromkeys([*focused, *shortlist]))[:self.services.FAST_AI_MOVE_LIMIT]
        return shortlist[:self.services.FAST_AI_MOVE_LIMIT]


    @ordered_move_candidates
    def build_move_candidates(self,
        battle: Battle,
        actor: Unit,
        action: dict[str, Any],
        profile: DifficultyProfile,
    ) -> list[AICandidate]:
        move_policy = getattr(actor, "ai_policy", None)
        preview = action.get("preview") or {}
        selection = preview.get("selection") or {}
        mounted = battle.mounted_unit_for(actor) is not None
        transfers = None
        if mounted:
            boarding = getattr(move_policy, "mounted_move_destinations", None)
            if not callable(boarding) or selection.get("mode") != "move_path":
                return []
            transfers = boarding(battle, actor)
            if not transfers:
                return []
        cells = self.services.preview_positions(preview.get("cells"))
        if transfers is not None:
            cells = [cell for cell in cells if cell in transfers]
            if not cells:
                return []
        role = self.services.hero_style(actor)
        current_score = self.services.score_move_destination(battle, actor, actor.position, role, profile) if actor.position is not None else 0.0
        candidates: list[self.services.AICandidate] = []
        if selection.get("mode") == "pattern_cells":
            enemies = [unit for unit in battle.enemy_units(actor.player_id)
                       if unit.alive and not unit.banished and unit.position is not None
                       and not unit.is_stealthed()]
            for pattern in selection.get("patterns", []):
                if len(pattern) != 2:
                    continue
                source, destination = (Position(int(cell["x"]), int(cell["y"]))
                                       for cell in pattern)
                payload = {"type": "move", "unit_id": actor.unit_id,
                           "source_cell": [source.to_dict()],
                           "x": destination.x, "y": destination.y}
                before = min((source.distance_to(cell) for enemy in enemies
                              for cell in battle.unit_cells(enemy)), default=0)
                after = min((destination.distance_to(cell) for enemy in enemies
                             for cell in battle.unit_cells(enemy)), default=0)
                score = (before - after) * 12.0 - source.distance_to(destination) * 0.2
                candidates.append(self.services.AICandidate(
                    payload=payload, score=score,
                    summary=f"move-cell:{source.x},{source.y}->{destination.x},{destination.y}"))
            return sorted(candidates, key=lambda candidate: candidate.score, reverse=True)[:12]
        if move_policy is not None and not mounted:
            candidates.extend(move_policy.extra_normal_move_candidates(
                battle, actor, role, profile, self))
        if getattr(battle, "fast_ai_simulation", False):
            cells = self.fast_move_shortlist(battle, actor, cells, role)
        shortlist = getattr(move_policy, "normal_move_shortlist", None)
        screened = callable(shortlist) and not getattr(battle, "fast_ai_simulation", False)
        if screened:
            legal = [cell for cell in cells if self.services.payload_is_legal(
                battle, {"type": "move", "unit_id": actor.unit_id, "x": cell.x, "y": cell.y})]
            plan = shortlist(battle, actor, legal)
            cells = plan.detailed
            record_move_shortlist(actor, legal, cells, plan.offense, plan.retreat)
            note("ordinary_move_legal_destinations", len(legal))
            note("ordinary_move_detailed_destinations", len(cells))
        root = battle.units.get(battle.controlling_hero_id(actor)) if actor.is_clone else actor
        enemies_for_owner = living_hostile_combatants(battle, actor.player_id)
        owner_needs_range = bool(root is not None and root.position is not None
                                 and not root.cannot_attack and all(
                                     battle.distance_between_units(root, enemy) > root.targeting_range()
                                     for enemy in enemies_for_owner) and enemies_for_owner)
        has_clones = not actor.is_clone and any(
            unit.is_clone and battle.controlling_hero_id(unit) == actor.unit_id
            and unit.alive and unit.position is not None
            for unit in battle.player_units(actor.player_id))
        owner_distance = (min((battle.distance_between_units(actor, enemy)
                               for enemy in enemies_for_owner), default=0)
                          if owner_needs_range and has_clones else 0)
        for cell in cells:
            payload = {"type": "move", "unit_id": actor.unit_id, "x": cell.x, "y": cell.y}
            if not screened and not self.services.payload_is_legal(battle, payload):
                continue
            score = self.services.score_move_destination(battle, actor, cell, role, profile) - current_score - 1.0
            if owner_needs_range and actor.is_clone and root is not None and root.can_take_turn_actions(battle):
                score -= 18.0
            elif owner_needs_range and has_clones and actor.position is not None:
                after = min((self.services.distance_to_position(battle, enemy, cell)
                             for enemy in enemies_for_owner), default=0)
                score += max(0, owner_distance - after) * 12.0
            if move_policy is not None:
                score += move_policy.move_candidate_score_bonus(battle, actor, cell)
            try:
                if move_policy is not None:
                    score = move_policy.normal_move_candidate_score(
                        battle, actor, cell, profile, score, self.services)
                unit_scorer = getattr(actor, "ai_normal_move_candidate_score", None)
                if callable(unit_scorer) and score is not None:
                    score = unit_scorer(battle, cell, profile, score, self.services)
                if score is not None:
                    for component in actor.iter_components():
                        scorer = getattr(component, "ai_normal_move_candidate_score", None)
                        if callable(scorer):
                            score = scorer(battle, cell, profile, score, self.services)
                            if score is None:
                                break
            except ActionError:
                continue
            if score is None:
                continue
            candidates.append(self.services.AICandidate(payload=payload, score=score, summary=f"move:{cell.x},{cell.y}"))
        return candidates


    def direct_adjacent_path(self, start: Position, destination: Position) -> list[Position]:
        path: list[Position] = []
        current = start
        while current != destination:
            dx = 0 if current.x == destination.x else (1 if destination.x > current.x else -1)
            dy = 0 if current.y == destination.y else (1 if destination.y > current.y else -1)
            current = current.offset(dx, dy)
            path.append(current)
        return path


    def build_zero_crossing_move_candidates(self,
        battle: Battle,
        actor: Unit,
        role: str,
        profile: DifficultyProfile,
    ) -> list[AICandidate]:
        if actor.position is None:
            return []
        remaining = int(actor.remaining_normal_move_distance(battle))
        if remaining < 2:
            return []
        current_score = self.services.score_move_destination(battle, actor, actor.position, role, profile)
        candidates: list[self.services.AICandidate] = []
        for target in battle.enemy_units(actor.player_id):
            target_cells = set(battle.unit_cells(target))
            for ingress in target_cells:
                for exit_cell in battle.neighbors(ingress):
                    if exit_cell in target_cells:
                        continue
                    if not battle.can_place_unit(actor, exit_cell, ignore=actor, mover=actor):
                        continue
                    path = self.direct_adjacent_path(actor.position, ingress)
                    if len(path) + 1 > remaining:
                        continue
                    path.append(exit_cell)
                    while len(path) + 2 <= remaining:
                        path.extend([ingress, exit_cell])
                    payload = {
                        "type": "move",
                        "unit_id": actor.unit_id,
                        "x": exit_cell.x,
                        "y": exit_cell.y,
                        "path": [cell.to_dict() for cell in path],
                    }
                    if not self.services.payload_is_legal(battle, payload):
                        continue
                    crossing_events = battle.path_crossing_units(actor, [actor.position, *path])
                    score = self.services.score_move_destination(battle, actor, exit_cell, role, profile) - current_score - 1.0
                    score += self.services.zero_path_effect_score(battle, actor, [actor.position, *path])
                    candidates.append(
                        self.services.AICandidate(
                            payload=payload,
                            score=score,
                            summary=f"move:zero-crossings={len(crossing_events)}:{exit_cell.x},{exit_cell.y}",
                        )
                    )
        candidates.sort(key=lambda candidate: candidate.score, reverse=True)
        return candidates[:24]
