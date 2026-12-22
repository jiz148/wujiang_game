"""R298: ice prohibitions, a permanent trench, and three ultimate marks."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, BattleFieldEffect, Position, Skill, Stats, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, payload_position, positions_to_dict
from wujiang.tactical.heroes.magus_cleric import MagusBlinkSkill
from wujiang.tactical.heroes.mechanics.guardian_spirit import SummonGuardianSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect, remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_geometry import ORTHOGONAL_DIRECTIONS, square_around_cells


THIEF_NAME = "冰帝随从。里次元窃习者"


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _ultimate_cost(actor: Unit) -> float:
    counter = next((trait for trait in actor.traits if isinstance(trait, DimensionThiefCounter)), None)
    return 260.0 if counter is not None and counter.count >= 2 else 0.0


class DimensionThiefBlink(MagusBlinkSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "dimension_thief_blink"
        self.name = "瞬移"
        self.description = "本场一次；瞬移至全场合法空格。"
        self.cooldown_turns = 0
        self.max_uses_per_battle = 1
        self.is_ultimate = True

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return super().ai_payload_value(battle, actor, payload) - _ultimate_cost(actor)


class GreatColdWaveField(BattleFieldEffect):
    global_weather = False
    weather_name = "大寒波"

    def __init__(self, cells: list[Position]) -> None:
        super().__init__(self.weather_name, "3轮内2×6局部冰天气；没有里次元窃习者的一方在此不能普攻或使用技能。", duration=3)
        self.cells = tuple(cells)
        self.initially_protected_ids: set[str] = set()

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.cells)

    def board_marker(self, battle: Battle) -> str:
        return "寒"

    def affected(self, battle: Battle, actor: Unit) -> bool:
        return bool(_present(actor) and battle.weather_effect_applies(self, actor)
                    and actor.unit_id not in self.initially_protected_ids
                    and not any(_present(unit) and unit.name == THIEF_NAME
                                for unit in battle.player_units(actor.player_id)))

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        if ctx.unit.unit_id in self.initially_protected_ids and not battle.weather_effect_applies(self, ctx.unit):
            self.initially_protected_ids.discard(ctx.unit.unit_id)

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> tuple[bool, str]:
        return ((False, "大寒波中本方没有里次元窃习者，不能普攻。")
                if self.affected(battle, actor) else (True, ""))

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return ((True, "大寒波中本方没有里次元窃习者，不能使用技能。")
                if self.affected(battle, actor) else (False, ""))


class GreatColdWave(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("great_cold_wave", "禁术。大寒波", "本场一次；选择2×6区域制造3轮大寒波天气。",
                         max_uses_per_battle=1, target_mode="cell")
        self.is_ultimate = True

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return (remote_rectangle_patterns(battle, actor, 2, 6)
                + remote_rectangle_patterns(battle, actor, 6, 2))

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and "cells" in payload:
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError, KeyError):
                return False, "请选择合法的2×6区域。"
        return (True, "") if self.patterns(battle, actor) else (False, "没有合法的2×6区域。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return pattern_selection_preview(self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.selected(battle, actor, payload))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.selected(battle, actor, payload)
        field = GreatColdWaveField(cells)
        for target in battle.effect_units_at_cells(cells):
            if target.player_id == actor.player_id or not _present(target):
                continue
            check = battle.validate_target(actor, target, action_name=self.name,
                is_skill=True, is_hostile=True, tags={"skill", self.code})
            if check.cancelled:
                field.initially_protected_ids.add(target.unit_id)
        battle.add_field_effect(field, source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError, KeyError):
            return -1000.0
        targets = battle.effect_units_at_cells(cells)
        enemy_has_name = any(_present(unit) and unit.name == THIEF_NAME
                             for unit in battle.enemy_units(actor.player_id))
        enemy = sum(1 for unit in targets if unit.player_id != actor.player_id and not unit.is_stealthed())
        return (0.0 if enemy_has_name else 58.0 * enemy) - 12.0 - _ultimate_cost(actor)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class SacredTrenchLock(StatusEffect):
    def __init__(self) -> None:
        super().__init__("圣沟禁令", "3本人轮不能移动、普攻或使用技能。", duration=3,
                         tick_scope="owner_turn_end")
        self.flag_name = "cannot_act"

    def bind(self, owner: Unit) -> "SacredTrenchLock":
        super().bind(owner)
        owner.cannot_move = True
        owner.cannot_attack = True
        owner.cannot_use_skills = True
        return self

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        owner.cannot_move = any(getattr(s, "flag_name", "") in {"cannot_move", "cannot_act"}
                                for s in owner.statuses)
        owner.cannot_attack = owner.is_clone or any(
            getattr(s, "flag_name", "") in {"cannot_attack", "cannot_act"} for s in owner.statuses)
        owner.cannot_use_skills = owner.is_clone or any(
            getattr(s, "flag_name", "") in {"cannot_use_skills", "cannot_act"} for s in owner.statuses)


class SacredTrench(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("sacred_trench", "禁术。圣沟", "本场一次；空直线6格变为地形，周围其他单位受3轮破魔禁令。",
                         max_uses_per_battle=1, target_mode="cell")
        self.is_ultimate = True

    def patterns(self, battle: Battle, actor: Unit, *, viewer_preview: bool = False) -> list[list[Position]]:
        if actor.position is None:
            return []
        patterns: list[list[Position]] = []
        seen: set[tuple[tuple[int, int], ...]] = set()
        for origin in battle.unit_cells(actor):
            for dx, dy in ORTHOGONAL_DIRECTIONS:
                line = [origin.offset(dx * step, dy * step) for step in range(1, 7)]
                key = tuple(sorted((cell.x, cell.y) for cell in line))
                if key in seen or any(not battle.in_bounds(cell)
                                     or (cell.x, cell.y) in battle.blocked_cells
                                     or (cell.x, cell.y) in battle.special_terrain_cells
                                     or any(not (viewer_preview and unit.player_id != actor.player_id
                                                 and unit.is_stealthed()) for unit in battle.units_at(cell))
                                     for cell in line):
                    continue
                seen.add(key)
                patterns.append(line)
        return patterns

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor), require_order=True)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and "cells" in payload:
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError, KeyError):
                return False, "请选择完整空的直线6格。"
        return (True, "") if self.patterns(battle, actor) else (False, "没有完整空的直线6格。")

    def surrounding(self, battle: Battle, cells: list[Position]) -> list[Position]:
        return square_around_cells(battle, cells, 1)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        view = pattern_selection_preview(self.patterns(battle, actor, viewer_preview=True), ordered=True)
        view["secondary_cells"] = []
        return view

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.surrounding(battle, self.selected(battle, actor, payload))

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(self.get_target_cells_for_payload(battle, actor, payload))
                if unit is not actor]

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.selected(battle, actor, payload)
        targets = self.get_target_units_for_payload(battle, actor, payload)
        battle.special_terrain_cells.update((cell.x, cell.y) for cell in cells)
        for target in targets:
            if _present(target):
                apply_piercing_status_effect(battle, actor, target, action_name=self.name,
                    status=SacredTrenchLock(), is_skill=True, tags={"skill", self.code},
                    cannot_evade=True)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor, viewer_preview=True)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError, KeyError):
            return -1000.0
        targets = self.get_target_units_for_payload(battle, actor, payload)
        return (65.0 * sum(unit.player_id != actor.player_id and not unit.is_stealthed() for unit in targets)
                - 70.0 * sum(unit.player_id == actor.player_id for unit in targets)
                - 16.0 - _ultimate_cost(actor))

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class TradedFishLifetime(Trait):
    def __init__(self) -> None:
        super().__init__("鱼之期限", "4本人轮结束时消散。")
        self.ends = 0

    def on_owner_turn_end(self, battle: Battle) -> None:
        self.ends += 1
        owner = self.owner
        if self.ends >= 4 and _present(owner):
            owner.alive = False
            battle.remove_unit(owner)


class TradedFish(AbstractHero):
    public_trait_text = "每回合攻击2次，4本人轮结束时消散。"
    hero_code = "dimension_thief_fish"
    hero_name = "鱼"
    role = "召唤物"
    attribute = "冰"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=5, defense=999, speed=7, attack_range=1, mana=0)

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.set_footprint_offsets(((0, 0), (1, 0), (0, 1), (1, 1)))
        self.base_attack_actions_per_turn = 2

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [TradedFishLifetime()]


class FishTrade(SummonGuardianSkill):
    def __init__(self) -> None:
        super().__init__("fish_trade", "禁术。鱼与交易", TradedFish)
        self.description = "本场一次；周围完整空格召唤2×2、攻5守无限速7范1且每轮双攻的鱼，4轮后消散。"
        self.is_ultimate = True

    def available_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor):
            return []
        fish = TradedFish(actor.player_id)
        return [cell for cell in square_around_cells(battle, battle.unit_cells(actor), radius=1)
                if cell not in battle.unit_cells(actor)
                and battle.can_place_unit(fish, cell, mover=fish)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.available_cells(battle, actor)
        if payload and payload.get("x") is not None:
            try:
                if payload_position(payload) not in cells:
                    return False, "请选择周围完整合法的2×2鱼落格。"
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择周围完整合法的2×2鱼落格。"
        return (True, "") if cells else (False, "周围没有完整合法的2×2鱼落格。")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        return float(super().ai_payload_value(battle, actor, payload) or -1000.0) - _ultimate_cost(actor)


class DimensionThiefCounter(Trait):
    def __init__(self) -> None:
        super().__init__("窃习者计数", "每使用一次大招，获得一个窃习者计数点。")
        self.count = 0

    def on_own_skill_finished(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        if actor is self.owner and skill.is_ultimate:
            self.count += 1
            self.description = f"已使用大招 {self.count} 次；达到3次本体破坏。"
            battle.log_public_event(f"{actor.name} 获得一个窃习者计数点（{self.count}/3）。", source=actor)


class DimensionThiefThreshold(Trait):
    def __init__(self) -> None:
        super().__init__("窃习者极限", "窃习者计数点达到3个时本体破坏。")

    def on_own_skill_finished(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        if actor is not self.owner or not skill.is_ultimate or not actor.alive:
            return
        counter = next((trait for trait in actor.traits if isinstance(trait, DimensionThiefCounter)), None)
        if counter is not None and counter.count >= 3:
            actor.alive = False
            battle.cleanup_dead_units()
            battle.log_public_event(f"{actor.name} 的窃习者计数点达到3个，自身破坏。", source=actor)
