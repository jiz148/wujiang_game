"""R317: a route-selected magnetic hook and a snapshotted surround bonus."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, Skill, StatusEffect,
    TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    StatModifierStatus, match_payload_pattern, pattern_selection_preview,
    positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS
from wujiang.tactical.heroes.special_force_energy import energy_of, spend_energy


def _present(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


def _step_is_adjacent_to_actor(battle: Battle, actor: Unit, cell: Position) -> bool:
    return any(max(abs(cell.x - body.x), abs(cell.y - body.y)) <= 1
               for body in battle.unit_cells(actor))


class CrocodileHookSkill(Skill):
    pulls_mount = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("crocodile_hook", "电磁弯钩",
                         "每本人轮最多2次，耗1新能源；选最多转一次方向的6格轨迹，破魔命中第一个单位并沿轨迹拉到周围。",
                         max_uses_per_turn=2, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        routes: dict[tuple[tuple[int, int], ...], list[Position]] = {}
        for start in battle.unit_cells(actor):
            for dx, dy in ALL_DIRECTIONS:
                for bend_at in range(1, 7):
                    first = [(dx, dy)] if bend_at == 6 else [direction for direction in ALL_DIRECTIONS
                                                              if direction != (dx, dy)
                                                              and direction != (-dx, -dy)]
                    for ndx, ndy in first:
                        cells: list[Position] = []
                        for step in range(1, 7):
                            if step <= bend_at:
                                cell = start.offset(dx * step, dy * step)
                            else:
                                cell = start.offset(dx * bend_at + ndx * (step - bend_at),
                                                    dy * bend_at + ndy * (step - bend_at))
                            if not battle.in_bounds(cell) or cell in battle.unit_cells(actor) or cell in cells:
                                break
                            cells.append(cell)
                        if cells:
                            routes[tuple((cell.x, cell.y) for cell in cells)] = cells
        return list(routes.values())

    def route(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_hook_cells")
        if declared:
            return declared
        return match_payload_pattern(payload, self.patterns(battle, actor), require_order=True)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_hook_cells": positions_to_dict(self.route(battle, actor, payload))}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def first_hit(self, battle: Battle, actor: Unit, cells: list[Position]) -> tuple[Unit, int] | None:
        for index, cell in enumerate(cells):
            if (cell.x, cell.y) in battle.blocked_cells:
                break
            for occupant in battle.units_at(cell):
                unit = battle.mount_or_self(occupant)
                if unit is not battle.mount_or_self(actor) and _present(unit):
                    return unit, index
        return None

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if energy_of(actor) < 1:
            return False, "电磁弯钩需要1个新能源计数点。"
        if payload and payload.get("cells"):
            try:
                self.route(battle, actor, payload)
            except (ActionError, TypeError, ValueError):
                return False, "电磁弯钩轨迹必须合法且最多转向一次。"
        return (True, "") if self.patterns(battle, actor) else (False, "没有合法的弯钩轨迹。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        routes = self.patterns(battle, actor)
        preview = pattern_selection_preview(routes, ordered=True)
        targets = {hit[0].unit_id for route in routes if (hit := self.first_hit(battle, actor, route))}
        preview.update({"target_unit_ids": sorted(targets), "secondary_cells": [],
                        "requires_target": True})
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        route = self.route(battle, actor, payload)
        hit = self.first_hit(battle, actor, route)
        return [cell for cell in route if hit and cell in battle.unit_cells(hit[0])]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        hit = self.first_hit(battle, actor, self.route(battle, actor, payload))
        return [hit[0]] if hit else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if energy_of(actor) < 1:
            return []
        best: dict[str, tuple[int, list[Position]]] = {}
        for route in self.patterns(battle, actor):
            hit = self.first_hit(battle, actor, route)
            if hit is None or hit[0].player_id == actor.player_id:
                continue
            target, index = hit
            if target.unit_id not in best or index > best[target.unit_id][0]:
                best[target.unit_id] = index, route
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(route)} for _, route in best.values()]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            route = self.route(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        hit = self.first_hit(battle, actor, route)
        if hit is None or hit[0].player_id == actor.player_id or hit[0].magic_immunity:
            return -1000.0
        target, index = hit
        if target.position is None or index == 0:
            return -1000.0
        first_destination = target.position.offset(route[index - 1].x - route[index].x,
                                                    route[index - 1].y - route[index].y)
        can_pull = battle.can_place_unit(target, first_destination, ignore=target)
        return 42.0 + index * 5.0 + min(target.stat("attack"), 5) * 4.0 if can_pull else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        route = self.route(battle, actor, payload)
        if not spend_energy(actor, 1):
            raise ActionError("电磁弯钩没有足够新能源。")
        hit = self.first_hit(battle, actor, route)
        if hit is None:
            battle.log_public_event(f"{actor.name} 的电磁弯钩没有击中单位。", source=actor)
            return
        target, index = hit
        check = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                       is_hostile=target.player_id != actor.player_id,
                                       ignore_shield=True, tags={"skill", self.code})
        if check.cancelled or getattr(target, "is_terrain", False):
            battle.log_public_event(check.reason or f"{target.name} 不能被拉动。", source=actor, target=target)
            return
        moved = 0
        for previous in range(index - 1, -1, -1):
            if target.position is None or _step_is_adjacent_to_actor(battle, actor, route[previous + 1]):
                break
            dx = route[previous].x - route[previous + 1].x
            dy = route[previous].y - route[previous + 1].y
            destination = target.position.offset(dx, dy)
            if not battle.can_place_unit(target, destination, ignore=target):
                break
            try:
                result = battle.move_unit(target, destination, via_skill=True, forced=True,
                                          max_distance=1, exact_distance=1,
                                          tags={self.code, "forced_pull"})
            except ActionError:
                break
            if result.cancelled:
                break
            moved += 1
            if _step_is_adjacent_to_actor(battle, actor, route[previous]):
                break
        battle.log_public_event(f"{actor.name} 的电磁弯钩命中 {target.name} 并沿轨迹拉动{moved}格。",
                                source=actor, target=target)


class CrocodileCurrentAttack(StatusEffect):
    def __init__(self, amount: int) -> None:
        super().__init__("矢量连攻", f"本轮普通攻击次数+{amount}。",
                         duration=1, tick_scope="owner_turn_end")
        self.amount = amount

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + self.amount


class CrocodileVectorRiseSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("crocodile_vector_rise", "矢量提升",
                         "每本人轮一次，耗1新能源；本轮普攻次数和至下个本人轮结束前的守，均+施放时周围敌人数。",
                         max_uses_per_turn=1, target_mode="self")

    def nearby_enemies(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if unit.player_id != actor.player_id
                and _present(unit) and battle.distance_between_units(actor, unit) <= 1]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if energy_of(actor) >= 1 else (False, "矢量提升需要1个新能源计数点。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}] if energy_of(actor) else []

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        count = len(self.nearby_enemies(battle, actor))
        return (count * (27.0 + 18.0 * max(0, actor.attack_actions_per_turn() - actor.attacks_used))
                - 22.0) if count else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not spend_energy(actor, 1):
            raise ActionError("矢量提升没有足够新能源。")
        count = len(self.nearby_enemies(battle, actor))
        if count:
            actor.add_status(CrocodileCurrentAttack(count), source=actor)
            actor.add_status(StatModifierStatus("矢量防御", defense_delta=count, duration=2,
                                                description=f"守+{count}，至下个本人回合结束。"), source=actor)
        battle.log_public_event(f"{actor.name} 的矢量提升按周围{count}名敌人强化攻次与守。", source=actor)


class CrocodilePiercingLifestealTrait(Trait):
    def __init__(self) -> None:
        super().__init__("鳄鱼破魔吸血", "普攻破魔；造成实际血量伤害后自身血+1/4。")

    def _own_attack(self, source: Unit | None, is_skill: bool, tags: set[str]) -> bool:
        return self.owner is source and not is_skill and "attack" in tags

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self._own_attack(ctx.actor, ctx.is_skill, ctx.tags):
            ctx.ignore_shield = True

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self._own_attack(ctx.source, ctx.is_skill, ctx.tags):
            ctx.ignore_shield = True

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self._own_attack(ctx.source, ctx.is_skill, ctx.tags) and not ctx.cancelled and ctx.actual_damage > 0:
            battle.heal(HealContext(source=self.owner, target=self.owner, amount=0.25,
                                    action_name="鳄鱼破魔吸血", effect_source=self))
