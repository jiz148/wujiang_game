"""R065 鹰: saved movement speed, Yasha lock and Sky Bond."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, MoveContext, Position, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import FlyingTrait, payload_target_unit, positions_to_dict


def _present(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


class EagleSavedSpeedTrait(Trait):
    def __init__(self) -> None:
        super().__init__("鹰蓄速", "本人轮末把未走的普通移动格数加到速，最高9；实际移动后清除蓄速。")
        self.saved_speed = 0.0

    def modify_stat(self, stat_name: str, value: float) -> float:
        return min(9.0, value + self.saved_speed) if stat_name == "speed" else value

    def modify_received_stat_change(self, component: Any, stat_name: str,
                                    before: float, after: float) -> float:
        return min(9.0, after) if stat_name == "speed" else after

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is self.owner and not ctx.cancelled and ctx.start != ctx.end and self.saved_speed:
            self.saved_speed = 0.0
            battle.log_public_event(f"{self.owner.name} 移动后蓄速重置。", source=self.owner)

    def on_owner_turn_end(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or not owner.alive:
            return
        unused = max(0.0, owner.stat("speed") - owner.normal_move_steps_used)
        gain = min(unused, max(0.0, 9.0 - owner.stat("speed")))
        if gain <= 0:
            return
        self.saved_speed += gain
        battle.log_public_event(f"{owner.name} 留下 {gain:g} 格普通移动，速增至 {owner.stat('speed'):g}。",
                                source=owner)


class EagleYashaStatus(StatusEffect):
    provided_flags = frozenset({"cannot_normal_move"})

    def __init__(self) -> None:
        super().__init__("夜叉封锁", "三个本人轮不能自主移动、使用主动技能或回避。",
                         duration=3, tick_scope="owner_turn_end")

    def bind(self, owner: Unit) -> "EagleYashaStatus":
        super().bind(owner)
        owner.cannot_normal_move = True
        return self

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and (skill.timing == "active" or skill.is_displacement_skill
                                    or skill.code == "evasion"):
            return True, "夜叉封锁期间不能主动施技、位移或回避。"
        return False, ""

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is self.owner and not ctx.forced:
            ctx.cancelled = True
            ctx.reason = "夜叉封锁期间不能自主移动。"

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None:
            owner.cannot_normal_move = any(
                "cannot_normal_move" in getattr(component, "provided_flags", ())
                or (getattr(component, "flag_name", None) == "cannot_normal_move"
                    and getattr(component, "flag_active", True))
                for component in owner.iter_components() if component is not self)


class EagleYashaSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("eagle_yasha", "夜叉",
                         "费1魔、每本人轮一次；范内单体按当前攻破魔伤害、无视魔免；命中后禁移、主动技和回避3本人轮。",
                         mana_cost=1, max_uses_per_turn=1, target_mode="enemy")

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [target for target in battle.enemy_units(actor.player_id)
                if _present(target) and battle.unit_can_be_selected(target, actor=actor)[0]
                and battle.distance_between_units(actor, target) <= actor.targeting_range()]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "范内没有夜叉目标。"
        if payload and payload.get("target_unit_id"):
            if str(payload["target_unit_id"]) not in {unit.unit_id for unit in self.targets(battle, actor)}:
                return False, "请选择范内对方单位。"
        return True, ""

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for target in targets for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "target_unit_id": target.unit_id}
                for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.has_status("夜叉封锁"):
            return -1000.0
        damage = min(target.current_hp, battle.damage_rule.calculate_damage(
            actor.stat("attack"), target.stat("defense")))
        if target.dodge_charges:
            damage *= 0.5
        mobility = 0.0 if target.cannot_move else min(5.0, target.stat("speed")) * 6.0
        active = min(4, sum(skill.timing == "active" for skill in target.skills)) * 10.0
        evasion = 12.0 if "evasion" in target.skill_map() else 0.0
        return damage * 120.0 + mobility + active + evasion - 22.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        if target.player_id == actor.player_id:
            raise ActionError("夜叉只能选择对方单位。")
        hit = battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
            action_name=self.name, ignore_shield=True, ignore_magic_immunity=True,
            tags={"skill", self.code},
        ))
        if hit.cancelled or hit.actual_damage <= 0 or not target.alive:
            return
        for existing in list(target.statuses):
            if isinstance(existing, EagleYashaStatus):
                target.remove_status(existing, battle)
        target.add_status(EagleYashaStatus(), source=actor)
        battle.log_public_event(f"{target.name} 被夜叉封锁三个本人轮。", source=actor, target=target)


class EagleSkyFlightStatus(StatusEffect):
    provides_temporary_flight = True

    def __init__(self) -> None:
        super().__init__("天空纽带飞行", "至下一本人轮结束具飞行。",
                         duration=1, tick_scope="owner_turn_end")

    def bind(self, owner: Unit) -> "EagleSkyFlightStatus":
        super().bind(owner)
        owner.has_flying = True
        owner.ignore_units_while_moving = True
        return self

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        if any(isinstance(trait, FlyingTrait) for trait in owner.traits):
            FlyingTrait.refresh_flight_state(owner)
        else:
            owner.has_flying = any(getattr(status, "provides_temporary_flight", False)
                                   for status in owner.statuses)
            owner.ignore_units_while_moving = owner.has_flying or any(
                getattr(trait, "grants_pass_through", False) for trait in owner.traits)


class EagleSkyBondSkill(Skill):
    is_ultimate = True
    is_displacement_skill = True
    requires_direct_unit_target_line = False
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def moves_owner_on_use(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any] | None) -> bool:
        return False

    def __init__(self) -> None:
        super().__init__("eagle_sky_bond", "天空纽带",
                         "大招：本场一次；范10内选最近直线友军，使其飞行至下个本人轮结束并沿线尽量拉到本体周围。",
                         max_uses_per_battle=1, target_mode="ally")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 10

    @staticmethod
    def _aligned_pair(battle: Battle, actor: Unit, target: Unit) -> tuple[int, int, int] | None:
        pairs = []
        for origin in battle.unit_cells(actor):
            for cell in battle.unit_cells(target):
                dx, dy = cell.x - origin.x, cell.y - origin.y
                distance = max(abs(dx), abs(dy))
                if distance and (dx == 0 or dy == 0 or abs(dx) == abs(dy)):
                    pairs.append((distance, (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)))
        return min(pairs) if pairs else None

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        pairs = [(pair, unit) for unit in battle.player_units(actor.player_id)
                 if unit is not actor and _present(unit)
                 and battle.unit_can_be_selected(unit, actor=actor)[0]
                 and (pair := self._aligned_pair(battle, actor, unit)) is not None
                 and pair[0] <= 10]
        if not pairs:
            return []
        nearest = min(pair[0] for pair, _ in pairs)
        return [unit for pair, unit in pairs if pair[0] == nearest]

    def landing(self, battle: Battle, actor: Unit, target: Unit) -> Position | None:
        if target.position is None:
            return None
        pair = self._aligned_pair(battle, actor, target)
        if pair is None:
            return None
        _, dx, dy = pair
        destination = target.position
        for step in range(1, pair[0]):
            candidate = target.position.offset(-dx * step, -dy * step)
            if battle.unit_distance_to_cell(actor, candidate) == 0:
                break
            if battle.can_place_unit(target, candidate, ignore=target, mover=target,
                                     ignore_units=False):
                destination = candidate
                if battle.unit_distance_to_cell(actor, candidate) <= 1:
                    break
            elif not target.has_flying or not battle.can_traverse_position(
                    target, candidate, ignore_units=True):
                break
        return destination

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范10内没有最近的直线己方单位。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                unit.unit_id for unit in targets}:
            return False, "只能选择最近的直线己方单位。"
        return True, ""

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        destinations = {target.unit_id: self.landing(battle, actor, target).to_dict()
                        for target in targets if self.landing(battle, actor, target) is not None}
        return {"cells": positions_to_dict([cell for target in targets for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": list(destinations.values()), "requires_target": True,
                "landing_by_target": destinations}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "target_unit_id": target.unit_id}
                for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        if ((target.is_clone and target.clone_dissolves_from_skill_effect())
                or target.skill_non_damage_effects_blocked() or target.direct_effects_blocked()):
            return -1000.0
        landing = self.landing(battle, actor, target)
        if landing is None or target.position is None:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies:
            return -1000.0
        before = min(battle.distance_between_units(target, enemy) for enemy in enemies)
        after = min(battle.unit_distance_to_cell(enemy, landing) for enemy in enemies)
        approach = max(0.0, before - after)
        flight = 18.0 if not target.has_flying and approach > 0 else 0.0
        value = approach * 18.0 + flight - 28.0
        return value if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        pair = self._aligned_pair(battle, actor, target) if _present(target) else None
        if target.player_id != actor.player_id or pair is None or pair[0] > 10:
            battle.log_public_event("天空纽带的原目标已离开合法直线，效果落空。",
                                    source=actor, target=target)
            return
        result = battle.validate_target(actor, target, action_name=self.name,
                                        is_skill=True, is_hostile=False)
        if result.cancelled:
            return
        recipient = result.target
        recipient.add_status(EagleSkyFlightStatus(), source=actor)
        destination = self.landing(battle, actor, recipient)
        if destination is not None and recipient.position != destination:
            battle.move_unit(recipient, destination, via_skill=True, straight_only=True,
                             forced=True, max_distance=10)
        battle.log_public_event(f"{recipient.name} 受天空纽带获得飞行并向{actor.name}靠近。",
                                source=actor, target=recipient)
