"""R233: a rider who empowers a real allied dragon, then fights alone."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, HealContext, HeroUnit,
    Position, QueuedAction, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    KnockbackSkill, StatModifierStatus, payload_position, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.dragon_breath import RemoteDragonBreathSkill
from wujiang.tactical.heroes.mechanics.foundation import NaturalRecoveryTrait
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _dragon_hero(unit: Unit | None) -> bool:
    return bool(_present(unit) and isinstance(unit, HeroUnit)
                and not unit.is_summon and not unit.is_clone
                and unit.race in {"古龙", "飞龙"})


def _ridden_dragon(battle: Battle, rider: Unit) -> Unit | None:
    mount = battle.mounted_unit_for(rider)
    return mount if _dragon_hero(mount) and mount.player_id == rider.player_id else None


class DragonBloodMountField(BattleFieldEffect):
    """Stat and natural recovery benefits follow the real mounted pair."""

    def __init__(self, rider_id: str) -> None:
        super().__init__("龙血乘骑", "被本将乘骑的古龙或飞龙全能力+1并自然回复。")
        self.rider_id = rider_id
        self.source_unit_id = rider_id

    def mount(self, battle: Battle) -> Unit | None:
        rider = battle.units.get(self.rider_id)
        return _ridden_dragon(battle, rider) if _present(rider) and not rider.innate_traits_suppressed() else None

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        if unit is self.mount(battle) and stat_name in {"attack", "defense", "speed", "attack_range", "mana"}:
            return value + 1
        return value

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        mount = self.mount(battle)
        if mount is None or active_unit is not mount or direct_scoring() or getattr(battle, "_ai_probe_active", False):
            return
        gained = mount.gain_mana(1)
        battle.heal(HealContext(source=mount, target=mount, amount=0.25,
                                action_name="龙血乘骑自然回复"))
        if gained:
            battle.log_public_event(f"{mount.name} 因龙血乘骑自然回魔 {gained:g}。", source=mount)


class DragonBloodMountTrait(Trait):
    def __init__(self) -> None:
        super().__init__("龙血乘骑", "可通过重合移动乘骑己方古龙或飞龙武将；被骑龙全能力+1并自然回复。")
        self.field: DragonBloodMountField | None = None

    def can_mount_unit(self, battle: Battle, rider: Unit, mount: Unit) -> bool:
        current_rider = battle.rider_for(mount)
        return bool(rider is self.owner and _dragon_hero(mount)
                    and mount.player_id == rider.player_id
                    and (current_rider is None or current_rider is rider))

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = DragonBloodMountField(self.owner.unit_id)
        battle.add_field_effect(self.field, source=self.owner)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.field in battle.field_effects:
            battle.remove_field_effect(self.field)
        self.field = None

    def ai_normal_move_candidate_score(self, battle: Battle, destination: Position,
                                       profile: Any, score: float, shared: Any) -> float:
        rider = self.owner
        if rider is None or rider.mounted_on_unit_id:
            return score
        return score + (75.0 if any(self.can_mount_unit(battle, rider, unit)
                                     for unit in battle.units_at(destination, ignore=rider)) else 0.0)


def _straight_destination(origin: Position, cell: Position, distance: int) -> bool:
    dx, dy = cell.x - origin.x, cell.y - origin.y
    return max(abs(dx), abs(dy)) == distance and (dx == 0 or dy == 0 or abs(dx) == abs(dy))


def _crossed_units(battle: Battle, mount: Unit, destination: Position,
                   rider: Unit) -> tuple[list[Position], list[Unit]]:
    start = mount.position
    if start is None:
        return [], []
    dx = 0 if destination.x == start.x else (1 if destination.x > start.x else -1)
    dy = 0 if destination.y == start.y else (1 if destination.y > start.y else -1)
    intermediate = [start.offset(dx * n, dy * n)
                    for n in range(1, max(abs(destination.x - start.x),
                                           abs(destination.y - start.y)))]
    cells = list(dict.fromkeys(cell for anchor in intermediate
                               for cell in mount.footprint_cells_at(anchor)
                               if battle.in_bounds(cell)))
    targets = list(dict.fromkeys(unit for unit in battle.effect_units_at_cells(cells)
                                  if unit is not mount and unit is not rider and _present(unit)))
    return cells, targets


class WindRidingSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    is_displacement_skill = True
    moves_owner_on_use = True

    def __init__(self) -> None:
        super().__init__("wind_riding", "随风而行",
                         "每本人轮免费一次；令被骑的古龙/飞龙直线恰移动其当前速，穿过的双方其他单位各受3伤。",
                         mana_cost=0, max_uses_per_turn=1, target_mode="cell")

    def _destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        mount = _ridden_dragon(battle, actor)
        if mount is None or mount.position is None:
            return []
        distance = max(0, int(mount.stat("speed")))
        if distance == 0:
            return []
        return [cell for cell in battle.reachable_positions(
            mount, max_distance=distance, exact_distance=distance,
            straight_only=True, ignore_units=True)
            if _straight_destination(mount.position, cell, distance)]

    def _destination(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> Position:
        try:
            destination = payload_position(payload)
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("须指定飞龙直线移动的合法落格。") from exc
        if destination not in self._destinations(battle, actor):
            raise ActionError("飞龙无法恰好沿直线移动当前速的格数。")
        return destination

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self._destinations(battle, actor):
            return False, "须先乘骑己方古龙或飞龙，并有合法直线落格。"
        if payload and payload.get("x") is not None:
            try:
                self._destination(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        mount = _ridden_dragon(battle, actor)
        destinations = self._destinations(battle, actor)
        return {"cells": positions_to_dict(destinations), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [
                    {"pattern": [cell.to_dict()],
                     "destination_cells": positions_to_dict(_crossed_units(battle, mount, cell, actor)[0])}
                    for cell in destinations] if mount is not None else [],
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 1,
                              "patterns": [[cell.to_dict()] for cell in destinations]}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        mount = _ridden_dragon(battle, actor)
        return _crossed_units(battle, mount, self._destination(battle, actor, payload), actor)[0] if mount else []

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        mount = _ridden_dragon(battle, actor)
        return _crossed_units(battle, mount, self._destination(battle, actor, payload), actor)[1] if mount else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y, "cells": [cell.to_dict()]}
                for cell in self._destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            destination = self._destination(battle, actor, payload)
        except ActionError:
            return -1000.0
        mount = _ridden_dragon(battle, actor)
        _, targets = _crossed_units(battle, mount, destination, actor)
        value = 8.0
        for target in targets:
            if target.magic_immunity:
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(3, target.stat("defense")))
            value += damage * (130.0 if target.player_id != actor.player_id else -175.0)
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    @staticmethod
    def _resolve_crossing(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(str(queued.payload.get("crossed_unit_id") or ""))
        if not _present(target) or not set(battle.unit_cells(target)).intersection(queued.target_cells):
            return
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=3, is_skill=True,
            action_name=queued.display_name, tags={"skill", "wind_riding"}))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        mount = _ridden_dragon(battle, actor)
        if mount is None:
            raise ActionError("随风而行必须先乘骑己方古龙或飞龙。")
        destination = self._destination(battle, actor, payload)
        cells, targets = _crossed_units(battle, mount, destination, actor)
        battle.move_unit(mount, destination, via_skill=True, forced=True,
                         straight_only=True, ignore_units=True,
                         max_distance=int(mount.stat("speed")),
                         exact_distance=int(mount.stat("speed")), tags={self.code})
        for index, target in enumerate(targets, 1):
            target_cells = [cell for cell in cells if cell in battle.unit_cells(target)]
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"随风而行穿越第{index}击",
                effect_code="wind_riding_crossing", target_units=[target],
                target_cells=target_cells, include_cell_units=False,
                payload={"crossed_unit_id": target.unit_id},
                segment_index=index, segment_count=len(targets),
                effect_resolver=self._resolve_crossing)


class DragonStrikeGrowth(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("龙击觉醒", attack_delta=2, defense_delta=2,
                         speed_delta=2, range_delta=2,
                         description="攻、守、速、范永久+2；获得自然回复与两项龙技。")


class DragonStrikeSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    is_displacement_skill = True
    moves_owner_on_use = True

    def __init__(self) -> None:
        super().__init__("dragon_strike", "龙击",
                         "无己方古龙/飞龙武将时本场一次：身前四格3点破魔伤，移至第五格并永久觉醒。",
                         max_uses_per_battle=1, max_uses_per_turn=1, target_mode="cell")

    def _choices(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position]]]:
        if actor.position is None:
            return []
        choices = []
        reachable = set(battle.reachable_positions(
            actor, max_distance=5, exact_distance=5,
            straight_only=True, ignore_units=True))
        for dx, dy in ALL_DIRECTIONS:
            destination = actor.position.offset(dx * 5, dy * 5)
            if destination not in reachable:
                continue
            cells = [actor.position.offset(dx * n, dy * n) for n in range(1, 5)]
            if all(battle.in_bounds(cell) for cell in cells):
                choices.append((destination, cells))
        return choices

    def _choice(self, battle: Battle, actor: Unit,
                payload: dict[str, Any]) -> tuple[Position, list[Position]]:
        try:
            destination = payload_position(payload)
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("龙击必须选身前第五格落点。") from exc
        for choice in self._choices(battle, actor):
            if choice[0] == destination:
                return choice
        raise ActionError("龙击第五格没有合法落点。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if any(unit.player_id == actor.player_id and unit is not actor
               and _dragon_hero(unit) for unit in battle.all_units()):
            return False, "己方仍有古龙或飞龙武将，不能使用龙击。"
        if not self._choices(battle, actor):
            return False, "没有合法的第五格落点。"
        if payload and payload.get("x") is not None:
            try:
                self._choice(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self._choices(battle, actor)
        return {"cells": positions_to_dict([choice[0] for choice in choices]),
                "target_unit_ids": sorted({target.unit_id for _, cells in choices
                                           for target in battle.effect_units_at_cells(cells, ignore=actor)}),
                "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [
                    {"pattern": [destination.to_dict()],
                     "destination_cells": positions_to_dict(cells)}
                    for destination, cells in choices],
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 1,
                              "patterns": [[destination.to_dict()] for destination, _ in choices]}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self._choice(battle, actor, payload)[1]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self._choice(battle, actor, payload)[1], ignore=actor)

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": destination.x, "y": destination.y,
                 "cells": [destination.to_dict()]}
                for destination, _ in self._choices(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            destination, cells = self._choice(battle, actor, payload)
        except ActionError:
            return -1000.0
        value = 95.0 if not actor.has_status("龙击觉醒") else -60.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(3, target.stat("defense")))
            value += damage * (120.0 if target.player_id != actor.player_id else -160.0)
        nearby = sum(1 for unit in battle.enemy_units(actor.player_id)
                     if _present(unit) and battle.unit_distance_to_cell(unit, destination) <= 2)
        return value - nearby * 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    @staticmethod
    def _awaken(battle: Battle, actor: Unit) -> None:
        if actor.has_status("龙击觉醒"):
            return
        actor.add_status(DragonStrikeGrowth())
        actor.traits.append(NaturalRecoveryTrait().bind(actor))
        for skill in (RemoteDragonBreathSkill(), KnockbackSkill()):
            if skill.code not in actor.skill_map():
                actor.skills.append(skill.bind(actor))
        battle.log_public_event(f"{actor.name} 龙击觉醒，攻守速范各+2并获得自然回复与龙技。", source=actor)

    def _resolve_burst(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        if not _present(actor):
            return
        for target in list(battle.effect_units_at_cells(queued.target_cells, ignore=actor)):
            if not _present(target):
                continue
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=3, is_skill=True,
                ignore_shield=True, action_name="龙击", tags={"skill", "dragon_strike"}))
        destination = battle.payload_positions(queued.payload, "dragon_strike_landing")
        if not destination or not _present(actor):
            return
        if not battle.can_place_unit(actor, destination[0], ignore=actor, mover=actor):
            battle.log_public_event(f"{actor.name} 龙击落点在连锁后被占据，无法完成位移。", source=actor)
            return
        battle.move_unit(actor, destination[0], via_skill=True, forced=True,
                         straight_only=True, ignore_units=True,
                         max_distance=5, exact_distance=5, tags={self.code})
        self._awaken(battle, actor)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destination, cells = self._choice(battle, actor, payload)
        battle.queue_skill_effect_action(
            actor=actor, display_name="龙击四格", effect_code="dragon_strike_burst",
            target_units=battle.effect_units_at_cells(cells, ignore=actor),
            target_cells=cells, include_cell_units=False,
            payload={"dragon_strike_landing": positions_to_dict([destination])},
            effect_resolver=self._resolve_burst)
