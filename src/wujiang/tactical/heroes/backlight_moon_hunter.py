"""R088 Backlight Moon Hunter: each ability owns its battle and AI contract."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Unit,
)
from wujiang.tactical.heroes.common import (
    PassiveProtectionSkill, StatModifierStatus, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient
from wujiang.tactical.prediction import direct_scoring, forecasting_active


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


class MoonHunterTargetSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError(f"{self.name}需要选择当前范内的敌方单位。")
        return target

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "当前范内没有可选敌人。"
        if payload and payload.get("target_unit_id"):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.selected(battle, actor, payload)]

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


def _needle_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("victim_id") or ""))
    if not _present(actor) or not _present(target):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"),
        is_skill=True, action_name="导弹针", tags={"skill", "moon_missile_needle"},
    ))


class MoonMissileNeedleSkill(MoonHunterTargetSkill):
    def __init__(self) -> None:
        super().__init__("moon_missile_needle", "导弹针",
                         "本人轮首次免费、之后每次2魔；后端公开等概率抽1至5次独立攻击。",
                         mana_cost=2, target_mode="enemy")

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        self.sync_turn_scope(battle)
        return 0.0 if self.uses_this_turn == 0 else 2.0

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if target.magic_immunity:
            return -1000.0
        damage = max(0.0, battle.damage_rule.calculate_damage(
            actor.stat("attack"), target.stat("defense")))
        if damage <= 0 and target.total_shields() <= 0:
            return -1000.0
        return min(target.current_hp, damage * 3.0) * 105.0 + min(3, target.total_shields()) * 14.0 - (
            0.0 if self.uses_this_turn == 0 else 24.0)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected(battle, actor, payload)
        count = (3 if direct_scoring() or (getattr(battle, "_ai_probe_active", False)
                                     and not forecasting_active())
                 else battle.roll_die(5, action_name="导弹针攻击次数", beneficiary_player_id=actor.player_id))
        battle.log_public_event(f"{actor.name} 的导弹针本次攻击 {count} 下。", source=actor, target=target)
        for index in range(1, count + 1):
            battle.queue_skill_effect_action(
                actor=actor, display_name=self.name, effect_code="moon_missile_needle_hit",
                effect_resolver=_needle_hit, payload={"victim_id": target.unit_id},
                target_units=[target], target_cells=battle.unit_cells(target),
                include_cell_units=False, segment_index=index, segment_count=count,
            )


class MoonSlideWeakness(StatusEffect):
    def __init__(self) -> None:
        super().__init__("利刃滑行削守", "本实际回合守-1，最低1。",
                         duration=1, tick_scope="any_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - 1.0) if stat_name == "defense" else value


def _slide_weakness(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("victim_id") or ""))
    if not _present(actor) or not _present(target):
        return
    recipient = piercing_nondamage_recipient(
        battle, actor, target, action_name="利刃滑行", code="moon_blade_slide")
    if recipient is not None:
        recipient.add_status(MoonSlideWeakness(), source=actor)
        battle.log_public_event(f"{recipient.name} 被利刃滑行穿过，本轮守-1。",
                                source=actor, target=recipient)


class MoonBladeSlideSkill(Skill):
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("moon_blade_slide", "利刃滑行",
                         "每本人轮一次；恰移动5格，可穿人，真实穿过的双方单位本轮破魔守-1。",
                         max_uses_per_turn=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor) or actor.cannot_move:
            return []
        return battle.reachable_positions(actor, max_distance=5, exact_distance=5,
                                          ignore_units=True)

    def route(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        try:
            destination = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("请选择合法的五格滑行落点。") from exc
        if destination not in self.destinations(battle, actor):
            raise ActionError("利刃滑行须恰好移动5格并落在空格。")
        explicit = battle.payload_positions(payload, "path")
        if explicit:
            return battle.explicit_path(actor, explicit, max_distance=5,
                                        exact_distance=5, ignore_units=True)
        return battle.find_path(actor, destination, max_distance=5,
                                exact_distance=5, ignore_units=True)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.destinations(battle, actor):
            return False, "没有合法的五格滑行落点。"
        if payload and payload.get("x") is not None:
            try:
                self.route(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        destinations = self.destinations(battle, actor)
        routes = [(destination, battle.find_path(actor, destination, max_distance=5,
                                                 exact_distance=5, ignore_units=True))
                  for destination in destinations]
        return {"cells": positions_to_dict(destinations), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [
                    {"pattern": [destination.to_dict()], "destination_cells": positions_to_dict(route[1:])}
                    for destination, route in routes]}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.route(battle, actor, payload)[1:]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return list(dict.fromkeys(battle.path_crossing_units(actor, self.route(battle, actor, payload))))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y}
                for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            path = self.route(battle, actor, payload)
        except ActionError:
            return -1000.0
        victims = dict.fromkeys(battle.path_crossing_units(actor, path))
        score = sum((28.0 if target.player_id != actor.player_id else -40.0)
                    for target in victims if not target.magic_immunity and target.stat("defense") > 1)
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id) if _present(enemy)]
        distance_before = min((battle.distance_between_units(actor, enemy) for enemy in enemies), default=5)
        distance_after = min((path[-1].distance_to(enemy.position) for enemy in enemies), default=5)
        return score + (distance_before - distance_after) * 4.0 - 10.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        path = self.route(battle, actor, payload)
        victims = list(dict.fromkeys(battle.path_crossing_units(actor, path)))
        battle.move_unit(actor, path[-1], via_skill=True, ignore_units=True,
                         max_distance=5, exact_distance=5, path=path[1:], tags={self.code})
        for target in victims:
            if _present(target):
                battle.queue_skill_effect_action(
                    actor=actor, display_name="利刃滑行削守", effect_code="moon_slide_weakness",
                    effect_resolver=_slide_weakness, payload={"victim_id": target.unit_id,
                                                              "ignore_shield": True},
                    target_units=[target], target_cells=battle.unit_cells(target),
                    include_cell_units=False,
                )


class MoonLockStatus(StatusEffect):
    def __init__(self, hunter_id: str) -> None:
        super().__init__("逆光锁定", "不能回避指定猎手来源的普攻或技能。")
        self.hunter_id = hunter_id

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        pending = battle.pending_chain
        if (actor is self.owner and pending is not None
                and pending.queued_action.actor_id == self.hunter_id
                and (skill.code == "evasion" or "回避" in skill.name)):
            return True, "逆光锁定：不能回避该猎手的攻击或技能。"
        return False, ""


class MoonLockOnSkill(MoonHunterTargetSkill):
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("moon_lock_on", "锁定",
                         "本场一次；当前范内无伤破魔且不可回避，目标此后不能回避本将的攻击或技能。",
                         max_uses_per_battle=1, target_mode="enemy")

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {**super().queued_payload_metadata(battle, actor, payload),
                "cannot_evade": True, "ignore_shield": True}

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if target.magic_immunity or any(isinstance(status, MoonLockStatus)
                                        and status.hunter_id == actor.unit_id for status in target.statuses):
            return -1000.0
        evasion = sum(skill.code == "evasion" or "回避" in skill.name for skill in target.action_skills())
        return 25.0 + 24.0 * evasion + target.dodge_charges * 12.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected(battle, actor, payload)
        recipient = piercing_nondamage_recipient(
            battle, actor, target, action_name=self.name, code=self.code, cannot_evade=True)
        if recipient is not None:
            recipient.add_status(MoonLockStatus(actor.unit_id), source=actor)
            battle.log_public_event(f"{recipient.name} 被 {actor.name} 锁定。", source=actor, target=recipient)


class MoonTransformStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("逆光变形", attack_delta=1, defense_delta=-1, speed_delta=-1,
                         range_delta=2, description="攻+1、守-1、速-1、范+2。")


class MoonTransformSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("moon_transform", "变形",
                         "本人轮初开关，每本人轮一次；开启时攻+1、守-1、速-1、范+2。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.move_used or actor.attacks_used:
            return False, "变形只能在本人回合开始时开关。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.has_status("逆光变形"):
            return 26.0 if actor.current_hp <= 0.5 else -20.0
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id) if _present(enemy)]
        newly_reachable = sum(actor.targeting_range() < battle.distance_between_units(actor, enemy)
                              <= actor.targeting_range() + 2 for enemy in enemies)
        threatened = sum(battle.distance_between_units(actor, enemy) <= 2 for enemy in enemies)
        return 16.0 + newly_reachable * 26.0 - threatened * 22.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        old = actor.get_status("逆光变形")
        if old is not None:
            actor.remove_status(old, battle)
        else:
            actor.add_status(MoonTransformStatus(), source=actor)


def _spiked_retaliation(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("victim_id") or ""))
    if not _present(actor) or not _present(target):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"),
        is_skill=True, action_name="尖刺护盾反刺", tags={"skill", "moon_spiked_shield"},
    ))


class MoonSpikedShieldSkill(PassiveProtectionSkill):
    shield_amount = 1

    def __init__(self) -> None:
        super().__init__()
        self.code = "moon_spiked_shield"
        self.name = "尖刺护盾"
        self.description = "被动；费1魔，本人轮最多2次；保护自身免一次攻击或技能并反刺来源。"
        self.max_uses_per_turn = 2

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        target = battle.units.get(queued_action.actor_id)
        super().react(battle, actor, payload, queued_action)
        if _present(target) and target.player_id != actor.player_id:
            battle.queue_skill_effect_action(
                actor=actor, display_name="尖刺护盾反刺", effect_code="moon_spiked_retaliation",
                effect_resolver=_spiked_retaliation, payload={"victim_id": target.unit_id},
                target_units=[target], target_cells=battle.unit_cells(target),
                include_cell_units=False,
            )

    def ai_reaction_score(self, context: Any) -> float:
        attacker = context.battle.units.get(context.queued_action.actor_id)
        retaliate = (max(0.0, context.battle.damage_rule.calculate_damage(
            context.actor.stat("attack"), attacker.stat("defense"))) * 75.0
                     if _present(attacker) and attacker.player_id != context.actor.player_id else 0.0)
        return context.threat(context.proxy_target()) + retaliate - 18.0
