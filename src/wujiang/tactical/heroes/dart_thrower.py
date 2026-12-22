"""R381 飞镖客：可击破的附身飞靶与逐击结算的三连赌局。"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Stats,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import FlagStatus, payload_position, positions_to_dict
from wujiang.tactical.heroes.kanzaki import SummonFollowerSkill
from wujiang.tactical.heroes.mechanics.directional_attack_area import (
    ordinary_attack_areas, queue_repeated_basic_attacks,
)
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.prediction import direct_scoring


def _living_darts(battle: Battle, source: Unit) -> list[Unit]:
    return [unit for unit in battle.all_units()
            if unit.alive and unit.summoner_id == source.unit_id
            and unit.hero_code == "dart_thrower_dart"]


class AttachedDart(StatusEffect):
    """The dart follows the carrier but remains a separately attackable unit."""

    provided_flags = ("cannot_move",)

    def __init__(self, carrier_id: str) -> None:
        super().__init__("飞靶附身", "随目标移动；本体仍留场并可被击破。")
        self.carrier_id = carrier_id
        self.last_position: Position | None = None

    def bind(self, owner: Unit) -> AttachedDart:
        super().bind(owner)
        owner.attached_to_unit_id = self.carrier_id
        owner.cannot_move = True
        return self

    def allows_targeting_while_attached(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner

    def carrier(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.carrier_id)
        return unit if unit is not None and unit.alive else None

    def sync_linked_state(self, battle: Battle) -> None:
        owner = self.owner
        carrier = self.carrier(battle)
        if owner is None or not owner.alive:
            return
        if carrier is None:
            owner.remove_status(self, battle)
            return
        position = getattr(carrier, "_resolution_actual_position", carrier.position)
        if position is not None:
            self.last_position = position
            if not hasattr(owner, "_resolution_actual_position"):
                owner.position = position
        owner.banished = carrier.banished
        owner.banish_turns_remaining = carrier.banish_turns_remaining
        owner.banish_return_position = self.last_position

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        if ctx.unit.unit_id == self.carrier_id and not ctx.cancelled:
            self.sync_linked_state(battle)

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if destroyed_unit.unit_id == self.carrier_id and self.owner is not None:
            self.owner.remove_status(self, battle)

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        owner.__dict__.pop("attached_to_unit_id", None)
        owner.cannot_move = any("cannot_move" in getattr(status, "provided_flags", ())
                                or getattr(status, "flag_name", "") == "cannot_move"
                                for status in owner.statuses if status is not self)
        if not owner.alive:
            return
        carrier = battle.units.get(self.carrier_id)
        origin = ((carrier.position if carrier is not None else None)
                  or getattr(carrier, "last_position", None)
                  or self.last_position or owner.position)
        if origin is None:
            return
        owner.banish_return_position = origin
        options = battle.respawn_options_for(owner)
        if options:
            owner.position, owner.banished = options[0], False
        else:
            owner.position, owner.banished = origin, True
            battle.log_public_event(f"{owner.name} 脱离附身，等待合法落格。", source=owner)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        result = super().to_public_dict(battle)
        result["carrier_id"] = self.carrier_id
        return result


class DartPassThrough(Trait):
    def __init__(self) -> None:
        super().__init__("飞靶穿人", "普通移动可以穿过单位。")

    def grants_pass_through_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner


class DartAttachSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("dart_attach", "附身", "范内命中一名单位并附身；无视魔免、破魔、不可回避。",
                         target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if unit is not actor and unit.alive and unit.position is not None
                and not unit.banished and not getattr(unit, "is_terrain", False)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        choices = self.targets(battle, actor)
        if not choices:
            return False, "飞靶范内没有可附身单位。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                unit.unit_id for unit in choices}:
            return False, "飞靶附身目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in choices for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in choices],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        unit = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [unit] if unit is not None else []

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        unit = battle.units.get(str(payload.get("target_unit_id") or ""))
        if unit not in self.targets(battle, actor) or actor.get_status("飞靶附身") is not None:
            return -1000.0
        return (105.0 if unit.player_id != actor.player_id else -1000.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return
        recipient = battle.effect_recipient(target)
        check = battle.validate_target(
            actor, recipient, action_name=self.name, is_skill=True,
            is_hostile=recipient.player_id != actor.player_id,
            ignore_shield=True, ignore_magic_immunity=True, cannot_evade=True,
            tags={"skill", self.code},
        )
        if check.cancelled:
            battle.log_public_event(check.reason, source=actor, target=recipient)
            return
        old = actor.get_status("飞靶附身")
        if old is not None:
            actor.remove_status(old, battle)
        attached = AttachedDart(recipient.unit_id)
        actor.add_status(attached, source=actor)
        attached.sync_linked_state(battle)
        for other in list(battle.all_units()):
            if (other is not actor and other.alive and other.hero_code == actor.hero_code
                    and other.summoner_id == actor.summoner_id):
                other.current_hp = 0
                other.alive = False
                other._destroying_source_unit_id = actor.unit_id
        battle.cleanup_dead_units()
        battle.log_public_event(f"{actor.name} 附身于 {recipient.name}，其他同源飞靶破坏。",
                                source=actor, target=recipient)


class FlyingDart(AbstractHero):
    hero_code = "dart_thrower_dart"
    hero_name = "飞靶"
    role = "召唤物"
    attribute = "风"
    race = "灵体"
    level = 1
    base_stats = Stats(attack=0, defense=999, speed=6, attack_range=2, mana=0)
    stat_minimums = {"attack": 0.0}
    raw_skill_text = "附身（无视魔免；破魔；无法被回避）"
    raw_trait_text = "魔免；可穿人；守无限；可被击破"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.magic_immunity = True

    def build_skills(self) -> list[Skill]:
        return [DartAttachSkill()]

    def build_traits(self) -> list[Trait]:
        return [DartPassThrough()]


class SummonDartSkill(SummonFollowerSkill):
    public_summon_type = FlyingDart

    def __init__(self) -> None:
        super().__init__()
        self.code = "summon_dart"
        self.name = "飞靶"
        self.description = "每本人轮最多两次；在外邻合法格召唤飞靶，同源在场最多两只。"
        self.max_uses_per_turn = 2

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if len(_living_darts(battle, actor)) >= 2:
            return []
        body = set(battle.unit_cells(actor))
        probe = FlyingDart(actor.player_id)
        return sorted((cell for cell in set(square_around_cells(battle, body, 1)) - body
                       if battle.can_place_unit(probe, cell)), key=lambda cell: (cell.y, cell.x))

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if any(dart.get_status("飞靶附身") is not None
               for dart in _living_darts(battle, actor)):
            return -1000.0
        return super().ai_payload_value(battle, actor, payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell in self.destinations(battle, actor):
            battle.summon_unit(FlyingDart(actor.player_id), cell, summoner=actor)


class DartRiftExhaustion(FlagStatus):
    def __init__(self) -> None:
        super().__init__("伪装裂隙后摇", "cannot_move",
                         description="本本人轮不能移动或使用位移技能。",
                         duration=1, tick_scope="owner_turn_end")

    def prevents_movement(self) -> bool:
        return True

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        return (True, "裂隙后摇期间不能使用位移技能。") if skill.is_displacement_skill else (False, "")


class DartRiftProtection(StatusEffect):
    provided_flags = ("magic_immunity", "physical_immunity")

    def __init__(self) -> None:
        super().__init__("伪装裂隙无敌", "至下个本人轮开始前魔免、物免；随后该轮不能位移。",
                         duration=1, tick_scope="owner_turn_start")

    def bind(self, owner: Unit) -> DartRiftProtection:
        super().bind(owner)
        owner.magic_immunity = True
        return self

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and owner.alive:
            owner.magic_immunity = any("magic_immunity" in getattr(status, "provided_flags", ())
                                       for status in owner.statuses if status is not self)
            owner.add_status(DartRiftExhaustion(), source=owner)


class DartRiftSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("dart_rift", "伪装裂隙", "每2本人轮一次；至下本人轮开始前魔免、物免，随后一轮不能位移。",
                         cooldown_turns=2, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.has_status("伪装裂隙无敌"):
            return -1000.0
        threat = sum(1 for enemy in battle.enemy_units(actor.player_id)
                     if enemy.alive and enemy.position is not None and not enemy.banished
                     and battle.attack_target_allowed(enemy, actor)[0])
        return 16.0 + 34.0 * threat + (30.0 if actor.current_hp <= actor.max_health / 2 else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(DartRiftProtection(), source=actor)
        battle.log_public_event(f"{actor.name} 进入伪装裂隙，暂时魔免、物免。", source=actor)


class DartMarkedAttackTrait(Trait):
    def __init__(self) -> None:
        super().__init__("飞靶追猎", "可跨图普攻被同源飞靶附身的单位。")

    def marked(self, battle: Battle, actor: Unit, target: Unit) -> bool:
        return any(isinstance(status, AttachedDart) and status.carrier_id == target.unit_id
                   for dart in _living_darts(battle, actor) for status in dart.statuses)

    def allows_remote_basic_attack_target(self, battle: Battle, actor: Unit,
                                          target: Unit) -> bool:
        return actor is self.owner and self.marked(battle, actor, target)

    def ai_basic_attack_variant_payload(
        self, battle: Battle, actor: Unit, snapshot: dict[str, Any],
    ) -> dict[str, Any] | None:
        if actor is not self.owner or not any(
            action.get("kind") == "attack" and action.get("available")
            for action in snapshot.get("actions", [])
        ):
            return None
        candidates = sorted((target for target in battle.enemy_units(actor.player_id)
                             if target.alive and target.position is not None
                             and not target.banished and self.marked(battle, actor, target)),
                            key=lambda target: (-target.stat("attack"), target.unit_id))
        for target in candidates:
            for cell in battle.unit_cells(target):
                payload = {"type": "attack", "unit_id": actor.unit_id,
                           "target_unit_id": target.unit_id, "x": cell.x, "y": cell.y}
                if battle.attack_target_allowed(actor, target, payload=payload)[0]:
                    return payload
        return None


class DartNoChainTrait(Trait):
    def __init__(self) -> None:
        super().__init__("飞靶追击封锁", "普攻被同源飞靶附身的目标时，敌方不能连锁。")

    def blocks_target_reaction(self, battle: Battle, reactor: Unit,
                               queued_action: QueuedAction) -> bool:
        owner = self.owner
        marker = next((trait for trait in owner.traits if isinstance(trait, DartMarkedAttackTrait)), None) if owner else None
        return bool(owner is not None and queued_action.actor_id == owner.unit_id
                    and queued_action.action_type == "attack" and reactor.player_id != owner.player_id
                    and marker is not None
                    and any((target := battle.units.get(unit_id)) is not None
                            and marker.marked(battle, owner, target)
                            for unit_id in queued_action.target_unit_ids))


class DartRandomDamageTrait(Trait):
    def __init__(self) -> None:
        super().__init__("后命中飞镖", "普攻命中后公开掷六面骰，按骰面作为攻结算伤害。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and not ctx.is_skill and "attack" in ctx.tags and ctx.raw_damage is None:
            ctx.hit_power_resolver = self.resolve_hit_power

    @staticmethod
    def resolve_hit_power(battle: Battle, ctx: DamageContext) -> None:
        # Replace the attack stat with the die face, retaining this hit's modifiers.
        modifier = ctx.attack_power - ctx.source.stat("attack")
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            ctx.attack_power = 3.5 + modifier
            changes = ctx.forecast_attack_changes or ((0.0, 1.0),)
            ctx.forecast_attack_changes = tuple(
                (delta + face - 3.5, probability / 6)
                for delta, probability in changes for face in range(1, 7)
            )
            return
        face = battle.roll_die(6, action_name="飞镖客普攻伤害", beneficiary_player_id=ctx.source.player_id)
        ctx.attack_power = max(0.0, face + modifier)
        battle.log_public_event(f"{ctx.source.name} 命中后掷出 {face} 点，按攻 {ctx.attack_power:g} 结算普攻伤害。",
                                source=ctx.source, target=ctx.target)


class DartGambleSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("dart_gamble", "飞镖赌局",
                         "本场一次；同一普攻面积连续三击。前两击若将某受体击毙，则该受体因此技能的普攻伤害无效，本体破坏。",
                         max_uses_per_battle=1, target_mode="cell")
        self.damage_by_target: dict[str, float] = {}
        self.rebound_target_id: str | None = None

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return ordinary_attack_areas(battle, actor)

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_gamble_cells")
        if declared:
            return declared
        cells = battle.payload_positions(payload, "cells")
        key = {(cell.x, cell.y) for cell in cells}
        for pattern in self.patterns(battle, actor):
            if key == {(cell.x, cell.y) for cell in pattern}:
                return pattern
        raise ActionError("请选择当前普攻可选中的一个完整面积。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "当前没有可攻击的方向。"
        if payload and (payload.get("cells") or payload.get("declared_gamble_cells")):
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        return {"cells": positions_to_dict([cell for pattern in patterns for cell in pattern]),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "pattern_cells",
                              "patterns": [positions_to_dict(pattern) for pattern in patterns]}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen(battle, actor, payload), ignore=actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_gamble_cells": positions_to_dict(self.chosen(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            targets = self.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = -32.0
        for target in targets:
            if target.physical_immunity:
                continue
            defense = target.stat("defense")
            hits = tuple(target.damage_fraction_after_limits(battle.damage_rule.calculate_damage(face, defense))
                         for face in range(1, 7))
            # Group equal rolls. Only a lethal third hit keeps the damage.
            hp = target.current_hp
            blocked = target.total_shields() + target.dodge_charges
            outcomes = {amount: hits.count(amount) / 6 for amount in set(hits)}
            totals = {0.0: 1.0}
            risk = 0.0
            for segment in range(1, 3):
                if segment <= blocked:
                    continue
                next_totals: dict[float, float] = {}
                for subtotal, chance in totals.items():
                    for amount, weight in outcomes.items():
                        total = subtotal + amount
                        if total >= hp:
                            risk += chance * weight
                        else:
                            next_totals[total] = next_totals.get(total, 0.0) + chance * weight
                totals = next_totals
            expected = 0.0 if blocked >= 3 else sum(
                min(hp, total + amount) * chance * weight
                for total, chance in totals.items() for amount, weight in outcomes.items()
            )
            value += expected * (85.0 if target.player_id != actor.player_id else -180.0)
            value -= 220.0 * risk
        return value

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen(battle, actor, payload)
        self.damage_by_target.clear()
        self.rebound_target_id = None
        queue_repeated_basic_attacks(battle, actor, cells=cells, count=3,
                                     name=self.name, code=self.code)

    def on_final_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        action = battle.resolving_action
        if (ctx.source is not self.owner or "dart_gamble" not in ctx.tags
                or action is None or int(action.payload.get("segment_index") or 0) >= 3
                or ctx.raw_damage < ctx.target.current_hp or direct_scoring()
                or getattr(battle, "_ai_probe_active", False)):
            return
        previous = self.damage_by_target.get(ctx.target.unit_id, 0.0)
        if previous > 0:
            ctx.target.heal_fraction(previous)
        ctx.raw_damage = 0.0
        self.rebound_target_id = ctx.target.unit_id
        battle.log_public_event(f"{ctx.target.name} 在赌局尚有攻击次数时遭致命一击；其赌局普攻伤害无效。",
                                source=ctx.source, target=ctx.target)

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is not self.owner or "dart_gamble" not in ctx.tags:
            return
        if self.rebound_target_id == ctx.target.unit_id:
            self.rebound_target_id = None
            owner = self.owner
            if owner is not None and owner.alive:
                owner.current_hp = 0
                owner.alive = False
                owner._destroying_source_unit_id = ctx.target.unit_id
                battle.cleanup_dead_units()
            return
        if ctx.actual_damage > 0:
            self.damage_by_target[ctx.target.unit_id] = (
                self.damage_by_target.get(ctx.target.unit_id, 0.0) + ctx.actual_damage)
