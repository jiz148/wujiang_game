"""R129 Street Demon: rideable pass-through motorcycle and mutual shadow tether."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, MoveContext, Position, QueuedAction,
    Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.masamune import RideableMountTrait


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


class StreetRideableTrait(RideableMountTrait):
    """The standard ride relation, without another mount's special recall delay."""

    def on_owner_removed(self, battle: Battle) -> None:
        pass


def _motorcycle_crossing_damage(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if not _present(target) or target is actor or target.unit_id == actor.mount_owner_id:
            continue
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=3,
            is_skill=True, ignore_shield=True, action_name="摩托车穿人",
            tags={"skill", "street_motorcycle_crossing"},
        ))


class StreetMotorcycleCrossing(Trait):
    grants_pass_through = True

    def __init__(self) -> None:
        super().__init__("摩托车穿人", "每次真实穿过单位，分别按攻3造成破魔伤害，允许对方连锁。")

    def bind(self, owner: Unit) -> "StreetMotorcycleCrossing":
        super().bind(owner)
        owner.ignore_units_while_moving = True
        return self

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if owner is None or ctx.unit is not owner or len(ctx.path) < 2:
            return
        crossings = [(unit, cell) for unit, cell in battle.path_crossing_events(owner, ctx.path)
                     if unit is not owner and unit.unit_id != owner.mount_owner_id]
        for index, (target, cell) in enumerate(crossings):
            battle.queue_skill_effect_action(
                actor=owner, display_name="摩托车穿人", effect_code="street_motorcycle_crossing",
                effect_resolver=_motorcycle_crossing_damage, target_units=[target],
                target_cells=[cell], include_cell_units=False,
                hostile=target.player_id != owner.player_id,
                payload={"attack_power": 3, "ignore_shield": True, "cells": [cell.to_dict()]},
                segment_index=index, segment_count=len(crossings),
            )


class StreetMotorcycle(AbstractHero):
    hero_code = "street_motorcycle"
    hero_name = "摩托车"
    role = "坐骑"
    attribute = "钢"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=1, defense=3, speed=8, attack_range=1, mana=0)
    footprint_width = 1
    footprint_height = 2
    raw_skill_text = ""
    raw_trait_text = "可乘骑；可穿人，穿人给予3的破魔伤害"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [StreetRideableTrait(), StreetMotorcycleCrossing()]


def _owned_motorcycle(battle: Battle, actor: Unit) -> StreetMotorcycle | None:
    return next((unit for unit in battle.player_units(actor.player_id)
                 if isinstance(unit, StreetMotorcycle) and _present(unit)
                 and unit.mount_owner_id == actor.unit_id), None)


class StreetMotorcycleSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("street_motorcycle_summon", "摩托车",
                         "召唤并乘骑纵向1×2摩托车，攻1守3速8范1魔0；移动穿人按攻3造成破魔伤害。",
                         target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.position is None or _owned_motorcycle(battle, actor) is not None:
            return False, "摩托车已经在场或本体不在战场。"
        if battle.mounted_unit_for(actor) is not None:
            return False, "当前已乘骑其他坐骑。"
        probe = StreetMotorcycle(actor.player_id)
        probe.mount_owner_id, probe.is_mount = actor.unit_id, True
        if not battle.can_place_unit(probe, actor.position, ignore=probe, mover=probe):
            return False, "当前格放不下完整摩托车。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": [actor.position.to_dict()] if actor.position else [],
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        return 62.0 + min(3, len(enemies)) * 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("本体不在战场。")
        mount = StreetMotorcycle(actor.player_id)
        mount.mount_owner_id, mount.is_mount = actor.unit_id, True
        battle.summon_unit(mount, actor.position, summoner=actor)
        battle.set_mounted_state(actor, mount)
        battle.log_public_event(f"{actor.name} 召唤并乘骑摩托车。", source=actor, target=mount)


class ShadowChainStatus(StatusEffect):
    def __init__(self, other_unit_id: str, *, follows: bool, duration: int) -> None:
        super().__init__("暗影锁链", "不能移动、攻击或使用主动技能；受体超距时向施术者靠近。",
                         duration=duration, tick_scope="owner_turn_end")
        self.other_unit_id = other_unit_id
        self.follows = follows

    @property
    def prevents_movement(self) -> bool:
        return True

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> tuple[bool, str]:
        return (False, "暗影锁链期间不能攻击。") if actor is self.owner else (True, "")

    def can_attack_target(self, battle: Battle, actor: Unit,
                          target: Unit) -> tuple[bool, str]:
        return (False, "暗影锁链期间不能攻击。") if actor is self.owner else (True, "")

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.is_active:
            return True, "暗影锁链期间不能使用主动技能。"
        return False, ""

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        follower = self.owner
        source = battle.units.get(self.other_unit_id)
        source_mount = battle.mounted_unit_for(source) if source is not None else None
        if (not self.follows or not _present(follower) or not _present(source)
                or ctx.unit not in (source, source_mount, follower)
                or "street_tether_follow" in ctx.tags
                or battle.distance_between_units(follower, source) <= 3):
            return
        before = battle.distance_between_units(follower, source)
        source_cells = battle.unit_cells(source)
        options = battle.reachable_positions(
            follower, max_distance=max(1, int(follower.stat("speed"))))
        options = [cell for cell in options
                   if min(cell.distance_to(part) for part in source_cells) < before]
        if not options:
            return
        source_moved = ctx.unit in (source, source_mount)
        dx = ctx.end.x - ctx.start.x if source_moved else source.position.x - follower.position.x
        dy = ctx.end.y - ctx.start.y if source_moved else source.position.y - follower.position.y
        ranked = []
        for cell in options:
            try:
                steps = len(battle.find_path(
                    follower, cell, max_distance=max(1, int(follower.stat("speed"))))) - 1
            except ActionError:
                continue
            distance = min(cell.distance_to(part) for part in source_cells)
            direction_error = abs(dx * (cell.y - follower.position.y)
                                  - dy * (cell.x - follower.position.x))
            forward = dx * (cell.x - follower.position.x) + dy * (cell.y - follower.position.y)
            # Enter the three-cell tether in the fewest legal steps; if that is
            # impossible this move, close as much distance as the route allows.
            key = ((0, steps, 3 - distance) if distance <= 3 else (1, distance, steps))
            ranked.append(((*key, direction_error, -forward, cell.y, cell.x), cell))
        if not ranked:
            return
        destination = min(ranked)[1]
        try:
            battle.move_unit(follower, destination, via_skill=True, forced=True,
                             max_distance=max(1, int(follower.stat("speed"))),
                             tags={"street_tether_follow"})
        except ActionError:
            return


class StreetShadowChainSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("street_shadow_chain", "暗影锁链",
                         "4本人轮冷却；范内单体破魔无伤，命中后双方2轮禁移动、攻击、主动技能；受体超距向施术者靠近。",
                         cooldown_turns=4, target_mode="enemy")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范内没有可锁住的敌方单位。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                target.unit_id for target in targets}:
            return False, "暗影锁链目标不合法。"
        return True, ""

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"ignore_shield": True}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.magic_immunity or target.skill_non_damage_effects_blocked():
            return -1000.0
        if target.has_status("暗影锁链"):
            return -1000.0
        threat = target.level * 18.0 + target.stat("attack") * 7.0
        own_cost = actor.level * 16.0 + actor.stat("attack") * 5.0
        return threat - own_cost + (18.0 if target.total_shields() else 0.0)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        if target not in self.targets(battle, actor):
            return
        target = battle.effect_recipient(target)
        checked = battle.validate_target(
            actor, target, action_name=self.name, is_skill=True,
            is_hostile=True, ignore_shield=True, damage_target=False,
            tags={"skill", self.code})
        if checked.cancelled or not _present(checked.target) or checked.target.skill_non_damage_effects_blocked():
            return
        recipient = checked.target
        if recipient.total_shields() > 0:
            recipient.consume_one_shield()
        recipient.add_status(ShadowChainStatus(actor.unit_id, follows=True, duration=2), source=actor)
        actor.add_status(ShadowChainStatus(recipient.unit_id, follows=False, duration=2), source=actor)
        mount = battle.mounted_unit_for(actor)
        if mount is not None:
            mount.add_status(ShadowChainStatus(recipient.unit_id, follows=False, duration=2), source=actor)
        battle.record_skill_effect(recipient)
        battle.log_public_event(f"{actor.name} 与 {recipient.name} 被暗影锁链共同封住行动。",
                                source=actor, target=recipient)
