"""R122 仪式巫女: movement-fed sequences and their exact ritual effects."""

from __future__ import annotations

from math import ceil
from typing import Any, Callable

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, MoveContext, Position, Skill, Stats,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    StatModifierStatus, match_payload_pattern, pattern_selection_preview,
    payload_position, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect
from wujiang.tactical.prediction import direct_scoring


ARROWS = {
    (-1, -1): "↖", (0, -1): "↑", (1, -1): "↗",
    (-1, 0): "←", (1, 0): "→",
    (-1, 1): "↙", (0, 1): "↓", (1, 1): "↘",
}


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


def _record(actor: Unit) -> str:
    return str(getattr(actor, "ritual_directions", ""))


class RitualDirectionRecord(Trait):
    """Record every traversed step of a successful move in path order."""

    def __init__(self) -> None:
        super().__init__("仪式方向记录", "沿真实移动路径每一步记录一个八方向符号；仪式消费连续匹配片段。")

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        actor = self.owner
        if actor is None or ctx.unit is not actor or ctx.cancelled or len(ctx.path) < 2:
            return
        symbols = [ARROWS.get(((end.x > start.x) - (end.x < start.x),
                               (end.y > start.y) - (end.y < start.y)))
                   for start, end in zip(ctx.path, ctx.path[1:])]
        if not all(symbols):
            return
        actor.ritual_directions = _record(actor) + "".join(symbols)
        battle.log_public_event(f"{actor.name} 的仪式记录加入 {''.join(symbols)}：{actor.ritual_directions}。",
                                source=actor, target=actor)

    @staticmethod
    def consume(battle: Battle, actor: Unit, condition: str) -> None:
        text = _record(actor)
        index = text.find(condition)
        if index < 0:
            raise ActionError("仪式方向记录已不满足条件。")
        actor.ritual_directions = text[:index] + text[index + len(condition):]
        battle.log_public_event(f"{actor.name} 消费仪式条件 {condition}，剩余记录：{actor.ritual_directions or '空'}。",
                                source=actor, target=actor)


class RitualPatternSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    selection_cells_are_effect_cells = True

    def __init__(self, code: str, name: str, condition: str, description: str,
                 pattern_builder: Callable[[Battle, Unit], list[list[Position]]]) -> None:
        super().__init__(code, name, description, target_mode="cell")
        self.condition = condition
        self.pattern_builder = pattern_builder

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return self.pattern_builder(battle, actor)

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if self.condition not in _record(actor):
            return False, f"仪式需要连续方向 {self.condition}。"
        if not self.patterns(battle, actor):
            return False, "没有可选择的仪式区域。"
        if payload and ("cells" in payload or "pattern" in payload):
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        keys = {(cell["x"], cell["y"]) for cell in preview["cells"]}
        preview.update({
            "target_unit_ids": [unit.unit_id for unit in battle.all_units()
                                if any((cell.x, cell.y) in keys for cell in battle.unit_cells(unit))],
            "secondary_cells": [], "requires_target": True,
        })
        return preview

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "declared_area_cells": positions_to_dict(self.selected(battle, actor, payload)),
            "declared_ritual_target_ids": [unit.unit_id for unit in
                                           self.get_target_units_for_payload(battle, actor, payload)],
        }

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return list(battle.effect_units_at_cells(self.selected(battle, actor, payload)))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = 0.0
        for unit in battle.effect_units_at_cells(cells):
            if unit is actor or not _present(unit):
                continue
            sign = 1.0 if unit.player_id != actor.player_id else -1.15
            value += sign * (25.0 + min(unit.current_hp, 1.0) * 50.0)
        return value - 8.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class RitualDebuff(StatusEffect):
    def __init__(self, name: str, *, attack: int = 0, defense: int = 0,
                 speed: int = 0, no_active: bool = False) -> None:
        super().__init__(name, "仪式削弱，持续3本人轮且同名不叠加。",
                         duration=3, tick_scope="owner_turn_end")
        self.deltas = {"attack": attack, "defense": defense, "speed": speed}
        self.no_active = no_active

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value + self.deltas[stat_name]) if stat_name in self.deltas else value

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and self.no_active and skill.is_active:
            return True, "双蛟仪式封锁主动技能。"
        return False, ""


def _cross_patterns(battle: Battle, actor: Unit) -> list[list[Position]]:
    result: list[list[Position]] = []
    for y in range(battle.height):
        for x in range(battle.width):
            center = Position(x, y)
            cells = [Position(x + dx, y) for dx in range(-2, 3) if battle.in_bounds(Position(x + dx, y))]
            cells += [Position(x, y + dy) for dy in range(-2, 3) if dy and battle.in_bounds(Position(x, y + dy))]
            if center in cells:
                result.append(cells)
    return result


def _rectangle_patterns(width: int, height: int) -> Callable[[Battle, Unit], list[list[Position]]]:
    def build(battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(
            battle, actor, width, height,
            attack_range=max(battle.width, battle.height),
        )
    return build


class RitualDamageSkill(RitualPatternSkill):
    def __init__(self, code: str, name: str, condition: str, description: str,
                 pattern_builder: Callable[[Battle, Unit], list[list[Position]]],
                 *, power: int, half_pierce: bool = False,
                 debuff: Callable[[], RitualDebuff] | None = None) -> None:
        super().__init__(code, name, condition, description, pattern_builder)
        self.power = power
        self.half_pierce = half_pierce
        self.debuff_factory = debuff

    def half_ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                        payload: dict[str, Any]) -> bool:
        return self.half_pierce

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return self.debuff_factory is not None

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = battle.payload_positions(payload, "declared_area_cells") or self.selected(battle, actor, payload)
        cell_set = set(cells)
        declared_ids = payload.get("declared_ritual_target_ids")
        targets = ([battle.units.get(str(unit_id)) for unit_id in declared_ids]
                   if declared_ids is not None else list(battle.effect_units_at_cells(cells)))
        for target in targets:
            if (not _present(target) or target is actor
                    or not cell_set.intersection(battle.unit_cells(target))):
                continue
            damage = battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=self.power, is_skill=True,
                action_name=self.name, area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                half_ignore_shield=self.half_pierce, tags={"skill", self.code},
            ))
            if self.debuff_factory is not None and _present(target):
                status = self.debuff_factory()
                if apply_piercing_status_effect(
                    battle, actor, target, action_name=self.name,
                    status=status, is_skill=True, tags={self.code, "ritual_debuff"},
                    refresh_existing=False, consume_shield=not damage.shield_consumed,
                ):
                    battle.record_skill_effect(target)
        RitualDirectionRecord.consume(battle, actor, self.condition)


class RitualAirflow(RitualDamageSkill):
    def __init__(self) -> None:
        super().__init__("ritual_airflow", "仪式。气流", "↑↓←→",
                         "连续移动↑↓←→后免费施放；横竖各5格伤4，破魔攻速各-1持续3轮。",
                         _cross_patterns, power=4,
                         debuff=lambda: RitualDebuff("仪式气流", attack=-1, speed=-1))


class RitualEight(RitualDamageSkill):
    def __init__(self) -> None:
        super().__init__("ritual_eight", "仪式。八方", "→↗↑↖←↙↓↘",
                         "连续移动八方向后免费施放；任选6×6，伤5、半破魔。",
                         _rectangle_patterns(6, 6), power=5, half_pierce=True)


class RitualDragons(RitualDamageSkill):
    def __init__(self) -> None:
        super().__init__("ritual_dragons", "仪式。双蛟", "↘←↑→↓",
                         "连续移动↘←↑→↓后免费施放；任选2×10，伤5，破魔守-1且禁主动技能3轮。",
                         _rectangle_patterns(2, 10), power=5,
                         debuff=lambda: RitualDebuff("仪式双蛟", defense=-1, no_active=True))


class RitualShikigamiReset(Trait):
    def __init__(self) -> None:
        super().__init__("式神重整", "每次普攻结束公开掷币；成功重置本轮普攻和普通移动次数。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        if actor is not self.owner or not _present(actor):
            return
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            return
        success = battle.roll_chance(0.5, action_name="式神重整硬币",
                                     beneficiary_player_id=actor.player_id)
        battle.log_public_event(f"{actor.name} 的式神重整硬币：{'成功' if success else '失败'}。",
                                source=actor, target=actor)
        if success:
            actor.attacks_used = 0
            actor.normal_move_actions_used = 0
            actor.normal_move_steps_used = 0
            actor.move_used = False


class RitualShikigamiUnit(AbstractHero):
    hero_code = "ritual_shikigami"
    hero_name = "式神"
    role = "式神"
    attribute = "木"
    race = "灵体"
    level = 1
    base_stats = Stats(attack=4, defense=6, speed=4, attack_range=3, mana=0)
    raw_skill_text = ""
    raw_trait_text = "每次普攻后1/2几率重置本轮普攻和移动数"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.set_footprint_offsets(((0, 0), (1, 0), (0, 1), (1, 1)))
        self.base_footprint_offsets = list(self.footprint_offsets)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [RitualShikigamiReset()]


class RitualShikigami(Skill):
    public_summon_type = RitualShikigamiUnit
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    condition = "→↙↙→↑"

    def __init__(self) -> None:
        super().__init__("ritual_shikigami", "仪式。式神",
                         "连续移动→↙↙→↑后免费施放；在范内合法格召唤2×2式神。",
                         target_mode="cell")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        probe = RitualShikigamiUnit(actor.player_id)
        return [Position(x, y) for y in range(battle.height) for x in range(battle.width)
                if battle.unit_distance_to_cell(actor, Position(x, y)) <= actor.targeting_range()
                and battle.can_place_unit(probe, Position(x, y))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if self.condition not in _record(actor):
            return False, f"式神仪式需要连续方向 {self.condition}。"
        cells = self.cells(battle, actor)
        if not cells:
            return False, "范内没有式神2×2合法落格。"
        if payload and any(key in payload for key in ("x", "y", "position", "cell")):
            try:
                if payload_position(payload) not in cells:
                    return False, "请选择式神2×2合法落格。"
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择式神2×2合法落格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.cells(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"ritual_summon_cell": payload_position(payload).to_dict()}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell_data = payload.get("ritual_summon_cell")
        cell = Position(int(cell_data["x"]), int(cell_data["y"])) if isinstance(cell_data, dict) else payload_position(payload)
        if cell not in self.cells(battle, actor):
            battle.log_public_event("式神落格已被占，仪式未召唤。", source=actor)
            return
        battle.summon_unit(RitualShikigamiUnit(actor.player_id), cell, summoner=actor)
        RitualDirectionRecord.consume(battle, actor, self.condition)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.cells(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.cells(battle, actor):
            return -1000.0
        nearby = sum(1 for enemy in battle.enemy_units(actor.player_id)
                     if _present(enemy) and min(cell.distance_to(body) for body in battle.unit_cells(enemy)) <= 4)
        return 56.0 + nearby * 12.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class RitualWorld(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    condition = "↓↖↗↘↙↑↑↓←→"

    def __init__(self) -> None:
        super().__init__("ritual_world", "仪式。世界",
                         "连续移动↓↖↗↘↙↑↑↓←→后免费施放；除自己外公开随机破坏半数场上单位，敌方不能连锁。",
                         target_mode="self")

    def candidates(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if unit is not actor and _present(unit)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if self.condition not in _record(actor):
            return False, f"世界仪式需要连续方向 {self.condition}。"
        return (True, "") if self.candidates(battle, actor) else (False, "场上没有其他单位。")

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.candidates(battle, actor)

    def blocks_target_reaction(self, battle: Battle, reactor: Unit,
                               queued_action: Any) -> bool:
        owner = self.owner
        return (owner is not None and queued_action.actor_id == owner.unit_id
                and queued_action.payload.get("skill_code") == self.code
                and reactor.player_id != owner.player_id)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        candidates = self.candidates(battle, actor)
        count = ceil(len(candidates) / 2)
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            return
        chosen: list[Unit] = []
        for _ in range(count):
            unit = battle.choose_random(candidates, action_name="仪式。世界随机单位")
            candidates.remove(unit)
            chosen.append(unit)
        battle.log_public_event(f"{actor.name} 的世界仪式公开抽中：{'、'.join(unit.name for unit in chosen)}。",
                                source=actor)
        for unit in chosen:
            if not _present(unit):
                continue
            unit.current_hp = 0.0
            unit.alive = False
            unit._destroying_source_unit_id = actor.unit_id
            battle.log_public_event(f"{unit.name} 被世界仪式直接破坏。", source=actor, target=unit)
            battle.cleanup_dead_units()
        RitualDirectionRecord.consume(battle, actor, self.condition)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        units = self.candidates(battle, actor)
        if not units:
            return -1000.0
        share = ceil(len(units) / 2) / len(units)
        return share * sum((1.0 if unit.player_id != actor.player_id else -1.25)
                           * (85.0 + unit.level * 10.0 + unit.current_hp * 30.0)
                           for unit in units)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class RitualBarrierMove(Skill):
    """The barrier turns the remaining ordinary movement budget into speed-3 actions."""

    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_pure_movement = True
    ai_owned_reaction_only = True

    def __init__(self) -> None:
        super().__init__("ritual_barrier_move", "固有结界。随时移动",
                         "固有结界期间随时移动；移动次数不限，共用本轮普通移动格数。",
                         timing="instant", target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        remaining = actor.remaining_normal_move_distance(battle)
        if (not _present(actor) or not actor.has_status("固有结界")
                or actor.cannot_move or actor.cannot_normal_move or remaining <= 0):
            return []
        return battle.reachable_positions(actor, max_distance=remaining,
                                          use_movement_cost=True)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        destinations = self.destinations(battle, actor)
        if not destinations:
            return False, "固有结界已无剩余普通移动格数或合法落格。"
        if payload and payload.get("x") is not None:
            try:
                cell = payload_position(payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择合法移动落格。"
            if cell not in destinations:
                return False, "固有结界移动落格不合法。"
        return True, ""

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: Any) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        return (True, "") if ok and self.destinations(battle, actor) else (False, reason)

    def can_react_with_payload(self, battle: Battle, actor: Unit,
                               queued_action: Any,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        try:
            cell = payload_position(payload or {})
        except (ActionError, KeyError, TypeError, ValueError):
            return False, "请选择合法移动落格。"
        return ((True, "") if cell in self.destinations(battle, actor)
                else (False, "固有结界移动落格不合法。"))

    def declared_reaction_landing_valid(self, battle: Battle, actor: Unit,
                                        payload: dict[str, Any]) -> bool:
        try:
            return payload_position(payload) in self.destinations(battle, actor)
        except (ActionError, KeyError, TypeError, ValueError):
            return False

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: Any) -> dict[str, Any]:
        return self.preview(battle, actor)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: Any, option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id,
                 "action_code": self.code, "x": cell.x, "y": cell.y}
                for cell in self.destinations(battle, actor)]

    def ai_reaction_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_reaction_payloads(context.battle, context.actor,
                                         context.queued_action, context.option)

    def ai_lightweight_reaction_score(self, battle: Battle, actor: Unit,
                                      queued_action: Any,
                                      payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.destinations(battle, actor):
            return -1000.0
        exposed = set(queued_action.target_cells)
        if (actor.unit_id in queued_action.target_unit_ids
                and queued_action.payload.get("area_attack") and cell not in exposed):
            return 70.0 + self.ai_payload_value(battle, actor, payload)
        return self.ai_payload_value(battle, actor, payload)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.destinations(battle, actor):
            return -1000.0
        visible = [unit for unit in battle.enemy_units(actor.player_id)
                   if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        if not visible:
            return -1000.0
        old = min(battle.distance_between_units(actor, unit) for unit in visible)
        new = min(battle.unit_distance_to_cell(unit, cell) for unit in visible)
        return (old - new) * 12.0 - 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_reaction_score(self, context: Any) -> float:
        cell = context.destination()
        if cell is None or cell not in self.destinations(context.battle, context.actor):
            return -1000.0
        threat = context.threat(context.proxy_target())
        return (threat + self.ai_payload_value(context.battle, context.actor, context.payload)
                - (threat + 65.0 if context.destination_still_targeted(cell) else 0.0))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError("固有结界移动落格已失效。")
        path = battle.find_path(actor, cell,
                                max_distance=actor.remaining_normal_move_distance(battle),
                                use_movement_cost=True)
        battle.move_unit(actor, cell, path=path[1:])


class RitualBarrierStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("固有结界", speed_delta=2, duration=1,
                         tick_scope="any_turn_end", description="本将回合速+2，普通移动格数可随时拆分使用。")
        self.move_skill = RitualBarrierMove()

    def bind(self, owner: Unit) -> RitualBarrierStatus:
        super().bind(owner)
        self.move_skill.bind(owner)
        return self

    def provided_components(self) -> tuple[Skill, ...]:
        return (self.move_skill,)

    def allows_split_normal_movement(self, battle: Battle, actor: Unit) -> bool:
        return actor is self.owner


class RitualBarrier(Skill):
    ai_optional_choice_owned = True
    requires_initial_turn_choice = True
    requires_turn_start_choice = True

    def __init__(self) -> None:
        super().__init__("ritual_barrier", "固有结界",
                         "每个本人轮开始可选择支付2魔；该轮速+2且可用速度3的随时移动拆分普通移动格数。",
                         mana_cost=2, timing="instant", target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        return False, "固有结界仅在己方英雄轮开始时选择。"

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("固有结界仅在己方英雄轮开始时选择。")

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        actor = self.owner
        if (not _present(actor) or active_unit is not actor
                or actor.current_mana < 2 or actor.cannot_use_skills
                or actor.has_status("固有结界") or battle.winner is not None):
            return
        choice = battle.optional_position_choice(
            actor, ["use"], action_name="支付2魔开启固有结界？",
            kind="optional_skill_use",
            choice_context={"skill_code": self.code, "source_unit_id": actor.unit_id},
        )
        if choice != "use" or actor.current_mana < 2:
            return
        actor.spend_mana(2)
        actor.add_status(RitualBarrierStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 花2魔开启固有结界，本己方英雄轮速+2。",
                                source=actor, target=actor)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (actor is not self.owner or context.get("skill_code") != self.code
                or prompt.get("kind") != "optional_skill_use"):
            return None
        if choice != "use":
            return 0.0
        threatened = any(_present(enemy) and battle.distance_between_units(actor, enemy) <= 5
                         for enemy in battle.enemy_units(actor.player_id))
        return 32.0 if threatened and actor.current_mana >= 3 else 5.0
