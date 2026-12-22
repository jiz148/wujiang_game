"""R309 捕食者。鳄鱼: a four-cell hunter with a live proximity boundary."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, HealContext, MoveContext,
    Position, QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


def _ring(battle: Battle, actor: Unit) -> list[Position]:
    body = set(battle.unit_cells(actor))
    return sorted({cell for origin in body for cell in battle.neighbors(origin)
                   if cell not in body}, key=lambda cell: (cell.y, cell.x))


class CrocodilePresenceMarker(StatusEffect):
    """Recipient-side preview and movement rule for one crocodile's live aura."""

    checks_each_move_step = True

    def __init__(self, source_id: str) -> None:
        super().__init__("巨鳄近身边界", "近身敌人回避时不位移。仅在「巨鳄之怒」期间，周围单位不能移出范围。")
        self.source_id = source_id

    @property
    def public_status_description(self) -> str:
        owner = self.owner
        battle_ref = getattr(owner, "_battle_ref", None)
        battle = battle_ref() if battle_ref is not None else None
        if battle is None or not _present(owner) or owner.unit_id == self.source_id:
            return ""
        limits = []
        if self.evasion_stays_in_place(battle, owner):
            limits.append("仍可使用回避，但不会位移。")
        if self.rage_boundary(battle) and self.inside(battle, owner.position):
            limits.append("「巨鳄之怒」期间不能移出鳄鱼周围。")
        return "".join(limits)

    @property
    def hidden(self) -> bool:
        return not self.public_status_description

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        return {**super().to_public_dict(battle), "description": self.public_status_description}

    def source(self, battle: Battle) -> Unit | None:
        source = battle.units.get(self.source_id)
        return source if _present(source) else None

    def inside(self, battle: Battle, position: Position) -> bool:
        source = self.source(battle)
        owner = self.owner
        return bool(source is not None and owner is not None and any(
            max(abs(cell.x - source_cell.x), abs(cell.y - source_cell.y)) <= 1
            for cell in battle.unit_cells_at(owner, position)
            for source_cell in battle.unit_cells(source)))

    def rage_boundary(self, battle: Battle) -> bool:
        source = self.source(battle)
        return bool(source is not None and source.has_status("巨鳄之怒"))

    def evasion_stays_in_place(self, battle: Battle, actor: Unit) -> bool:
        source = self.source(battle)
        return bool(source is not None and actor is self.owner and actor.player_id != source.player_id
                    and not source.innate_traits_suppressed() and actor.position is not None
                    and self.inside(battle, actor.position))

    def normal_move_destination_allowed(self, battle: Battle, actor: Unit,
                                        destination: Position) -> bool:
        return not (actor is self.owner and self.rage_boundary(battle) and actor.position is not None
                    and self.inside(battle, actor.position) and not self.inside(battle, destination))

    def normal_move_path_allowed(self, battle: Battle, actor: Unit,
                                 path: list[Position]) -> bool:
        return not (actor is self.owner and self.rage_boundary(battle) and any(
            self.inside(battle, start) and not self.inside(battle, end)
            for start, end in zip(path, path[1:])))

    def blocks_skill_payload(self, battle: Battle, actor: Unit, skill: Skill,
                             payload: dict[str, Any] | None) -> tuple[bool, str]:
        if (actor is not self.owner or not self.rage_boundary(battle) or actor.position is None
                or not self.inside(battle, actor.position) or not skill.is_displacement_skill or not payload):
            return False, ""
        try:
            destination = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError):
            return False, ""
        return ((True, "巨鳄之怒阻止位移出巨鳄周围。")
                if not self.inside(battle, destination) else (False, ""))

    def ai_requires_skill_candidate_legality(self, battle: Battle, actor: Unit, skill: Skill) -> bool:
        return actor is self.owner and self.rage_boundary(battle) and skill.is_displacement_skill

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is not self.owner or ctx.cancelled:
            return
        if self.evasion_stays_in_place(battle, ctx.unit) and "evasion" in ctx.tags:
            ctx.cancelled = True
            ctx.reason = "巨鳄近身压制令回避不发生位移。"
            return
        if self.rage_boundary(battle) and any(
            self.inside(battle, start) and not self.inside(battle, end)
            for start, end in zip(ctx.path, ctx.path[1:])):
            ctx.cancelled = True
            ctx.reason = "巨鳄之怒阻止位移出巨鳄周围。"


class CrocodilePresence(BattleFieldEffect):
    # Tracks later entrants for the innate trait, without announcing a field spell.
    hidden = True

    def __init__(self, source_id: str) -> None:
        super().__init__("巨鳄近身", "动态限制巨鳄之怒边界，并令近身敌人的回避没有位移。")
        self.source_unit_id = source_id

    def on_unit_entered(self, battle: Battle, unit: Unit) -> None:
        if not any(isinstance(status, CrocodilePresenceMarker)
                   and status.source_id == self.source_unit_id for status in unit.statuses):
            unit.add_status(CrocodilePresenceMarker(self.source_unit_id))


class CrocodilePresenceTrait(Trait):
    def __init__(self) -> None:
        super().__init__("巨鳄近身", "敌人在巨鳄周围使用回避没有位移；巨鳄之怒时周围单位不能位移出界。")
        self.field: CrocodilePresence | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = CrocodilePresence(self.owner.unit_id)
        battle.add_field_effect(self.field, source=self.owner)
        for unit in battle.all_units():
            self.field.on_unit_entered(battle, unit)

    def on_restored_by_apocalypse(self, battle: Battle) -> None:
        self.on_enter_battle(battle)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.field in battle.field_effects:
            battle.remove_field_effect(self.field)
        if self.owner is not None:
            for unit in [*battle.all_units(), *battle.destroyed_units]:
                for status in list(unit.statuses):
                    if isinstance(status, CrocodilePresenceMarker) and status.source_id == self.owner.unit_id:
                        unit.remove_status(status, battle)
        self.field = None


class CrocodileSolitarySpeed(StatusEffect):
    def __init__(self) -> None:
        super().__init__("巨鳄独行加速", "本轮速度变为两倍。", duration=1,
                         tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return (value * 2 if stat_name == "speed" and self.owner is not None
                and not self.owner.innate_traits_suppressed() else value)


class CrocodileSolitaryTrait(Trait):
    def __init__(self) -> None:
        super().__init__("捕食者独行", "本人轮初7×7内无非友军则本轮速×2。")

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if not _present(owner) or owner.innate_traits_suppressed():
            return
        if any(_present(other) and other.player_id != owner.player_id
               and battle.distance_between_units(owner, other) <= 3
               for other in battle.all_units()):
            return
        if owner.has_status("巨鳄独行加速"):
            return
        owner.add_status(CrocodileSolitarySpeed(), source=owner)


class CrocodileSweep(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("crocodile_sweep", "狂挥", "费2魔；每本人轮一次，攻击身体外邻一周。",
                         mana_cost=2, max_uses_per_turn=1, target_mode="self")

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return battle.payload_positions(payload, "declared_sweep_cells") or _ring(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(self.get_target_cells_for_payload(battle, actor, payload))
                if unit is not actor and unit.player_id != actor.player_id]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_sweep_cells": positions_to_dict(_ring(battle, actor))}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = _ring(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells)
                                    if unit.player_id != actor.player_id and not unit.is_stealthed()],
                "secondary_cells": [], "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if _present(target):
                battle.resolve_damage(DamageContext(source=actor, target=target,
                    attack_power=actor.stat("attack"), is_skill=True,
                    action_name=self.name, tags={"skill", self.code}))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return sum(38.0 + 60.0 * min(target.current_hp, battle.damage_rule.calculate_damage(
            actor.stat("attack"), target.stat("defense")))
            for target in self.get_target_units_for_payload(battle, actor, payload)
            if not target.magic_immunity) - 18.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class CrocodileRageStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("巨鳄之怒", "2本人轮内造成实际伤害等量回血，周围单位不能位移出外邻范围。",
                         duration=2, tick_scope="owner_turn_end")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if owner is None or not _present(owner) or ctx.source is not owner or ctx.actual_damage <= 0:
            return
        battle.heal(HealContext(source=owner, target=owner, amount=ctx.actual_damage,
                                action_name=self.name, tags={"skill"}))


class CrocodileRage(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("crocodile_rage", "巨鳄之怒", "每2本人轮一次；2轮内伤害等量回血，周围单位不得位移出界。",
                         cooldown_turns=2, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = _ring(battle, actor)
        return {"cells": positions_to_dict(cells), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for old in list(actor.statuses):
            if isinstance(old, CrocodileRageStatus):
                actor.remove_status(old, battle)
        actor.add_status(CrocodileRageStatus(), source=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.has_status("巨鳄之怒"):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if _present(unit) and battle.distance_between_units(actor, unit) <= 2]
        return 19.0 + len(enemies) * 17.0 + (35.0 if actor.current_hp < actor.max_health / 2 else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class CrocodileHookPrey(Skill):
    pulls_mount = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("crocodile_hook_prey", "夺命勾爪", "每2本人轮一次；直线7格破魔拉最近目标，并造成其当前血量一半的伤害。",
                         cooldown_turns=2, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        body = set(battle.unit_cells(actor))
        routes: dict[tuple[tuple[int, int], ...], list[Position]] = {}
        for start in body:
            for dx, dy in ALL_DIRECTIONS:
                cells = []
                for distance in range(1, 8):
                    cell = start.offset(dx * distance, dy * distance)
                    if not battle.in_bounds(cell) or cell in body:
                        break
                    cells.append(cell)
                if cells:
                    routes[tuple((cell.x, cell.y) for cell in cells)] = cells
        return list(routes.values())

    def route(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return (battle.payload_positions(payload, "declared_hook_cells")
                or match_payload_pattern(payload, self.patterns(battle, actor), require_order=True))

    def first_hit(self, battle: Battle, actor: Unit, route: list[Position],
                  *, viewer_player_id: int | None = None) -> tuple[Unit, int] | None:
        for index, cell in enumerate(route):
            if (cell.x, cell.y) in battle.blocked_cells:
                break
            for occupant in battle.units_at(cell):
                unit = battle.mount_or_self(occupant)
                if (viewer_player_id is not None and unit.player_id != viewer_player_id
                        and unit.is_stealthed()):
                    continue
                if unit is not battle.mount_or_self(actor) and _present(unit):
                    return unit, index
        return None

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("cells"):
            try:
                self.route(battle, actor, payload)
            except (ActionError, TypeError, ValueError):
                return False, "请选择合法直线7格轨迹。"
        return (True, "") if self.patterns(battle, actor) else (False, "没有合法直线轨迹。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        routes = self.patterns(battle, actor)
        view = pattern_selection_preview(routes, ordered=True)
        view.update({"target_unit_ids": sorted({hit[0].unit_id for route in routes
                                                  if (hit := self.first_hit(battle, actor, route,
                                                                           viewer_player_id=actor.player_id))}),
                     "secondary_cells": [], "requires_target": True})
        return view

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        route = self.route(battle, actor, payload)
        hit = self.first_hit(battle, actor, route)
        return {"declared_hook_cells": positions_to_dict(route),
                "declared_hook_target_id": hit[0].unit_id if hit else ""}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        hit = self.first_hit(battle, actor, self.route(battle, actor, payload))
        return battle.unit_cells(hit[0]) if hit else []

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        hit = self.first_hit(battle, actor, self.route(battle, actor, payload))
        return [hit[0]] if hit else []

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        route = self.route(battle, actor, payload)
        hit = self.first_hit(battle, actor, route)
        if hit is None or (payload.get("declared_hook_target_id")
                           and hit[0].unit_id != payload["declared_hook_target_id"]):
            return
        target, index = hit
        checked = battle.validate_target(actor, target, action_name=self.name,
            is_skill=True, is_hostile=target.player_id != actor.player_id,
            ignore_shield=True, tags={"skill", self.code})
        if checked.cancelled or not _present(target):
            return
        if not getattr(target, "is_terrain", False):
            for previous in range(index - 1, -1, -1):
                if target.position is None or battle.distance_between_units(actor, target) <= 1:
                    break
                dx = route[previous].x - route[previous + 1].x
                dy = route[previous].y - route[previous + 1].y
                destination = target.position.offset(dx, dy)
                if not battle.can_place_unit(target, destination, ignore=target):
                    break
                try:
                    moved = battle.move_unit(target, destination, via_skill=True, forced=True,
                                             max_distance=1, exact_distance=1,
                                             tags={self.code, "forced_pull"})
                except ActionError:
                    break
                if moved.cancelled:
                    break
        if _present(target):
            battle.resolve_damage(DamageContext(source=actor, target=target, attack_power=0,
                raw_damage=round(target.current_hp / 2.0, 4), is_skill=True,
                ignore_shield=True, action_name=self.name, tags={"skill", self.code, "piercing"}))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        best: dict[str, tuple[int, list[Position]]] = {}
        for route in self.patterns(battle, actor):
            hit = self.first_hit(battle, actor, route, viewer_player_id=actor.player_id)
            if hit is None or hit[0].player_id == actor.player_id:
                continue
            target, index = hit
            if target.unit_id not in best or index < best[target.unit_id][0]:
                best[target.unit_id] = index, route
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(route)} for _, route in best.values()]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_empty_payload_filter_reason(self, context: Any,
                                       patterns: list[Any]) -> str | None:
        """An ally can be previewed as first hit, but AI must not hook that ally."""
        battle, actor = context.battle, context.actor
        if any((hit := self.first_hit(battle, actor, route,
                                      viewer_player_id=actor.player_id)) is not None
               and hit[0].player_id != actor.player_id
               for route in self.patterns(battle, actor)):
            return None
        return "hook_routes_have_no_visible_enemy_first_hit"

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            hit = self.first_hit(battle, actor, self.route(battle, actor, payload),
                                 viewer_player_id=actor.player_id)
        except (ActionError, KeyError, ValueError, TypeError):
            return -1000.0
        if hit is None or hit[0].player_id == actor.player_id or hit[0].magic_immunity:
            return -1000.0
        target, index = hit
        return 60.0 + min(45.0, target.current_hp * 35.0) + index * 2.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class CrocodileDominionStatus(StatusEffect):
    suppresses_innate_traits = True

    def __init__(self) -> None:
        super().__init__("唯我独尊压制", "3本人轮内速−1、不能使用主动技能、固有特性无效。",
                         duration=3, tick_scope="owner_turn_end")

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        from wujiang.tactical.heroes.common import FlyingTrait
        if owner is not None and any(isinstance(trait, FlyingTrait) for trait in owner.traits):
            FlyingTrait.refresh_flight_state(owner)

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(0.0, value - 1) if stat_name == "speed" else value

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return ((True, "唯我独尊期间不能使用主动技能。")
                if actor is self.owner and skill.timing == "active" else (False, ""))


class CrocodileDominion(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("crocodile_dominion", "唯我独尊",
                         "本场一次；全场现存单位3轮速−1、禁主动技能、固有特性无效，无视魔免。",
                         max_uses_per_battle=1, target_mode="self")

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units(battle.all_units()) if _present(unit)]

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for unit in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(unit)]

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.get_target_units_for_payload(battle, actor, {})
        return {"cells": positions_to_dict(Position(x, y) for y in range(battle.height)
                                           for x in range(battle.width)),
                "target_unit_ids": [unit.unit_id for unit in targets
                                    if unit.player_id == actor.player_id or not unit.is_stealthed()],
                "secondary_cells": [], "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            check = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                is_hostile=target.player_id != actor.player_id, ignore_magic_immunity=True,
                tags={"skill", self.code})
            if not check.cancelled and _present(target):
                target.add_status(CrocodileDominionStatus(), source=actor)
                from wujiang.tactical.heroes.common import FlyingTrait
                if any(isinstance(trait, FlyingTrait) for trait in target.traits):
                    FlyingTrait.refresh_flight_state(target)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = 0.0
        for unit in self.get_target_units_for_payload(battle, actor, payload):
            active = sum(skill.timing == "active" and skill.max_uses_per_battle != 0 for skill in unit.skills)
            impact = 9.0 + min(4, active) * 9.0 + min(3, len(unit.traits)) * 4.0
            value += impact if unit.player_id != actor.player_id else -impact * 1.2
        return value - 15.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
