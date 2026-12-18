"""R111 Red Dragon: selected area strikes, summoned fire and hot wind."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Stats,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.dragon_breath import DragonBreathSkill


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


def _around(battle: Battle, unit: Unit, radius: int) -> list[Position]:
    own = set(battle.unit_cells(unit))
    return [Position(x, y) for y in range(battle.height) for x in range(battle.width)
            if Position(x, y) not in own
            and any(abs(x - cell.x) <= radius and abs(y - cell.y) <= radius for cell in own)]


def _resolve_red_dragon_fire(battle: Battle, dragon: Unit, queued: QueuedAction) -> None:
    if not _present(dragon):
        return
    declared = set(battle.payload_positions(queued.payload, "cells"))
    power = float(queued.payload.get("summoner_attack", 3))
    for target_id in queued.target_unit_ids:
        target = battle.units.get(target_id)
        if (_present(target) and target is not dragon
                and any(cell in declared for cell in battle.unit_cells(target))):
            battle.resolve_damage(DamageContext(
                source=dragon, target=target, attack_power=power, is_skill=True,
                action_name="红龙炎域", tags={"skill", "red_dragon_fire", "fire"}))


class RedDragonFireTrait(Trait):
    def __init__(self) -> None:
        super().__init__("红龙炎域", "每个红龙所属武将的回合开始与结束，对周围7×7其他单位造成召唤者当前攻的技能伤。")

    def _queue(self, battle: Battle, timing: str) -> None:
        dragon = self.owner
        if not _present(dragon):
            return
        cells = _around(battle, dragon, 3)
        targets = [unit for unit in battle.effect_units_at_cells(cells, ignore=dragon)
                   if _present(unit)]
        if not targets:
            return
        summoner = battle.units.get(str(dragon.summoner_id or ""))
        power = summoner.stat("attack") if summoner is not None else dragon.base_stats.attack
        battle.queue_skill_effect_action(
            actor=dragon, display_name=f"红龙{timing}炎域", effect_code="red_dragon_fire",
            effect_resolver=_resolve_red_dragon_fire,
            payload={"cells": positions_to_dict(cells), "summoner_attack": power},
            target_units=targets, target_cells=cells, include_cell_units=False,
            hostile=any(target.player_id != dragon.player_id for target in targets))

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        if (self.owner is not None and battle.unit_turn_slot_id(self.owner) == active_unit.unit_id
                and not battle.is_army_turn()):
            self._queue(battle, "轮初")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if (self.owner is not None and battle.unit_turn_slot_id(self.owner) == battle.current_turn_slot_unit_id()
                and not battle.is_army_turn()):
            self._queue(battle, "轮末")


class RedDragonSummon(AbstractHero):
    hero_code = "red_dragon_summon"
    hero_name = "红龙"
    role = "召唤物"
    attribute = "火"
    race = "飞龙"
    level = 1
    base_stats = Stats(attack=3, defense=5, speed=5, attack_range=4, mana=0)
    stat_minimums = {"mana": 0.0}
    raw_skill_text = ""
    raw_trait_text = "每个己方英雄轮初和轮末周围7×7炎域。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [RedDragonFireTrait()]


class RedDragonSummonSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("red_dragon_summon", "红龙", "范内合法空格召唤攻3守5速5范4的红龙。",
                         target_mode="cell")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        probe = RedDragonSummon(actor.player_id)
        return [Position(x, y) for y in range(battle.height) for x in range(battle.width)
                if battle.unit_distance_to_cell(actor, Position(x, y)) <= actor.targeting_range()
                and battle.can_place_unit(probe, Position(x, y))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        available = self.cells(battle, actor)
        if not available:
            return False, "范内没有红龙合法落格。"
        if payload is not None and payload.get("x") is not None:
            selected = Position(int(payload["x"]), int(payload["y"]))
            if selected not in available:
                return False, "红龙落格不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.cells(battle, actor)), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return ([Position(int(payload["x"]), int(payload["y"]))]
                if payload.get("x") is not None and payload.get("y") is not None else [])

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = Position(int(payload["x"]), int(payload["y"]))
        if cell not in self.cells(battle, actor):
            battle.log_public_event(f"{actor.name} 的红龙落格已被占据。", source=actor)
            return
        dragon = RedDragonSummon(actor.player_id)
        battle.summon_unit(dragon, cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 召唤红龙。", source=actor, target=dragon)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        if not cells or cells[0] not in self.cells(battle, actor):
            return -1000.0
        location = cells[0]
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        allies = [unit for unit in battle.player_units(actor.player_id) if _present(unit)]
        nearby_enemy = sum(battle.unit_distance_to_cell(unit, location) <= 3 for unit in enemies)
        # The fire affects the summoner too: every legal landing starts within
        # its 7×7 field. Include that unavoidable cost in every candidate.
        nearby_ally = sum(battle.unit_distance_to_cell(unit, location) <= 3
                          for unit in allies)
        nearest = min((battle.unit_distance_to_cell(unit, location) for unit in enemies), default=8)
        return 25.0 + 75.0 * nearby_enemy - 90.0 * nearby_ally - 5.0 * nearest

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "x": cell.x, "y": cell.y} for cell in self.cells(battle, actor)]
        return sorted(payloads, key=lambda payload: self.ai_payload_value(battle, actor, payload),
                      reverse=True)[:12]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class RedDragonBlastSkill(DragonBreathSkill):
    def __init__(self) -> None:
        super().__init__()
        self.name = "爆破"
        self.description = "同龙息：费2魔、每本人轮最多两次，选择近身2×2区域造当前攻伤害。"


class RedDragonAreaAttack(Trait):
    overrides_basic_attack_shape = True

    def __init__(self) -> None:
        super().__init__("红龙2×2普攻", "选择范内2×2区域，命中区域内所有敌方单位。")

    def patterns(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position]]]:
        if actor.position is None:
            return []
        patterns: list[tuple[Position, list[Position]]] = []
        body = set(battle.unit_cells(actor))
        attack_range = actor.targeting_range()
        for y in range(battle.height - 1):
            for x in range(battle.width - 1):
                square = [Position(x + dx, y + dy) for dy in range(2) for dx in range(2)]
                if body.intersection(square) or not any(
                    battle.unit_distance_to_cell(actor, cell) <= attack_range
                    for cell in square):
                    continue
                patterns.append((Position(x, y), square))
        return patterns

    def area(self, battle: Battle, actor: Unit, payload: dict[str, Any] | None) -> list[Position]:
        data = payload or {}
        if data.get("queued_resolution"):
            declared = battle.payload_positions(data, "attack_cells")
            if declared:
                return declared
        raw = battle.payload_positions(data, "cells")
        if len(raw) != 1:
            if data.get("reaction_attack") and data.get("target_unit_id"):
                target = battle.units.get(str(data["target_unit_id"]))
                if target is not None:
                    for _, cells in self.patterns(battle, actor):
                        if any(cell in battle.unit_cells(target) for cell in cells):
                            return cells
            raise ActionError("请选择一个2×2普攻区域角格。")
        for anchor, cells in self.patterns(battle, actor):
            if anchor == raw[0]:
                return cells
        raise ActionError("所选2×2普攻区域不在范内。")

    def validate_declaration(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> None:
        self.area(battle, actor, payload)

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return self.area(battle, actor, payload)

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not (payload or {}).get("cells"):
            return {}
        return {"attack_cells": positions_to_dict(self.area(battle, actor, payload)),
                "area_attack": True, "single_hit_per_recipient": True}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        patterns = self.patterns(battle, actor)
        return {"cells": positions_to_dict([anchor for anchor, _ in patterns]),
                "target_unit_ids": [unit.unit_id for unit in battle.enemy_units(actor.player_id)
                                    if _present(unit) and any(
                                        any(cell in battle.unit_cells(unit) for cell in square)
                                        for _, square in patterns)],
                "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [{"pattern": [anchor.to_dict()],
                                          "destination_cells": positions_to_dict(square)}
                                         for anchor, square in patterns],
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 1,
                              "patterns": [[anchor.to_dict()] for anchor, _ in patterns]}}


class HotWindStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("红龙热风", "四本人轮内普攻或主动技能各有1/2概率公开失败。",
                         duration=4, tick_scope="owner_turn_end")

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        owner = self.owner
        if owner is None or str(payload.get("unit_id") or "") != owner.unit_id:
            return
        if action_type not in {"attack", "skill"} or payload.get("action_effect_failure_checked"):
            return
        if action_type == "skill":
            skill = owner.get_skill(str(payload.get("skill_code") or ""))
            if skill is None or skill.timing != "active":
                return
        if getattr(battle, "_ai_probe_active", False):
            return
        failed = battle.roll_chance(0.5, action_name="红龙热风动作判定",
                                    beneficiary_player_id=owner.player_id, good_when_true=False)
        payload["action_effect_failure_checked"] = True
        if failed:
            payload["action_failed_by_effect"] = self.name
        battle.log_public_event(f"{owner.name} 的行动受热风影响，判定{'失败' if failed else '成功'}。",
                                target=owner)


class HotWindSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("hot_wind", "热风", "本场一次；周围7×7敌方单位四本人轮内普攻或主动技能各有1/2概率失败。",
                         max_uses_per_battle=1, target_mode="self")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(_around(battle, actor, 3))
                if _present(unit) and unit.player_id != actor.player_id]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(_around(battle, actor, 3)),
                "target_unit_ids": [unit.unit_id for unit in self.targets(battle, actor)],
                "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return _around(battle, actor, 3)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.targets(battle, actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"hot_wind_target_ids": [unit.unit_id for unit in self.targets(battle, actor)]}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target_id in payload.get("hot_wind_target_ids", []):
            target = battle.units.get(target_id)
            if _present(target) and target.player_id != actor.player_id:
                check = battle.validate_target(actor, target, action_name=self.name,
                                               is_skill=True, is_hostile=True,
                                               tags={"skill", self.code})
                if check.cancelled:
                    battle.log_public_event(check.reason, source=actor, target=target)
                    continue
                target.add_status(HotWindStatus(), source=actor)
                battle.log_public_event(f"{target.name} 受到红龙热风影响。", source=actor, target=target)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return any(not unit.has_status("红龙热风") for unit in self.targets(battle, actor))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return sum(70.0 if not unit.has_status("红龙热风") else 0.0
                   for unit in self.targets(battle, actor)) - 35.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


