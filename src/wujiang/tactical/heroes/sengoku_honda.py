"""R212 本多忠胜: four-cell charge and irreversible limit release."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, HealContext, Position, QueuedAction, Skill, Unit,
)
from wujiang.tactical.heroes.common import (
    DashMoveSkill, FlyingTrait, PassiveProtectionSkill, StatModifierStatus,
    payload_direction, payload_position, positions_to_dict,
)
from wujiang.tactical.heroes.f_warrior import FLargeDragonBreathSkill
from wujiang.tactical.heroes.mechanics.foundation import LargePierceSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


class StrongDrillSkill(LargePierceSkill):
    """The ordinary large pierce geometry, with Honda's own free cadence."""
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__(line_length=3, code="strong_drill", name="强钻")
        self.mana_cost = 0
        self.max_uses_per_turn = 1
        self.description = "每本人轮一次；选择贴身连续直线3格，按当前攻造成技能伤害。"

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pattern)}
                for pattern in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = 0.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            expected = max(0.0, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            value += (25.0 + min(target.current_hp, expected) * 42.0) * (
                1.0 if target.player_id != actor.player_id else -1.5)
        return value - 6.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


def _nearby_units(battle: Battle, actor: Unit, at: Position) -> list[Unit]:
    body = set(actor.footprint_cells_at(at))
    ring = {cell for origin in body for cell in battle.neighbors(origin)} - body
    return [unit for unit in battle.effect_units_at_cells(ring, ignore=actor)
            if unit.alive and not unit.banished and unit.position is not None]


@dataclass(frozen=True)
class _Charge:
    """Private to one charge. Queued attacks and the next step share this snapshot."""

    attacked: frozenset[str] = frozenset()

    def __call__(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        if queued.action_type == "attack":
            _resolve_charge_attack(battle, actor, queued, self)
        else:
            _resolve_charge_step(battle, actor, queued, self)

    def record_replacement(self, battle: Battle, unit_id: str) -> None:
        # Replace the immutable snapshot so reaction probes can roll back each queued action.
        updated = _Charge(self.attacked | {unit_id})
        for pending in battle.pending_followup_actions:
            if pending.effect_resolver is self:
                pending.effect_resolver = updated


def _resolve_charge_attack(battle: Battle, actor: Unit, queued: QueuedAction,
                           charge: _Charge = _Charge()) -> None:
    frozen = battle.payload_positions(queued.payload, "charge_target_cells")
    candidates = battle.effect_units_at_cells(frozen, ignore=actor)
    original = queued.payload.get("charge_original_id", queued.payload.get("target_unit_id"))
    target = next((unit for unit in candidates if unit.unit_id == original), None)
    if target is None:
        target = next((unit for unit in candidates if unit.unit_id not in charge.attacked), None)
    if target is None or actor.cannot_attack:
        actor.notify_basic_attack_finished(battle, queued.payload, [], missed=True)
        return
    if target.unit_id != original:
        charge.record_replacement(battle, target.unit_id)
    ctx = battle.resolve_from_declared_origin(
        actor, queued.payload,
        lambda: battle.resolve_attack_damage(
            actor, target, action_name="战国突进普攻", tags={"attack", "area_attack", "sengoku_charge"},
            payload={**queued.payload, "area_attack": True, "reaction_attack": True},
        ),
    )
    actor.notify_basic_attack_finished(battle, queued.payload, [ctx] if ctx is not None else [],
                                       missed=ctx is None)
    battle.check_win_condition()


def _queue_charge_step(battle: Battle, actor: Unit, dx: int, dy: int, remaining: int, charge: _Charge) -> None:
    origin = actor.position
    if origin is None:
        return
    battle.queue_skill_effect_action(
        actor=actor, display_name="战国突进·前进", effect_code="sengoku_charge_step",
        payload={"charge_dx": dx, "charge_dy": dy, "charge_remaining": remaining,
                 "charge_step_origin": origin.to_dict()},
        target_units=[], include_cell_units=False, hostile=False,
        effect_resolver=charge,
    )


def _resolve_charge_step(battle: Battle, actor: Unit, queued: QueuedAction,
                         charge: _Charge = _Charge()) -> None:
    if (battle.winner is not None or not actor.alive or actor.banished
            or actor.position is None or actor.cannot_move):
        return
    origin = queued.payload.get("charge_step_origin")
    if origin is not None and actor.position != payload_position(origin):
        return
    if not any(enemy.alive and not enemy.banished and enemy.position is not None
               for enemy in battle.enemy_units(actor.player_id)):
        return
    dx, dy = int(queued.payload["charge_dx"]), int(queued.payload["charge_dy"])
    destination = actor.position.offset(dx, dy)
    if not battle.in_bounds(destination):
        return
    try:
        moved = battle.move_unit(actor, destination, via_skill=True, straight_only=True,
                                 max_distance=1, tags={"sengoku_charge"})
    except ActionError:
        return
    if moved.cancelled or actor.position != destination:
        return
    targets = [unit for unit in _nearby_units(battle, actor, destination)
               if unit.unit_id not in charge.attacked]
    # Reserve every declared target before any reaction can move it or absorb the hit.
    charge = _Charge(charge.attacked.union(unit.unit_id for unit in targets))
    for target in targets:
        cells = battle.unit_cells(target)
        queued_attack = battle.build_skill_effect_action(
            actor=actor, display_name="战国突进普攻", effect_code="sengoku_charge_attack",
            payload={"type": "attack", "unit_id": actor.unit_id, "target_unit_id": target.unit_id,
                     "charge_original_id": target.unit_id, "charge_target_cells": positions_to_dict(cells),
                     "attack_cost": 0,
                     "movement_followup_attack": True, "origin_action_type": "attack"},
            target_units=[target], target_cells=cells, include_cell_units=False,
            effect_resolver=charge,
        )
        queued_attack.action_type = "attack"
        battle.queue_followup_action(queued_attack)
    remaining = int(queued.payload["charge_remaining"]) - 1
    if remaining > 0:
        _queue_charge_step(battle, actor, dx, dy, remaining, charge)


class SengokuChargeSkill(Skill):
    is_displacement_skill = True
    resolves_from_current_position = True
    target_cells_are_geometry_only = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_complete_direction_payloads = True

    def __init__(self) -> None:
        super().__init__("sengoku_charge", "战国突进",
                         "每本人轮一次；声明时须能直行4格，逐步普攻周围所有单位。整次突进对每个单位最多攻击一次。途中受阻则停止。",
                         max_uses_per_turn=1, target_mode="cell")

    def route(self, battle: Battle, actor: Unit, direction: tuple[int, int]) -> list[Position]:
        if (actor.position is None or direction not in ALL_DIRECTIONS or actor.cannot_move
                or getattr(actor, "attached_to_unit_id", None)):
            return []
        dx, dy = direction
        route = [actor.position.offset(dx * step, dy * step) for step in range(1, 5)]
        for destination in route:
            if (not battle.in_bounds(destination)
                    or not battle.can_place_unit(actor, destination, ignore=actor, mover=actor)
                    or any(not status.allows_unit_position(battle, actor, destination) for status in actor.statuses)):
                return []
        return route

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and ("direction" in payload or "dx" in payload):
            try:
                selected_route = self.route(battle, actor, payload_direction(payload))
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
            return (True, "") if selected_route else (False, "该方向无法直线走满4格。")
        return ((True, "") if any(self.route(battle, actor, direction)
                                  for direction in ALL_DIRECTIONS)
                else (False, "没有可用的突进方向。"))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        routes = {direction: route for direction in ALL_DIRECTIONS
                  if (route := self.route(battle, actor, direction))}
        cells = [cell for route in routes.values() for cell in route]
        return {"cells": [], "target_unit_ids": [], "secondary_cells": positions_to_dict(cells),
                "requires_target": True,
                "selection": {"mode": "direction_only", "prompt": "选择战国突进方向。",
                              "directions": [{"dx": dx, "dy": dy, "label": f"{dx:+d},{dy:+d}"}
                                             for dx, dy in routes]}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "direction": {"dx": dx, "dy": dy}}
                for dx, dy in ALL_DIRECTIONS if self.route(battle, actor, (dx, dy))]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            route = self.route(battle, actor, payload_direction(payload))
        except (ActionError, TypeError, ValueError):
            return -1000.0
        if not route:
            return -1000.0
        value = 0.0
        power = actor.stat("attack")
        seen: set[str] = set()
        for step in route:
            for target in _nearby_units(battle, actor, step):
                if target.unit_id in seen:
                    continue
                seen.add(target.unit_id)
                if target.current_hp <= 0 or target.physical_immunity:
                    continue
                damage = 0.0
                if target.total_shields() <= 0:
                    damage = min(target.current_hp, battle.damage_rule.calculate_damage(power, target.stat("defense")))
                    if damage <= 0:
                        continue
                value += (20.0 + damage * 32.0) * (1 if target.player_id != actor.player_id else -1.5)
        return value - 12.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        direction = payload_direction(payload)
        declared = battle.declared_source_position(payload)
        if declared is None:
            if not self.route(battle, actor, direction):
                raise ActionError("该方向无法直线走满4格。")
        elif getattr(actor, "_resolution_actual_position", actor.position) != declared:
            return
        _queue_charge_step(battle, actor, *direction, 4, _Charge())


class SengokuRoarSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("sengoku_roar", "战国咆哮",
                         "每4本人轮一次；恢复满血并重置其他非大招技能。",
                         cooldown_turns=4, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        missing = 0 if actor.cannot_heal else max(0, actor.max_health - actor.current_hp)
        refresh = 0
        for skill in actor.action_skills():
            if skill is self or skill.is_ultimate or not (skill.cooldown_remaining or skill.uses_this_turn):
                continue
            if isinstance(skill, (StrongDrillSkill, SengokuChargeSkill)) and not any(
                skill.ai_payload_value(battle, actor, candidate) > 0
                for candidate in skill.ai_payload_candidates(battle, actor, {})
            ):
                continue
            refresh += 1
        return missing * 38 + refresh * 22 - 12

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for skill in actor.action_skills():
            if skill is self or skill.is_ultimate:
                continue
            skill.uses_this_turn = 0
            skill.cooldown_remaining = 0
        if actor.current_hp < actor.max_health:
            battle.heal(HealContext(source=actor, target=actor,
                                    amount=actor.max_health - actor.current_hp,
                                    action_name="战国咆哮"))
        battle.log_public_event(f"{actor.name} 发动战国咆哮，重置其他非大招技能。", source=actor)


class HondaReleasedStatus(StatModifierStatus):
    suppresses_native_flying = True

    def __init__(self) -> None:
        super().__init__("限制解除", attack_delta=2, defense_delta=-1,
                         speed_delta=2, range_delta=1, mana_delta=5,
                         description="永久单格；攻速+2、守-1最低1、范+1、魔上限+5；自然回复、三普攻两移动；禁零魔费技能。")
        self.granted = (
            PassiveProtectionSkill(),
            DashMoveSkill("fly_leap", "飞跃", "费1魔；直线移动恰好3格。",
                          max_distance=3, exact_distance=3, mana_cost=1,
                          max_uses_per_turn=1, straight_only=True, ignore_units=True),
            LargePierceSkill(), FLargeDragonBreathSkill(),
        )

    def bind(self, owner: Unit) -> HondaReleasedStatus:
        super().bind(owner)
        for skill in self.granted:
            skill.bind(owner)
        return self

    def provided_components(self) -> tuple[Skill, ...]:
        return self.granted

    def finalize_stat(self, stat_name: str, value: float) -> float:
        return max(1, value) if stat_name == "defense" else value

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return max(value, 3)

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        return max(value, 2)

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if (actor is self.owner
                and type(skill).base_mana_cost_for_payload is Skill.base_mana_cost_for_payload
                and skill.mana_cost_for_payload(battle, actor) <= 0):
            return True, "限制解除后不能使用不费魔的技能。"
        return False, ""

    def blocks_skill_payload(self, battle: Battle, actor: Unit, skill: Skill,
                             payload: dict[str, Any] | None) -> tuple[bool, str]:
        if (actor is self.owner and payload is not None
                and skill.mana_cost_for_payload(battle, actor, payload) <= 0):
            return True, "限制解除后不能使用不费魔的技能。"
        return False, ""

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        gained = owner.gain_mana(1)
        if gained:
            battle.log_public_event(f"{owner.name} 自然回魔{gained}点。", source=owner)
        battle.heal(HealContext(source=owner, target=owner, amount=0.25,
                                action_name="自然回复"))


class HondaLimitReleaseSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("honda_limit_release", "限制解除",
                         "本场一次；从原身体选择一格，永久攻速+2、守-1、范+1、魔+5，获得新技能和额外行动。",
                         max_uses_per_battle=1, target_mode="cell")

    def options(self, battle: Battle, actor: Unit) -> list[Position]:
        original = battle.unit_cells(actor)
        previous = tuple(actor.footprint_offsets)
        try:
            actor.set_footprint_offsets([(0, 0)])
            return [cell for cell in original if battle.can_place_unit(
                actor, cell, ignore=actor, mover=actor)]
        finally:
            actor.set_footprint_offsets(previous)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        options = self.options(battle, actor)
        if not options:
            return False, "原身体内没有合法的单格。"
        if payload and "x" in payload and "y" in payload:
            if payload_position(payload) not in options:
                return False, "必须选择原身体内一格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.options(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.options(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        if cell not in self.options(battle, actor):
            return -1000.0
        nearby = sum(1 for enemy in battle.enemy_units(actor.player_id)
                     if enemy.position is not None and enemy.alive
                     and min((body.distance_to(cell) for body in battle.unit_cells(enemy)), default=99) <= 4)
        return 36.0 + nearby * 12.0 + (actor.max_health - actor.current_hp) * 3.0

    def ai_priority_score(self, context: Any) -> float:
        battle, actor = context.battle, context.actor
        value = self.ai_payload_value(battle, actor, context.payload)
        if value <= 0:
            return value
        with context.probe_rollback():
            self.execute(battle, actor, context.payload)
            if len(battle.unit_cells(actor)) != 1:
                return -1000.0
            available = max(0, actor.attack_actions_per_turn() - actor.attacks_used)
            hits = []
            for unit_id in battle.basic_attack_target_ids_for_payload(actor, {}):
                enemy = battle.units.get(unit_id)
                if enemy is None or enemy.player_id == actor.player_id:
                    continue
                damage = context.attack_damage(actor, enemy)
                if damage > 0:
                    hits.append(min(damage, enemy.current_hp) + float(damage >= enemy.current_hp))
            immediate = sum(sorted(hits, reverse=True)[:available])
        # Prefer the anchor that can use the new attacks when broader scores tie.
        return value + 0.001 * immediate / (1.0 + immediate)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.options(battle, actor):
            raise ActionError("请选择原身体内合法的一格。")
        status = HondaReleasedStatus()
        actor.add_status(status, source=actor)
        if status not in actor.statuses:
            return
        actor.set_footprint_offsets([(0, 0)])
        actor.position = cell
        for trait in tuple(actor.traits):
            if isinstance(trait, FlyingTrait):
                actor.traits.remove(trait)
        actor.has_flying = any(getattr(effect, "provides_temporary_flight", False)
                               for effect in actor.statuses)
        actor.ignore_units_while_moving = actor.has_flying or any(
            getattr(trait, "grants_pass_through", False) for trait in actor.traits)
        actor.current_mana = min(actor.max_mana(), actor.current_mana + 5)
        battle.log_public_event(f"{actor.name} 解除限制，收缩至单格并获得全新能力。", source=actor)
