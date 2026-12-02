"""R161 应龙: two-direction basic attacks and stationary breath tactics."""

from __future__ import annotations

from itertools import combinations
from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.dragon_breath import RemoteDragonBreathSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


class YinglongTwinShot(Trait):
    overrides_basic_attack_shape = True

    def __init__(self) -> None:
        super().__init__("双方向攻击", "一次普攻选择两个方向，沿各方向的直线命中双方单位。")

    def patterns(self, battle: Battle, actor: Unit) -> list[tuple[list[Position], list[Position]]]:
        if actor.position is None:
            return []
        direction_markers = [(Position(actor.position.x + dx, actor.position.y + dy), (dx, dy))
                             for dx, dy in ALL_DIRECTIONS
                             if battle.in_bounds(Position(actor.position.x + dx, actor.position.y + dy))]
        patterns: list[tuple[list[Position], list[Position]]] = []
        for (first, (dx1, dy1)), (second, (dx2, dy2)) in combinations(direction_markers, 2):
            area = sorted({cell for dx, dy in ((dx1, dy1), (dx2, dy2))
                           for step in range(1, actor.targeting_range() + 1)
                           if battle.in_bounds(cell := actor.position.offset(dx * step, dy * step))},
                          key=lambda cell: (cell.y, cell.x))
            patterns.append(([first, second], area))
        return patterns

    def area(self, battle: Battle, actor: Unit, payload: dict[str, Any] | None) -> list[Position]:
        data = payload or {}
        if data.get("queued_resolution"):
            declared = battle.payload_positions(data, "attack_cells")
            if declared:
                return declared
        selected = battle.payload_positions(data, "cells") if data.get("cells") else []
        chosen = frozenset(selected)
        for markers, area in self.patterns(battle, actor):
            if chosen == frozenset(markers):
                return area
        if data.get("reaction_attack") and data.get("target_unit_id"):
            target = battle.units.get(str(data["target_unit_id"]))
            if target is not None:
                for _, area in self.patterns(battle, actor):
                    if any(cell in battle.unit_cells(target) for cell in area):
                        return area
        raise ActionError("应龙普攻须选择两个不同方向。")

    def validate_declaration(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        self.area(battle, actor, payload)

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return self.area(battle, actor, payload)

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not payload or (not payload.get("cells") and not payload.get("reaction_attack")):
            return {}
        return {"attack_cells": positions_to_dict(self.area(battle, actor, payload)),
                "area_attack": True,
                "attack_name": "应龙双向普攻"}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        patterns = self.patterns(battle, actor)
        markers = sorted({cell for pair, _ in patterns for cell in pair}, key=lambda p: (p.y, p.x))
        targets = sorted({unit.unit_id for _, area in patterns
                          for unit in battle.effect_units_at_cells(area)
                          if battle.unit_can_be_selected(unit, actor=actor)[0]})
        coverage = sorted({cell for _, area in patterns for cell in area},
                          key=lambda cell: (cell.y, cell.x))
        return {"cells": positions_to_dict(markers), "target_unit_ids": targets,
                "secondary_cells": positions_to_dict(coverage),
                "requires_target": True,
                "pattern_destinations": [{"pattern": positions_to_dict(pair),
                                           "destination_cells": positions_to_dict(area)}
                                          for pair, area in patterns],
                "selection": {"mode": "pattern_cells", "ordered": False, "required_cells": 2,
                              "patterns": [positions_to_dict(pair) for pair, _ in patterns]}}

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        best: tuple[float, list[Position]] | None = None
        attack = actor.stat("attack")
        for pair, area in self.patterns(battle, actor):
            value = 0.0
            for unit in battle.effect_units_at_cells(area):
                if unit.physical_immunity:
                    continue
                power = attack + max(0, battle.unit_hit_count_for_cells(unit, area) - 1)
                damage = min(unit.current_hp, battle.damage_rule.calculate_damage(power, unit.stat("defense"))) * 90.0
                shield = 15.0 if unit.total_shields() else 0.0
                value += damage + shield if unit.player_id != actor.player_id else -1.5 * (shield or damage)
            if value > 0 and (best is None or value > best[0]):
                best = value, pair
        return ({"type": "attack", "unit_id": actor.unit_id, "cells": positions_to_dict(best[1])}
                if best is not None else None)


class YinglongRage(Trait):
    def __init__(self) -> None:
        super().__init__("应龙暴怒", "开关开启时攻+1守-1，并获得物免。")
        self.enabled = False

    def modify_stat(self, stat_name: str, value: float) -> float:
        if not self.enabled:
            return value
        return value + 1 if stat_name == "attack" else value - 1 if stat_name == "defense" else value

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return self.enabled and unit is self.owner


def _rage(actor: Unit) -> YinglongRage:
    trait = next((item for item in actor.traits if isinstance(item, YinglongRage)), None)
    if trait is None:
        raise ActionError("应龙暴怒未装配。")
    return trait


class YinglongRageSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("yinglong_rage", "暴怒", "本人轮开局每轮一次切换；开启时攻+1、守-1、物免。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.move_used or actor.attacks_used or actor.performed_active_skill:
            return False, "暴怒仅可在本人进攻轮开始时切换。"
        return True, ""

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        rage = _rage(actor)
        rage.enabled = not rage.enabled
        battle.log_public_event(f"{actor.name} {'开启' if rage.enabled else '关闭'}暴怒。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if _rage(actor).enabled:
            return -30.0
        nearby = any(battle.distance_between_units(actor, enemy) <= enemy.targeting_range() + 2
                     for enemy in battle.enemy_units(actor.player_id) if enemy.position)
        return 35.0 + (35.0 if nearby else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class YinglongStationaryBreath(Trait):
    def __init__(self) -> None:
        super().__init__("原地龙息", "未位移时每本人轮前两次远程龙息免费；免费施放后本轮不能位移。")
        self.locked = False

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.locked = False

    def on_owner_turn_end(self, battle: Battle) -> None:
        self.locked = False


class YinglongNoMove(Trait):
    def __init__(self) -> None:
        super().__init__("原地龙息禁位移", "激活免费远程龙息的本人轮不能位移。")

    def locked(self) -> bool:
        owner = self.owner
        return owner is not None and any(isinstance(trait, YinglongStationaryBreath) and trait.locked
                                         for trait in owner.traits)

    def can_use_normal_move(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        return (False, "免费远程龙息已锁定本轮位移。") if self.locked() else (True, "")

    def allows_unit_position(self, battle: Battle, unit: Unit, position: Position) -> bool:
        return unit is not self.owner or not self.locked() or position == unit.position

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if self.locked() and skill.moves_owner_on_use(battle, actor, None):
            return True, "免费远程龙息已锁定本轮位移。"
        return False, ""

    def on_before_move(self, battle: Battle, ctx: Any) -> None:
        if self.locked() and ctx.unit is self.owner:
            ctx.cancelled = True
            ctx.reason = "免费远程龙息已锁定本轮位移。"


def _breath_lock(actor: Unit) -> YinglongStationaryBreath:
    trait = next((item for item in actor.traits if isinstance(item, YinglongStationaryBreath)), None)
    if trait is None:
        raise ActionError("原地龙息特性未装配。")
    return trait


class YinglongRemoteBreath(RemoteDragonBreathSkill):
    def _free(self, actor: Unit) -> bool:
        return (not actor.moved_this_turn and self.uses_this_turn < 2
                and not actor.innate_traits_suppressed()
                and any(isinstance(trait, YinglongStationaryBreath) for trait in actor.traits))

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self._free(actor) else super().base_mana_cost_for_payload(battle, actor, payload)

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        free = self._free(actor)
        super().prepay_resources(battle, actor, payload)
        if free:
            _breath_lock(actor).locked = True
            battle.log_public_event(f"{actor.name} 原地免费使用远程龙息，本轮不能位移。", source=actor)


class YinglongScaleNoiseStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("鳞片噪音余波", defense_delta=-1, range_delta=1,
                         description="守-1、范+1，直到下次本人进攻轮结束。",
                         duration=2, tick_scope="owner_turn_end")


class YinglongScaleNoiseSkill(Skill):
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("yinglong_scale_noise", "鳞片噪音",
                         "每2本人轮一次；周围5×5当前攻技能伤，无视魔免；自身范+1守-1至下次本人轮末。",
                         cooldown_turns=2, target_mode="self")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        return [Position(x, y) for x in range(actor.position.x - 2, actor.position.x + 3)
                for y in range(actor.position.y - 2, actor.position.y + 3)
                if battle.in_bounds(Position(x, y))]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.cells(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells, ignore=actor)],
                "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        if battle.is_declared_resolution(actor, payload, {"skill"}):
            return list(battle.resolving_action.target_cells)
        return self.cells(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        units = battle.effect_units_at_cells(cells, ignore=actor)
        if battle.is_declared_resolution(actor, payload, {"skill"}):
            declared = set(battle.resolving_action.target_unit_ids)
            units = [unit for unit in units if unit.unit_id in declared]
        return units

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return any(unit.player_id != actor.player_id for unit in self.get_target_units_for_payload(battle, actor, payload))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = sum((1.0 if unit.player_id != actor.player_id else -1.5)
                    * battle.damage_rule.calculate_damage(actor.stat("attack"), unit.stat("defense")) * 55.0
                    for unit in self.get_target_units_for_payload(battle, actor, payload))
        return value + (15.0 if value > 0 else 0.0) - 15.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        for unit in self.get_target_units_for_payload(battle, actor, payload):
            battle.resolve_damage(DamageContext(
                source=actor, target=unit, attack_power=actor.stat("attack"),
                is_skill=True, action_name=self.name, ignore_magic_immunity=True,
                area_cell_hits=battle.unit_hit_count_for_cells(unit, cells),
                tags={"skill", self.code},
            ))
        actor.add_status(YinglongScaleNoiseStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 的鳞片噪音余波：范+1、守-1至下次本人轮末。", source=actor)
