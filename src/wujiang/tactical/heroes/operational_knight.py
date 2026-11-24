"""R261 作战骑士: seize a mount, dismount its rider, then conduct a leap."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HeroUnit, Position, QueuedAction,
    Skill, Stats, StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import StatModifierStatus, payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.li import ChainPullSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.mechanics.status_replacement import replace_status_by_name


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class IronHorseRideTrait(Trait):
    def __init__(self) -> None:
        super().__init__("铁皮马可乘骑", "己方单格单位可通过移动重合乘骑。")

    def can_be_mounted_by(self, battle: Battle, mount: Unit, rider: Unit) -> bool:
        return (mount is self.owner and _present(mount) and _present(rider)
                and mount.player_id == rider.player_id
                and len(battle.unit_cells(rider)) == 1 and battle.rider_for(mount) in (None, rider))


class OperationalIronHorse(AbstractHero):
    hero_code = "operational_iron_horse"
    hero_name = "铁皮马"
    role = "坐骑"
    attribute = "土"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=1, defense=5, speed=5, attack_range=1, mana=0)
    footprint_width = 1
    footprint_height = 2
    raw_skill_text = ""
    raw_trait_text = "可乘骑"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.is_mount = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [IronHorseRideTrait()]


class IronHorseSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("iron_horse", "铁皮马", "在当前位置召唤守5速5的1×2铁皮马并乘骑。",
                         target_mode="self")

    @staticmethod
    def _horse(actor: Unit) -> OperationalIronHorse:
        horse = OperationalIronHorse(actor.player_id)
        horse.summoner_id = actor.unit_id
        horse.mount_owner_id = actor.unit_id
        horse.can_act_on_entry_turn = True
        horse.turn_ready = True
        return horse

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if battle.mounted_unit_for(actor) is not None:
            return False, "已经在乘骑中。"
        if any(_present(unit) and unit.summoner_id == actor.unit_id
               and unit.hero_code == OperationalIronHorse.hero_code for unit in battle.all_units()):
            return False, "铁皮马仍在场上。"
        if actor.position is None or not battle.can_place_unit(self._horse(actor), actor.position):
            return False, "当前位置无法召唤铁皮马。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 65.0 if self.can_use(battle, actor, payload)[0] else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("铁皮马召唤位置已失效。")
        horse = self._horse(actor)
        battle.summon_unit(horse, actor.position, summoner=actor)
        battle.set_mounted_state(actor, horse)


class OperationalRiderTargetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("骑手直击", "普攻和技能可直接以坐骑上的骑手为受体，命中该骑手时破魔。")

    def can_attack_mounted_rider_directly(self, battle: Battle, actor: Unit) -> bool:
        return actor is self.owner

    def can_skill_target_mounted_rider_directly(
        self, battle: Battle, actor: Unit, skill: Skill
    ) -> bool:
        return actor is self.owner

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any]) -> dict[str, Any]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if actor is not self.owner or target is None or not target.mounted_on_unit_id:
            return {}
        return {"attack_mounted_rider_directly": True, "ignore_shield": True,
                "attack_tags": [*payload.get("attack_tags", []), "attack_mounted_rider_directly"]}

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.actor is self.owner and ctx.target.mounted_on_unit_id:
            ctx.ignore_shield = True

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and ctx.target.mounted_on_unit_id:
            ctx.ignore_shield = True


class CapturedMount(StatusEffect):
    """Control changes only while the knight is physically riding this mount."""

    def __init__(self, actor: Unit, mount: Unit) -> None:
        super().__init__("乘骑之王夺控", "骑士骑乘期间改控；下马即归还。")
        self.knight_id = actor.unit_id
        self.original_control = (
            mount.player_id, getattr(mount, "controller_hero_id", None),
            getattr(mount, "owner_seat_id", None),
            getattr(mount, "preserved_turn_slot_id", None),
        )
        self.granted_control = (actor.player_id, battle_controller_id(actor))

    def sync_linked_state(self, battle: Battle) -> None:
        mount = self.owner
        knight = battle.units.get(self.knight_id)
        if mount is not None and self in mount.statuses and (
                not _present(mount) or not _present(knight)
                or knight.mounted_on_unit_id != mount.unit_id):
            mount.remove_status(self, battle)

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        if ctx.unit.unit_id == self.knight_id:
            self.sync_linked_state(battle)

    def on_removed(self, battle: Battle) -> None:
        mount = self.owner
        if mount is None or not mount.alive:
            return
        if (mount.player_id, getattr(mount, "controller_hero_id", None)) != self.granted_control:
            return
        (mount.player_id, mount.controller_hero_id, mount.owner_seat_id,
         mount.preserved_turn_slot_id) = self.original_control
        battle.log_public_event(f"{mount.name} 脱离乘骑之王，归还原控制方。", target=mount)


def battle_controller_id(unit: Unit) -> str | None:
    return getattr(unit, "controller_hero_id", None) or unit.unit_id


class KingOfRidingSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("king_of_riding", "乘骑之王",
                         "每2本人轮一次；破魔夺取范内可乘骑的敌方非武将坐骑并乘骑，原骑手选择周围落格。",
                         cooldown_turns=2, target_mode="unit")

    @staticmethod
    def eject_cells(battle: Battle, mount: Unit, rider: Unit) -> list[Position]:
        body = set(battle.unit_cells(mount))
        return [cell for cell in square_around_cells(battle, list(body), radius=1)
                if cell not in body and battle.can_place_unit(rider, cell, ignore=rider, mover=rider)]

    def valid_mounts(self, battle: Battle, actor: Unit) -> list[Unit]:
        if actor.position is None:
            return []
        mounts = []
        for mount in battle.enemy_units(actor.player_id):
            if (not _present(mount) or not mount.is_mount
                    or (isinstance(mount, HeroUnit) and not mount.is_summon and not mount.is_clone)
                    or not battle.unit_can_be_selected(mount, actor=actor)[0]
                    or not battle.unit_target_in_range_and_line(actor, mount, actor.targeting_range())):
                continue
            rider = battle.rider_for(mount)
            if rider is not None and (rider.direct_effects_blocked()
                                      or not self.eject_cells(battle, mount, rider)):
                continue
            mounts.append(mount)
        return mounts

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        mounts = self.valid_mounts(battle, actor)
        if not mounts:
            return False, "范内没有可夺取且可合法驱逐骑手的敌方坐骑。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                mount.unit_id for mount in mounts}:
            return False, "请选择合法的敌方非武将坐骑。"
        return True, ""

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        mounts = self.valid_mounts(battle, actor)
        return {"cells": positions_to_dict(cell for mount in mounts for cell in battle.unit_cells(mount)),
                "target_unit_ids": [mount.unit_id for mount in mounts],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": mount.unit_id} for mount in self.valid_mounts(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        mount = battle.units.get(str(payload.get("target_unit_id") or ""))
        if mount not in self.valid_mounts(battle, actor) or mount.magic_immunity:
            return -1000.0
        return 85.0 + 9.0 * mount.stat("speed") + (35.0 if battle.rider_for(mount) else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if context.get("king_of_riding_eject") != actor.unit_id or self.owner is None:
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (AttributeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        danger = sum(25.0 for unit in enemies
                     if battle.unit_distance_to_cell(unit, cell)
                     <= unit.targeting_range() + unit.normal_move_distance())
        return -danger - min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=8)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        mount = battle.resolve_declared_target_unit(actor, payload)
        if mount not in self.valid_mounts(battle, actor):
            battle.log_public_event(f"{actor.name} 的夺骑目标已经失效。", source=actor)
            return
        assert mount is not None
        target_ctx = battle.validate_target(actor, mount, action_name=self.name,
                                            is_skill=True, is_hostile=True,
                                            ignore_shield=True, damage_target=False)
        if target_ctx.cancelled:
            battle.log_public_event(target_ctx.reason, source=actor, target=mount)
            return
        rider = battle.rider_for(mount)
        if rider is not None:
            cells = self.eject_cells(battle, mount, rider)
            options = [f"{cell.x},{cell.y}" for cell in cells]
            selected = battle.optional_position_choice(
                rider, options, action_name="乘骑之王：原骑手选择周围落格",
                kind="required_placement",
                choice_context={"source_unit_id": actor.unit_id,
                                "king_of_riding_eject": rider.unit_id,
                                "placement_cells": positions_to_dict(cells)},
            )
            if selected not in options:
                raise ActionError("原骑手必须选择合法的周围落格。")
            x, y = (int(part) for part in selected.split(",", 1))
            battle.move_unit(rider, Position(x, y), via_skill=True, forced=True,
                             allow_anywhere=True, tags={self.code})
            if rider.position != Position(x, y):
                battle.log_public_event("原骑手未能离开坐骑，夺控未发生。", source=actor, target=rider)
                return
        status = CapturedMount(actor, mount)
        battle.transfer_unit_control(mount, actor)
        battle.set_mounted_state(actor, mount)
        landing = min(battle.unit_cells(mount),
                      key=lambda cell: actor.position.distance_to(cell) if actor.position else 0)
        if actor.position != landing:
            battle.move_unit(actor, landing, via_skill=True, forced=True,
                             allow_anywhere=True, tags={self.code})
        mount.add_status(status, source=actor)
        battle.log_public_event(f"{actor.name} 夺取并乘骑 {mount.name}。", source=actor, target=mount)


class OperationalChainPull(ChainPullSkill):
    """The knight's ordinary chain may choose the visible rider in a hit cell."""

    def first_hit(self, battle: Battle, actor: Unit, cells: list[Position]) -> Unit | None:
        for cell in cells:
            occupants = [unit for unit in battle.units_at(cell) if unit is not actor]
            riders = [unit for unit in occupants if unit.mounted_on_unit_id
                      and battle.unit_can_be_selected(unit, actor=actor)[0]]
            if riders:
                return riders[0]
            if occupants:
                return occupants[0]
        return None


class WaltzSpeedStatus(StatModifierStatus):
    def __init__(self, caster: Unit, recipient: Unit, delta: int, duration: int) -> None:
        super().__init__(f"战场华尔兹·{caster.unit_id}", speed_delta=delta,
                         duration=duration,
                         description=f"直到下个本人回合结束，速{delta:+d}。")


class BattleWaltzSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    is_displacement_skill = True
    moves_owner_on_use = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("battle_waltz", "战场华尔兹",
                         "每本人轮一次；所乘坐骑飞跃至四格内；落格周围友军速+2、敌军速-2至下轮末；破魔、无伤。",
                         max_uses_per_turn=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        mount = battle.mounted_unit_for(actor)
        if mount is None or mount.player_id != actor.player_id:
            return []
        return battle.reachable_positions(mount, max_distance=4, ignore_units=True)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "须在乘骑状态且有四格内合法落格。"
        if payload and (payload.get("x") is not None or payload.get("cells")):
            try:
                if payload_position(payload) not in cells:
                    return False, "请选择四格内的合法坐骑落格。"
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择四格内的合法坐骑落格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.destinations(battle, actor)
        return {"cells": positions_to_dict(cells), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 1, "patterns": [[cell.to_dict()] for cell in cells]}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y, "cells": [cell.to_dict()]}
                for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def _affected(self, battle: Battle, actor: Unit, landing: Position) -> list[Unit]:
        mount = battle.mounted_unit_for(actor)
        if mount is None:
            return []
        body = set(mount.footprint_cells_at(landing))
        cells = [cell for cell in square_around_cells(battle, list(body), radius=1)
                 if cell not in body]
        return list(dict.fromkeys(unit for unit in battle.units_at_cells(cells)
                                  if unit not in (actor, mount) and _present(unit)))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            landing = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if landing not in self.destinations(battle, actor):
            return -1000.0
        affected = self._affected(battle, actor, landing)
        value = sum((28.0 if unit.player_id == actor.player_id else 35.0)
                    for unit in affected
                    if unit.player_id == actor.player_id or not unit.magic_immunity)
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if enemies and actor.position is not None:
            before = min(battle.unit_distance_to_cell(unit, actor.position) for unit in enemies)
            after = min(battle.unit_distance_to_cell(unit, landing) for unit in enemies)
            value += (before - after) * 10.0
        return value - 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    @staticmethod
    def _resolve_speed(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(str(queued.payload.get("waltz_recipient_id") or ""))
        cells = {Position(int(cell["x"]), int(cell["y"]))
                 for cell in queued.payload.get("waltz_area_cells", [])}
        if not _present(target) or not cells.intersection(battle.unit_cells(target)):
            return
        hostile = target.player_id != actor.player_id
        result = battle.validate_target(actor, target, action_name="战场华尔兹",
                                        is_skill=True, is_hostile=hostile,
                                        ignore_shield=True, damage_target=False)
        if result.cancelled:
            return
        duration = 2 if battle.unit_belongs_to_current_turn(target) else 1
        status = WaltzSpeedStatus(actor, target, -2 if hostile else 2, duration)
        replace_status_by_name(battle, target, status)
        battle.record_skill_effect(target)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        mount = battle.mounted_unit_for(actor)
        destination = payload_position(payload)
        if mount is None or destination not in self.destinations(battle, actor):
            raise ActionError("战场华尔兹的坐骑落格已失效。")
        movement = battle.move_unit(mount, destination, via_skill=True, forced=True,
                                    ignore_units=True, max_distance=4, tags={self.code})
        if movement.cancelled or mount.position != destination:
            return
        body = set(battle.unit_cells(mount))
        area = [cell for cell in square_around_cells(battle, list(body), radius=1)
                if cell not in body]
        targets = self._affected(battle, actor, destination)
        for index, target in enumerate(targets, 1):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"战场华尔兹第{index}目标",
                effect_code="battle_waltz_speed", target_units=[target],
                target_cells=[cell for cell in area if cell in battle.unit_cells(target)],
                include_cell_units=False,
                payload={"skill_code": self.code, "waltz_recipient_id": target.unit_id,
                         "waltz_area_cells": positions_to_dict(area), "ignore_shield": True,
                         "target_mounted_rider_directly": True},
                segment_index=index, segment_count=len(targets),
                effect_resolver=self._resolve_speed)
