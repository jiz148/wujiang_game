"""R274 confirmed Satan exchange and per-recipient basic-attack recovery."""

from __future__ import annotations

from typing import Any

from heapq import heappop, heappush
from itertools import count

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, HealContext, MoveContext, Position, QueuedAction, Skill, Trait, Unit
from wujiang.tactical.heroes.common import (
    InvincibleUntilActionStatus, StatModifierStatus, match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.directional_attack_area import queue_repeated_basic_attacks


class HupaSatanExchange(StatModifierStatus):
    def __init__(self, attack_delta: float, defense_delta: float) -> None:
        super().__init__("撒旦攻守交换", attack_delta=attack_delta, defense_delta=defense_delta,
                         description="施放时的有效攻守互换，直到再次交换。")


class HupaGiantStealth(InvincibleUntilActionStatus):
    requires_damage_choice = True

    def __init__(self) -> None:
        super().__init__(duration=2, tick_scope="owner_turn_end")
        self.description = "隐身两轮；解除时对当时身体外邻敌军先行爆发。"


def _resolve_giant_burst(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("hupa_burst_target_id") or ""))
    if (target is None or not target.alive or target.banished or target.position is None
            or not set(battle.unit_cells(target)).intersection(queued.target_cells)):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target,
        attack_power=float(queued.payload["hupa_burst_power"]),
        is_skill=True, half_ignore_shield=True,
        action_name="巨神邪力现身爆发", tags={"skill", "hupa_giant_evil"},
    ))


class HupaGiantBurst(Trait):
    """Choose one nearby enemy's attack at the exact stealth-break instant."""

    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("胡帕现身爆发", "巨神邪力隐身解除时，先于原动作对外邻敌军逐目标半破魔伤害。")

    def on_owned_status_removed(self, battle: Battle, status: HupaGiantStealth) -> None:
        actor = self.owner
        if (not isinstance(status, HupaGiantStealth) or actor is None
                or not actor.alive or actor.banished or actor.position is None):
            return
        body = set(battle.unit_cells(actor))
        ring = {cell for origin in body for cell in battle.neighbors(origin)
                if cell not in body}
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished and unit.position is not None
                   and set(battle.unit_cells(unit)).intersection(ring)]
        if not enemies:
            return
        selected_id = battle.optional_position_choice(
            actor, [unit.unit_id for unit in enemies],
            action_name="巨神邪力：选择一名周围敌军作为爆发攻值",
            kind="required_unit_selection",
            choice_context={"hupa_burst_source": actor.unit_id},
        )
        selected = next((unit for unit in enemies if unit.unit_id == selected_id), None)
        if selected is None:
            return
        power = selected.stat("attack")
        for target in enemies:
            queued = battle.build_skill_effect_action(
                actor=actor, display_name="巨神邪力现身爆发",
                effect_code="hupa_giant_burst", effect_resolver=_resolve_giant_burst,
                target_units=[target], target_cells=list(set(battle.unit_cells(target)) & ring),
                payload={"hupa_burst_target_id": target.unit_id,
                         "hupa_burst_power": power,
                         "origin_action_type": "skill"},
            )
            battle.queue_before_declared_action(queued)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if ((prompt.get("choice_context") or {}).get("hupa_burst_source") != actor.unit_id
                or actor is not self.owner):
            return None
        target = battle.units.get(choice)
        return target.stat("attack") * 100.0 if target is not None else -1000.0


class HupaGiantEvil(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hupa_giant_evil", "巨神的邪力",
                         "费1魔；隐身两轮、两轮内速+1；解除隐身瞬间先于原动作，"
                         "以任选周围敌军当前攻值对周围敌军逐目标造成半破魔伤害。",
                         mana_cost=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (False, "隐身中不能重新开启巨神邪力。") if actor.is_stealthed() else (True, "")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None and not unit.banished]
        if not enemies:
            return -1000.0
        near = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        return 24.0 + max(0, 4 - near) * 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(HupaGiantStealth(), source=actor)
        actor.add_status(StatModifierStatus("巨神邪力加速", speed_delta=1,
                                           duration=2, tick_scope="owner_turn_end"), source=actor)
        battle.log_public_event(f"{actor.name} 发动巨神邪力，隐身并加速。", source=actor)


class HupaSatanSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hupa_satan", "撒旦", "每本人轮一次且只能在轮初使用；交换当前有效攻守，直至再次交换。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.moved_this_turn or actor.attacks_used:
            return False, "撒旦只能在本人回合开始时使用。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        current_attack, current_defense = actor.stat("attack"), actor.stat("defense")
        if current_defense <= current_attack:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished and unit.position is not None]
        if not enemies:
            return -1000.0
        nearest = min(battle.distance_between_units(actor, unit) for unit in enemies)
        if nearest > actor.targeting_range() + actor.normal_move_distance():
            return -1000.0
        gain = max((battle.damage_rule.calculate_damage(current_defense, enemy.stat("defense"))
                    - battle.damage_rule.calculate_damage(current_attack, enemy.stat("defense"))
                    for enemy in enemies
                    if battle.distance_between_units(actor, enemy)
                    <= actor.targeting_range() + actor.normal_move_distance()), default=0.0)
        if gain <= 0:
            return -1000.0
        # Only the turn's opening may swap. Reserve that window before other
        # profitable skills if the higher attack can be used this turn.
        return (120.0 if nearest <= actor.targeting_range() else 82.0) + min(30.0, gain * 18.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        effective_attack, effective_defense = actor.stat("attack"), actor.stat("defense")
        previous = next((status for status in actor.statuses
                         if isinstance(status, HupaSatanExchange)), None)
        if previous is not None:
            actor.remove_status(previous, battle)
        base_attack, base_defense = actor.stat("attack"), actor.stat("defense")
        actor.add_status(HupaSatanExchange(effective_defense - base_attack,
                                           effective_attack - base_defense), source=actor)
        battle.log_public_event(f"{actor.name} 使用撒旦，当前有效攻守变为"
                                f"{actor.stat('attack'):g}/{actor.stat('defense'):g}。", source=actor)


class HupaAttackRecovery(Trait):
    """Count unique real recipients of each completed basic-attack segment."""

    def __init__(self) -> None:
        super().__init__("胡帕攻击回复", "普攻每实际伤到一名不同单位，魔+1、血+0.25；同一单位多格只计一次。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        if actor is not self.owner or not actor.alive or missed:
            return
        recipients = {context.target.unit_id for context in damage_contexts
                      if context.source is actor and not context.cancelled
                      and (context.actual_damage > 0 or context.destroyed_as_clone)}
        if not recipients:
            return
        gained_mana = actor.gain_mana(len(recipients))
        battle.heal(HealContext(source=actor, target=actor, amount=0.25 * len(recipients),
                                action_name="胡帕攻击回血"))
        battle.log_public_event(f"{actor.name} 普攻击中{len(recipients)}个单位，魔+{gained_mana:g}。",
                                source=actor)


class HupaCellMovement(Trait):
    """Four stable body cells each own one normal move in the owner's turn."""

    alternate_normal_move = True

    def __init__(self) -> None:
        super().__init__("胡帕分格移动", "四格属于同一武将、共享血魔；每格每本人回合可各自普通移动一次。")
        self.cell_offsets: dict[int, tuple[int, int]] = {}
        self.used_cells: set[int] = set()

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.used_cells.clear()

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        return max(value, 4)

    def _ensure_cells(self, actor: Unit) -> None:
        if not self.cell_offsets:
            self.cell_offsets = {index: offset for index, offset in
                                 enumerate(actor.footprint_offsets)}

    def _absolute_cells(self, actor: Unit) -> dict[int, Position]:
        self._ensure_cells(actor)
        return {index: actor.position.offset(*offset)
                for index, offset in self.cell_offsets.items()}

    @staticmethod
    def _cell_step_allowed(battle: Battle, actor: Unit,
                           start: Position, end: Position,
                           *, reveal_hidden: bool) -> bool:
        if not battle.in_bounds(end) or (end.x, end.y) in battle.blocked_cells:
            return False
        if any(battle.blocks_position_for(other, mover=actor)
               for other in battle.units_at(end, ignore=actor)
               if reveal_hidden or other.player_id == actor.player_id or not other.is_stealthed()):
            return False
        original = list(actor.footprint_offsets)
        try:
            actor.set_footprint_offsets([(0, 0)])
            return battle.terrain_step_allowed(actor, start, end)
        finally:
            actor.set_footprint_offsets(original)

    def _route(self, battle: Battle, actor: Unit, source: Position,
               destination: Position, *, reveal_hidden: bool) -> list[Position] | None:
        if source == destination:
            return None
        max_cost = actor.normal_move_distance()
        distances = {source: 0}
        prior: dict[Position, Position] = {}
        serial = count()
        heap = [(0, next(serial), source)]
        while heap:
            spent, _, position = heappop(heap)
            if position == destination:
                route = [position]
                while position != source:
                    position = prior[position]
                    route.append(position)
                return list(reversed(route))
            if spent != distances[position]:
                continue
            for neighbor in battle.neighbors(position):
                if not self._cell_step_allowed(battle, actor, position, neighbor,
                                               reveal_hidden=reveal_hidden):
                    continue
                new_cost = spent + battle.normal_movement_step_cost(actor, position, neighbor)
                if new_cost > max_cost or new_cost >= distances.get(neighbor, 10**9):
                    continue
                distances[neighbor] = new_cost
                prior[neighbor] = position
                heappush(heap, (new_cost, next(serial), neighbor))
        return None

    def _reachable_destinations(self, battle: Battle, actor: Unit, source: Position,
                                *, reveal_hidden: bool) -> set[Position]:
        distances = {source: 0}
        serial = count()
        heap = [(0, next(serial), source)]
        max_cost = actor.normal_move_distance()
        while heap:
            spent, _, position = heappop(heap)
            if spent != distances[position]:
                continue
            for neighbor in battle.neighbors(position):
                if not self._cell_step_allowed(battle, actor, position, neighbor,
                                               reveal_hidden=reveal_hidden):
                    continue
                new_cost = spent + battle.normal_movement_step_cost(actor, position, neighbor)
                if new_cost > max_cost or new_cost >= distances.get(neighbor, 10**9):
                    continue
                distances[neighbor] = new_cost
                heappush(heap, (new_cost, next(serial), neighbor))
        return set(distances) - {source}

    def _destination_allowed(self, battle: Battle, actor: Unit, cell_id: int,
                             destination: Position, *, reveal_hidden: bool) -> bool:
        occupied_by_body = {cell for index, cell in self._absolute_cells(actor).items()
                            if index != cell_id}
        if destination in occupied_by_body:
            return False
        future = [destination, *occupied_by_body]
        anchor = min(future, key=lambda cell: (cell.y, cell.x))
        original_position = actor.position
        original_offsets = list(actor.footprint_offsets)
        try:
            actor.position = anchor
            actor.set_footprint_offsets((cell.x - anchor.x,
                                         cell.y - anchor.y) for cell in future)
            return battle.can_place_unit(actor, anchor, ignore=actor,
                                         mover=actor, allow_stealth_overlap=not reveal_hidden)
        finally:
            actor.position = original_position
            actor.set_footprint_offsets(original_offsets)

    def normal_move_patterns(self, battle: Battle, actor: Unit,
                             *, reveal_hidden: bool = False) -> list[tuple[Position, Position]] | None:
        if actor is not self.owner or actor.position is None:
            return None
        if actor.normal_move_actions_used >= 4:
            return []
        patterns = []
        for cell_id, source in self._absolute_cells(actor).items():
            if cell_id in self.used_cells:
                continue
            for destination in sorted(self._reachable_destinations(
                    battle, actor, source, reveal_hidden=reveal_hidden),
                    key=lambda cell: (cell.y, cell.x)):
                if self._destination_allowed(battle, actor, cell_id, destination,
                                             reveal_hidden=reveal_hidden):
                    patterns.append((source, destination))
        return patterns

    def normal_move_pattern_allowed(self, battle: Battle, actor: Unit,
                                    source: Position, destination: Position) -> bool:
        if actor is not self.owner or actor.position is None:
            return False
        cell_id = next((index for index, cell in self._absolute_cells(actor).items()
                        if cell == source), None)
        return bool(cell_id is not None and cell_id not in self.used_cells
                    and actor.normal_move_actions_used < 4
                    and self._destination_allowed(battle, actor, cell_id, destination,
                                                  reveal_hidden=True)
                    and self._route(battle, actor, source, destination,
                                    reveal_hidden=True))

    def execute_normal_move_pattern(self, battle: Battle, actor: Unit,
                                    source: Position, destination: Position) -> bool:
        if actor is not self.owner:
            return False
        if actor.cannot_move or actor.cannot_normal_move:
            raise ActionError("胡帕当前不能进行普通移动。")
        cells = self._absolute_cells(actor)
        cell_id = next((index for index, cell in cells.items() if cell == source), None)
        if not self.normal_move_pattern_allowed(battle, actor, source, destination):
            raise ActionError("该身体格当前不能移动到所选落点。")
        route = self._route(battle, actor, source, destination, reveal_hidden=True)
        if route is None:
            raise ActionError("分格移动路线已经不可用。")
        context = MoveContext(unit=actor, start=source, end=destination,
                              path=route, via_skill=False, forced=False,
                              tags={"individual_body_cell"})
        previous_payment = getattr(actor, "_paying_skill_cost", False)
        actor._paying_skill_cost = True
        try:
            for component in list(actor.iter_components()):
                component.on_before_normal_move(battle, context)
        finally:
            if previous_payment:
                actor._paying_skill_cost = previous_payment
            else:
                actor.__dict__.pop("_paying_skill_cost", None)
        for component in list(actor.iter_components()):
            component.on_before_move(battle, context)
        if context.cancelled and any(component.prevents_move_cancellation(battle, context)
                                     for component in actor.iter_components()):
            context.cancelled = False
            context.reason = ""
        self.used_cells.add(cell_id)
        actor.normal_move_actions_used += 1
        actor.move_used = True
        if context.cancelled:
            battle.log_public_event(context.reason or f"{actor.name} 的分格移动失败。", source=actor)
            return True
        future = {index: destination if index == cell_id else cell
                  for index, cell in cells.items()}
        anchor = min(future.values(), key=lambda cell: (cell.y, cell.x))
        actor.position = anchor
        if hasattr(actor, "_resolution_actual_position"):
            actor._resolution_actual_position = anchor
        self.cell_offsets = {index: (cell.x - anchor.x, cell.y - anchor.y)
                             for index, cell in future.items()}
        actor.set_footprint_offsets(self.cell_offsets.values())
        actor.moved_this_turn = True
        actor.normal_move_steps_used += len(route) - 1
        battle.log_public_event(f"{actor.name} 的一格身体移至({destination.x},{destination.y})。", source=actor)
        for effect in list(battle.field_effects):
            effect.on_unit_moved(battle, context)
        for unit in battle.all_units():
            for component in list(unit.iter_components()):
                component.on_unit_moved(battle, context)
        battle.enforce_sandstorm_stealth_rules()
        battle.cleanup_dead_units()
        return True


class HupaSatanCannon(Skill):
    """Choose a whole 2×5 area and chain each repeated basic-attack strike."""

    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("hupa_satan_cannon", "撒旦加农炮",
                         "每本人回合一次；选一片2×5，按其中连续被占格数，对整片区域逐次普攻。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        body = set(battle.unit_cells(actor))
        reachable = {cell for origin in body for cell in battle.neighbors(origin)
                     if cell not in body}
        patterns: list[list[Position]] = []
        for width, height in ((2, 5), (5, 2)):
            for y in range(battle.height - height + 1):
                for x in range(battle.width - width + 1):
                    area = [Position(x + dx, y + dy)
                            for dy in range(height) for dx in range(width)]
                    if not body.intersection(area) and reachable.intersection(area):
                        patterns.append(area)
        return patterns

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_cannon_cells")
        if declared:
            return declared
        patterns = self.patterns(battle, actor)
        choices = [[area[0], area[-1]] for area in patterns]
        selected = match_payload_pattern(payload, choices)
        return next(area for area, choice in zip(patterns, choices)
                    if set(selected) == set(choice))

    @staticmethod
    def connected_occupied_count(battle: Battle, cells: list[Position]) -> int:
        occupied = {cell for cell in cells if battle.is_occupied(cell)}
        largest = 0
        while occupied:
            seed = occupied.pop()
            frontier = [seed]
            count = 1
            while frontier:
                origin = frontier.pop()
                for neighbor in (origin.offset(1, 0), origin.offset(-1, 0),
                                 origin.offset(0, 1), origin.offset(0, -1)):
                    if neighbor in occupied:
                        occupied.remove(neighbor)
                        frontier.append(neighbor)
                        count += 1
            largest = max(largest, count)
        return largest

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.cannot_attack:
            return False, "当前不能普攻，因此不能使用加农炮。"
        if payload and (payload.get("cells") or payload.get("declared_cannon_cells")):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return (True, "") if self.patterns(battle, actor) else (False, "没有可选的2×5区域。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        choices = [[area[0], area[-1]] for area in patterns]
        result = pattern_selection_preview(choices)
        result.update({"target_unit_ids": [], "requires_target": True,
                       "secondary_cells": [],
                       "pattern_destinations": [
                           {"pattern": positions_to_dict(choice),
                            "destination_cells": positions_to_dict(area)}
                           for choice, area in zip(choices, patterns)]})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_cannon_cells": positions_to_dict(self.chosen_cells(battle, actor, payload))}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        count = self.connected_occupied_count(battle, cells)
        if not count:
            battle.log_public_event(f"{actor.name} 的加农炮选区没有连续被占格。", source=actor)
            return
        queue_repeated_basic_attacks(battle, actor, cells=cells, count=count,
                                     name=self.name, code=self.code)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict([area[0], area[-1]])}
                for area in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        count = self.connected_occupied_count(battle, cells)
        if not count:
            return -1000.0
        value = -25.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
            impact = min(target.current_hp, damage * max(0, count - target.total_shields())) * 100.0
            impact += min(count, target.total_shields()) * 9.0
            value += impact if target.player_id != actor.player_id else -impact * 1.5
        return value if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0
