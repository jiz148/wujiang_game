"""R106 rules that are independent of the unresolved ultimate-use count."""

from __future__ import annotations

from typing import Any

from dataclasses import dataclass

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.hell_dog_hunter import HellTeleportSkill
from wujiang.tactical.prediction import direct_scoring


class TimeJumpSkill(HellTeleportSkill):
    """Choose a legal landing before two public independent coin flips."""

    ai_enemy_impact_requirement = False
    ai_pure_movement = True
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "time_jump"
        self.name = "时间跳跃"
        self.description = "每本人轮最多三次；选择全场合法落格并公开掷两枚硬币，双正才瞬移。"
        self.max_uses_per_battle = None
        self.max_uses_per_turn = 3

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            # Candidate scoring already weights a successful landing by 1/4.
            return
        first = battle.roll_chance(0.5, action_name="时间跳跃第一枚硬币",
                                   beneficiary_player_id=actor.player_id)
        second = battle.roll_chance(0.5, action_name="时间跳跃第二枚硬币",
                                    beneficiary_player_id=actor.player_id)
        battle.log_public_event(
            f"{actor.name} 时间跳跃掷出{'正' if first else '反'}、{'正' if second else '反'}。",
            source=actor,
        )
        if not first or not second:
            return
        # A reaction can occupy the preselected landing after declaration.
        destination = payload_position(payload)
        if destination not in self.available_cells(battle, actor):
            battle.log_public_event(f"{actor.name} 的时间跳跃落格已被占用，瞬移落空。", source=actor)
            return
        battle.move_unit(actor, destination, via_skill=True, allow_anywhere=True,
                         max_distance=max(battle.width, battle.height), tags={self.code})
        battle.log_public_event(f"{actor.name} 时间跳跃至 ({destination.x},{destination.y})。", source=actor)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.available_cells(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.available_cells(battle, actor)]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.position is None:
            return -1000.0
        try:
            destination = payload_position(payload)
        except (ActionError, ValueError, TypeError, KeyError):
            return -1000.0
        if destination not in self.available_cells(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished and unit.position is not None]
        if not enemies:
            return -1000.0

        def danger(cell: Position) -> float:
            return sum(max(0.0, enemy.stat("attack") - actor.stat("defense") + 1.0)
                       for enemy in enemies
                       if battle.unit_distance_to_cell(enemy, cell)
                       <= enemy.normal_move_distance() + enemy.targeting_range())

        before = min(battle.unit_distance_to_cell(enemy, actor.position) for enemy in enemies)
        after = min(battle.unit_distance_to_cell(enemy, destination) for enemy in enemies)
        advance = max(0.0, before - after - actor.normal_move_distance()) * 13.0
        retreat = max(0.0, danger(actor.position) - danger(destination)) * 30.0
        # Only one of four equally likely two-coin outcomes relocates the actor.
        return (advance + retreat) * 0.25 - 4.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_move_score(self, context: AISkillScoreContext, base_score: float,
                      destination: Position) -> float:
        return self.ai_payload_value(context.battle, context.actor,
                                     {"x": destination.x, "y": destination.y})


class TimeWalkerNextTurnLock(StatusEffect):
    """The next owner attack turn is lost; reactions before it remain legal."""

    def __init__(self) -> None:
        super().__init__("时间行者失能", "下个本人进攻回合不能行动。")
        self.activated = False

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner is not None:
            self.activated = True
            self.flag_name = "cannot_act"
            self.owner.cannot_move = True
            self.owner.cannot_attack = True
            self.owner.cannot_use_skills = True
            self.owner.turn_ready = False

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.activated and self.owner is not None:
            self.owner.remove_status(self, battle)

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None and self.activated:
            owner = self.owner
            flags = {getattr(status, "flag_name", "")
                     for status in owner.statuses if status is not self}
            owner.cannot_move = bool(flags & {"cannot_move", "cannot_act"})
            owner.cannot_attack = owner.is_clone or bool(flags & {"cannot_attack", "cannot_act"})
            owner.cannot_use_skills = owner.is_clone or bool(flags & {"cannot_use_skills", "cannot_act"})


class TimeWalkerDamageLockTrait(Trait):
    def __init__(self) -> None:
        super().__init__("伤后失能", "每次实际伤害一名单位后，公开1/2判定使其下个本人进攻回合不能行动。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        target = ctx.target
        if (owner is None or ctx.source is not owner or ctx.actual_damage <= 0
                or not target.alive or target is owner):
            return
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            return
        if not battle.roll_chance(0.5, action_name="时间行者伤后失能判定",
                                  beneficiary_player_id=owner.player_id):
            return
        if not any(isinstance(status, TimeWalkerNextTurnLock) and not status.activated
                   for status in target.statuses):
            target.add_status(TimeWalkerNextTurnLock(), source=owner)
            battle.log_public_event(f"{target.name} 受时间行者影响，下个本人回合不能行动。",
                                    source=owner, target=target)


@dataclass(frozen=True)
class TimeWalkerMoment:
    position: Position
    hp: float
    mana: float


class TimeRewindSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_unit_is_anchor = True
    requires_direct_unit_target_line = False
    is_displacement_skill = True

    def moves_owner_on_use(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any] | None) -> bool:
        return False

    def __init__(self) -> None:
        super().__init__("time_rewind", "时间回硕",
                         "大招：本场最多三次，令一名己方单位的位置、血、魔回到本次己方行动轮开始时；不回溯其他状态。",
                         max_uses_per_battle=3, target_mode="ally")
        self.turn_number: int | None = None
        self.moments: dict[str, TimeWalkerMoment] = {}

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        owner = self.owner
        if (owner is None or not owner.alive or owner.banished
                or active_unit.player_id != owner.player_id):
            return
        self.turn_number = battle.turn_number
        self.moments = {
            unit.unit_id: TimeWalkerMoment(unit.position, unit.current_hp, unit.current_mana)
            for unit in battle.player_units(owner.player_id)
            if unit.alive and not unit.banished and unit.position is not None
        }

    def moment_for(self, battle: Battle, unit: Unit) -> TimeWalkerMoment | None:
        if self.turn_number != battle.turn_number:
            return None
        return self.moments.get(unit.unit_id)

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id)
                if unit.alive and not unit.banished and unit.position is not None
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and (moment := self.moment_for(battle, unit)) is not None
                and (unit.position == moment.position
                     or battle.can_place_unit(unit, moment.position, ignore=unit, mover=unit))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "本轮初没有可合法回溯的己方单位。"
        if payload and payload.get("target_unit_id") and all(
                unit.unit_id != payload["target_unit_id"] for unit in targets):
            return False, "请选择有本轮初记录且原格可落下的己方单位。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for target in targets
                                             for cell in battle.unit_cells(target)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        unit = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [unit] if unit is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "target_unit_id": unit.unit_id}
                for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        unit = battle.units.get(str(payload.get("target_unit_id") or ""))
        if unit not in self.targets(battle, actor):
            return -1000.0
        moment = self.moment_for(battle, unit)
        if moment is None:
            return -1000.0
        hp_gain = max(0.0, min(moment.hp, unit.max_health) - unit.current_hp)
        hp_loss = max(0.0, unit.current_hp - moment.hp)
        mana_gain = max(0.0, min(moment.mana, unit.max_mana()) - unit.current_mana)
        mana_loss = max(0.0, unit.current_mana - moment.mana)
        value = hp_gain * 125.0 + mana_gain * 25.0 - hp_loss * 150.0 - mana_loss * 30.0
        if unit.position != moment.position:
            enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                       if enemy.alive and not enemy.banished and enemy.position is not None]
            if enemies:
                current = min(battle.unit_distance_to_cell(enemy, unit.position) for enemy in enemies)
                prior = min(battle.unit_distance_to_cell(enemy, moment.position) for enemy in enemies)
                value += (prior - current) * (18.0 if unit.current_hp <= 0.5 else 6.0)
        return value - 30.0 if value > 0 else -1000.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target is None or target not in self.targets(battle, actor):
            battle.log_public_event(f"{actor.name} 的时间回硕对象已无法合法回溯。", source=actor)
            return
        moment = self.moment_for(battle, target)
        if moment is None:
            return
        if target.position != moment.position:
            try:
                battle.move_unit(target, moment.position, via_skill=True, forced=True,
                                 allow_anywhere=True, tags={self.code, "movement"})
            except ActionError:
                battle.log_public_event(f"{target.name} 无法返回本轮初位置，时间回硕未生效。",
                                        source=actor, target=target)
                return
        target.current_hp = min(target.max_health, moment.hp)
        target.current_mana = min(target.max_mana(), moment.mana)
        battle.log_public_event(
            f"{target.name} 的位置、血与魔回到本次己方行动轮开始时。",
            source=actor, target=target,
        )
