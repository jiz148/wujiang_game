"""R388 Wind City Sniper: piercing preparation and allied flight coordination."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, MoveContext, Position, Skill,
    StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS, square_around_cells


_DIRECTION_OPTIONS = [
    {"code": f"{dx},{dy}", "label": f"{dx:+d},{dy:+d}"}
    for dx, dy in ALL_DIRECTIONS
]


def _direction(payload: dict[str, Any]) -> tuple[int, int]:
    raw = str(payload.get("option_code") or "")
    try:
        dx, dy = (int(part) for part in raw.split(",", 1))
    except (TypeError, ValueError):
        raise ActionError("请选择振翅方向。") from None
    if (dx, dy) not in ALL_DIRECTIONS:
        raise ActionError("振翅方向不合法。")
    return dx, dy


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


class HardBulletCharge(StatusEffect):
    """Keep the shield flag on the declaration and consume after that basic attack."""

    def __init__(self) -> None:
        super().__init__("硬质子弹准备", "本轮下一次普通攻击破魔。", duration=1,
                         tick_scope="owner_turn_end")

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"ignore_shield": True} if actor is self.owner else {}

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.actor is self.owner and not ctx.is_skill:
            ctx.ignore_shield = True

    def on_before_damage(self, battle: Battle, ctx: Any) -> None:
        if ctx.source is self.owner and not ctx.is_skill and "attack" in ctx.tags:
            ctx.ignore_shield = True

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[Any],
                                 missed: bool = False) -> None:
        if actor is self.owner:
            actor.remove_status(self, battle)


class HardBulletNextTurnSeal(StatusEffect):
    def __init__(self, cast_turn: int) -> None:
        super().__init__("硬质子弹禁攻", "施放后的下一次本人进攻轮不能普通攻击。",
                         duration=2, tick_scope="owner_turn_end")
        self.cast_turn = cast_turn

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> tuple[bool, str]:
        if actor is self.owner and battle.turn_number > self.cast_turn:
            return False, "硬质子弹使本轮不能普通攻击。"
        return True, ""


class HardBulletSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hard_bullet", "硬质子弹",
                         "每本人轮一次，本轮下一次普攻破魔；下一本人轮不能普攻。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.attacks_used >= actor.attack_actions_per_turn():
            return False, "本轮已无普通攻击机会。"
        return True, ""

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(HardBulletCharge(), source=actor)
        actor.add_status(HardBulletNextTurnSeal(battle.turn_number), source=actor)
        battle.log_public_event(f"{actor.name} 装填硬质子弹；下一次普攻破魔，下个本人轮不能普攻。",
                                source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.has_status("硬质子弹准备"):
            return -100.0
        targets = [battle.units.get(unit_id) for unit_id in battle.basic_attack_target_ids_for_payload(actor)]
        shielded = [unit for unit in targets if _present(unit) and unit.total_shields() > 0]
        return 180.0 + 20.0 * len(shielded) if shielded else -40.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class WingGustSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("wing_gust", "振翅起风",
                         "每本人轮一次，选一个方向，使本人周围5×5内其他己方飞行单位直线尽量移动至多5格。",
                         max_uses_per_turn=1, target_mode="self")

    def area(self, battle: Battle, actor: Unit) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), 2)

    def recipients(self, battle: Battle, actor: Unit) -> list[Unit]:
        area = set(self.area(battle, actor))
        return [unit for unit in battle.player_units(actor.player_id)
                if unit is not actor and _present(unit) and unit.has_flying
                and any(cell in area for cell in battle.unit_cells(unit))]

    def destination(self, battle: Battle, unit: Unit, direction: tuple[int, int]) -> Position | None:
        if unit.position is None or unit.cannot_move:
            return None
        last = unit.position
        for step in range(1, 6):
            next_cell = unit.position.offset(direction[0] * step, direction[1] * step)
            if not battle.in_bounds(next_cell) or not battle.can_place_unit(unit, next_cell,
                                                                            ignore=unit, mover=unit):
                break
            last = next_cell
        return last if last != unit.position else None

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.area(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.recipients(battle, actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        direction = _direction(payload)
        return {"gust_target_ids": [unit.unit_id for unit in self.recipients(battle, actor)],
                "gust_dx": direction[0], "gust_dy": direction[1]}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.area(battle, actor)),
                "target_unit_ids": [unit.unit_id for unit in self.recipients(battle, actor)],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": False,
                              "options": _DIRECTION_OPTIONS}}

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.recipients(battle, actor):
            return False, "周围没有可移动的己方飞行单位。"
        if payload and payload.get("option_code") is not None:
            try:
                _direction(payload)
            except ActionError as error:
                return False, str(error)
        return True, ""

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "option_code": option["code"]} for option in _DIRECTION_OPTIONS]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            direction = _direction(payload)
        except ActionError:
            return -100.0
        value = 0.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        for ally in self.recipients(battle, actor):
            end = self.destination(battle, ally, direction)
            if end is None:
                continue
            if enemies:
                before = min(battle.unit_distance_to_cell(enemy, ally.position) for enemy in enemies)
                after = min(battle.unit_distance_to_cell(enemy, end) for enemy in enemies)
                benefit = (before - after) if ally.targeting_range() <= 2 else (after - before)
                value += benefit * (7.0 if ally.current_hp >= ally.max_health / 2 else 5.0)
            value += 8.0
        return value - 12.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        direction = (int(payload["gust_dx"]), int(payload["gust_dy"]))
        area = set(self.area(battle, actor))
        recipients = [battle.units.get(unit_id) for unit_id in payload["gust_target_ids"]]
        recipients = [unit for unit in recipients if _present(unit) and unit.player_id == actor.player_id
                      and unit is not actor and unit.has_flying
                      and any(cell in area for cell in battle.unit_cells(unit))]
        recipients.sort(key=lambda unit: unit.position.x * direction[0] + unit.position.y * direction[1],
                        reverse=True)
        for unit in recipients:
            end = self.destination(battle, unit, direction)
            if end is None:
                continue
            try:
                battle.move_unit(unit, end, via_skill=True, forced=True, straight_only=True,
                                 max_distance=5, tags={self.code})
            except ActionError:
                continue
        battle.log_public_event(f"{actor.name} 振翅推动周围己方飞行单位。", source=actor)


class AssistedFlightStatus(StatModifierStatus):
    def __init__(self, duration: int) -> None:
        super().__init__("受助振翅", attack_delta=1, defense_delta=1, speed_delta=1,
                         duration=duration, tick_scope="owner_turn_end",
                         description="被其他友军技能位移后攻守速各+1，至下本人轮末。")


class AssistedFlightTrait(Trait):
    def __init__(self) -> None:
        super().__init__("受助振翅", "因其他己方单位技能位移后攻守速各+1，至下个本人轮末。")

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        queued = battle.resolving_action
        if owner is None or ctx.unit is not owner or not ctx.via_skill or queued is None:
            return
        source = battle.units.get(queued.actor_id)
        if source is None or source is owner or source.player_id != owner.player_id:
            return
        old = owner.get_status("受助振翅")
        if old is not None:
            owner.remove_status(old, battle)
        current = battle.current_turn_unit()
        owner.add_status(AssistedFlightStatus(duration=2 if current is owner else 1), source=source)
        battle.log_public_event(f"{owner.name} 因友方技能位移，攻守速各+1。", source=source, target=owner)


class InsectLiberationMoveStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("虫之解放。移", "本人与后续两次本人回合的普通移动次数各+1。",
                         duration=3, tick_scope="owner_turn_end")

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        return value + 1


class InsectLiberationMoveSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("insect_liberation_move", "虫之解放。移",
                         "本场一次；本人与后续两次本人回合，普通移动次数各+1。",
                         max_uses_per_battle=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (False, "虫之解放。移仍在持续。") if actor.has_status("虫之解放。移") else (True, "")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(InsectLiberationMoveStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 解放虫翼，连续三个本人回合普通移动次数+1。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies or actor.cannot_move:
            return -1000.0
        nearest = min(battle.distance_between_units(actor, unit) for unit in enemies)
        if nearest <= actor.targeting_range() and actor.current_hp >= actor.max_health / 2:
            return -30.0
        return 84.0 + (24.0 if actor.normal_move_actions_used >= actor.normal_move_actions_per_turn() else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
