from __future__ import annotations

from wujiang.tactical.prediction import random, direct_scoring
from wujiang.tactical.probe_reuse import original_probe_component
from wujiang.tactical.stat_queries import stat_dependencies
from wujiang.tactical.query_purity import readonly_query_methods
from typing import TYPE_CHECKING, Any, Optional
if TYPE_CHECKING:
    from wujiang.tactical.heroes.ai_policy import AIReactionScoreContext, AISkillScoreContext

from wujiang.tactical.engine.geometry import localized_line_coordinates

from wujiang.tactical.engine.core import (
    ActionMiss,
    ActionError,
    Battle,
    BattleFieldEffect,
    DamageContext,
    HealContext,
    HeroUnit,
    MoveContext,
    Position,
    QueuedAction,
    Skill,
    StatusEffect,
    TargetContext,
    TemporaryDefenseStatus,
    Trait,
)


def clamp_mana(unit: HeroUnit) -> None:
    unit.clamp_mana()


def positions_to_dict(cells: list[Position]) -> list[dict[str, int]]:
    return [cell.to_dict() for cell in cells]


def payload_position(payload: dict[str, Any], x_key: str = "x", y_key: str = "y") -> Position:
    if x_key not in payload or y_key not in payload:
        raise ActionError("缺少目标坐标。")
    return Position(int(payload[x_key]), int(payload[y_key]))


def payload_direction(payload: dict[str, Any]) -> tuple[int, int]:
    """Read a declared eight-way direction without depending on a hero module."""
    direction = payload.get("direction")
    raw = direction if isinstance(direction, dict) else payload
    dx, dy = int(raw.get("dx", 0)), int(raw.get("dy", 0))
    if (dx, dy) == (0, 0) or dx not in (-1, 0, 1) or dy not in (-1, 0, 1):
        raise ActionError("需要选择一个合法方向。")
    return dx, dy


def payload_cells(payload: dict[str, Any], key: str = "cells") -> list[Position]:
    raw_cells = payload.get(key)
    if not isinstance(raw_cells, list) or not raw_cells:
        raise ActionError("缺少目标格子。")
    cells: list[Position] = []
    seen: set[tuple[int, int]] = set()
    for raw_cell in raw_cells:
        if not isinstance(raw_cell, dict) or raw_cell.get("x") is None or raw_cell.get("y") is None:
            raise ActionError("目标格子格式不正确。")
        cell = Position(int(raw_cell["x"]), int(raw_cell["y"]))
        key_pair = (cell.x, cell.y)
        if key_pair in seen:
            raise ActionError("不能重复选择同一个格子。")
        seen.add(key_pair)
        cells.append(cell)
    return cells


def payload_target_unit(battle: Battle, payload: dict[str, Any], key: str = "target_unit_id") -> HeroUnit:
    if "resolved_target_unit_id" in payload:
        resolved = payload.get("resolved_target_unit_id")
        if not resolved:
            raise ActionMiss("原定目标格上已经没有单位，动作落空。")
        return battle.get_unit(resolved)  # type: ignore[return-value]
    if key not in payload:
        raise ActionError("缺少目标单位。")
    return battle.get_unit(payload[key])  # type: ignore[return-value]


def payload_target_units(battle: Battle, payload: dict[str, Any], key: str = "target_unit_ids") -> list[HeroUnit]:
    raw_ids = payload.get(key)
    if not isinstance(raw_ids, list) or not raw_ids:
        if payload.get("target_unit_id"):
            return [payload_target_unit(battle, payload)]
        raise ActionError("缺少目标单位。")
    targets: list[HeroUnit] = []
    seen: set[str] = set()
    for unit_id in raw_ids:
        unit_key = str(unit_id or "").strip()
        if not unit_key or unit_key in seen:
            continue
        seen.add(unit_key)
        targets.append(battle.get_unit(unit_key))  # type: ignore[arg-type]
    if not targets:
        raise ActionError("缺少目标单位。")
    return targets


def ensure_distance(actor: HeroUnit, target: HeroUnit | Position, max_distance: int) -> None:
    origin = actor.position
    other = target.position if isinstance(target, HeroUnit) else target
    if origin is None or other is None:
        raise ActionError("目标不在战场上。")
    origins = actor.footprint_cells()
    targets = target.footprint_cells() if isinstance(target, HeroUnit) else [target]
    if min(start.distance_to(end) for start in origins for end in targets) > max_distance:
        raise ActionError("目标超出技能范围。")


def straight_direction(start: Position, end: Position) -> tuple[int, int]:
    dx = end.x - start.x
    dy = end.y - start.y
    if dx == 0 and dy == 0:
        raise ActionError("需要选择一个不同的位置。")
    step_x = 0 if dx == 0 else dx // abs(dx)
    step_y = 0 if dy == 0 else dy // abs(dy)
    if dx != 0 and dy != 0 and abs(dx) != abs(dy):
        raise ActionError("目标必须位于直线或对角线上。")
    return step_x, step_y


def dedupe_positions(cells: list[Position]) -> list[Position]:
    unique: list[Position] = []
    seen: set[tuple[int, int]] = set()
    for cell in cells:
        key = (cell.x, cell.y)
        if key in seen:
            continue
        seen.add(key)
        unique.append(cell)
    return unique


def pattern_signature(cells: list[Position]) -> tuple[tuple[int, int], ...]:
    return tuple(sorted((cell.x, cell.y) for cell in dedupe_positions(cells)))


def line_patterns(
    battle: Battle,
    origin: Optional[Position],
    directions: list[tuple[int, int]],
    length: int,
    *,
    min_length: int = 1,
) -> list[list[Position]]:
    if origin is None:
        return []
    patterns: list[list[Position]] = []
    seen: set[tuple[tuple[int, int], ...]] = set()
    for direction in directions:
        line = battle.line_positions(origin, direction, length)
        if len(line) < min_length:
            continue
        key = pattern_signature(line)
        if key in seen:
            continue
        seen.add(key)
        patterns.append(line)
    return patterns


def localized_line_patterns(
    battle: Battle,
    origin: Optional[Position],
    directions: list[tuple[int, int]],
    length: int,
    *,
    max_distance: Optional[int] = None,
    touch_distance: Optional[int] = None,
) -> list[list[Position]]:
    if origin is None or length <= 0:
        return []
    radius = length if max_distance is None else max_distance
    # Custom bounds/distance behavior retains the original virtual queries.
    if (type(origin) is Position and type(origin.x) is int and type(origin.y) is int
            and getattr(battle.in_bounds, "__func__", None) is Battle.in_bounds):
        coordinates = localized_line_coordinates(battle.width, battle.height, origin.x, origin.y,
                                                 directions, length, radius, touch_distance)
        if coordinates is not None:
            return [[Position(x, y) for x, y in cells] for cells in coordinates]
    patterns: list[list[Position]] = []
    seen: set[tuple[tuple[int, int], ...]] = set()
    for direction in directions:
        for start_x in range(-length + 1, battle.width):
            for start_y in range(-length + 1, battle.height):
                cells = [
                    Position(start_x + direction[0] * step, start_y + direction[1] * step)
                    for step in range(length)
                ]
                in_bounds = [cell for cell in cells if battle.in_bounds(cell)]
                if not in_bounds:
                    continue
                if any(cell == origin for cell in in_bounds):
                    continue
                if any(origin.distance_to(cell) > radius for cell in in_bounds):
                    continue
                if touch_distance is not None and not any(origin.distance_to(cell) <= touch_distance for cell in in_bounds):
                    continue
                key = pattern_signature(in_bounds)
                if key in seen:
                    continue
                seen.add(key)
                patterns.append(dedupe_positions(in_bounds))
    patterns.sort(key=pattern_signature)
    return patterns


def match_payload_pattern(
    payload: dict[str, Any],
    patterns: list[list[Position]],
    *,
    require_order: bool = False,
) -> list[Position]:
    chosen = payload_cells(payload)
    if require_order:
        for pattern in patterns:
            deduped = dedupe_positions(pattern)
            if len(deduped) != len(chosen):
                continue
            if all(left == right for left, right in zip(deduped, chosen)):
                return deduped
        raise ActionError("所选格子必须从贴身位置开始按顺序连成该技能的直线。")
    chosen_key = pattern_signature(chosen)
    for pattern in patterns:
        if pattern_signature(pattern) == chosen_key:
            return dedupe_positions(pattern)
    raise ActionError("所选格子不符合该技能的形状要求。")


def pattern_selection_preview(patterns: list[list[Position]], *, ordered: bool = False) -> dict[str, Any]:
    unique_cells: list[Position] = []
    seen_cells: set[tuple[int, int]] = set()
    preview_patterns: list[list[dict[str, int]]] = []
    for pattern in patterns:
        deduped = dedupe_positions(pattern)
        if not deduped:
            continue
        preview_patterns.append(positions_to_dict(deduped))
        for cell in deduped:
            key = (cell.x, cell.y)
            if key in seen_cells:
                continue
            seen_cells.add(key)
            unique_cells.append(cell)
    return {
        "cells": positions_to_dict(unique_cells),
        "selection": {
            "mode": "pattern_cells",
            "patterns": preview_patterns,
            "ordered": ordered,
        },
    }


def multi_unit_selection_preview(
    units: list[HeroUnit],
    *,
    min_targets: int = 1,
    max_targets: Optional[int] = None,
) -> dict[str, Any]:
    targets = [unit for unit in units if unit.position is not None]
    return {
        "cells": positions_to_dict([unit.position for unit in targets if unit.position is not None]),
        "target_unit_ids": [unit.unit_id for unit in targets],
        "secondary_cells": [],
        "requires_target": True,
        "selection": {
            "mode": "multi_unit",
            "min_targets": min_targets,
            "max_targets": len(targets) if max_targets is None else min(len(targets), max_targets),
        },
    }


def ensure_enemy(actor: HeroUnit, target: HeroUnit) -> None:
    if actor.player_id == target.player_id:
        raise ActionError("需要选择敌方单位。")


def ensure_ally(actor: HeroUnit, target: HeroUnit) -> None:
    if actor.player_id != target.player_id:
        raise ActionError("需要选择己方单位。")


def is_mana_drain_immune(target: HeroUnit) -> bool:
    return any(getattr(component, "prevents_mana_drain", False) for component in target.iter_components())


class FlagStatus(StatusEffect):
    def __init__(
        self,
        name: str,
        flag_name: str,
        *,
        description: str = "",
        duration: Optional[int] = None,
        tick_scope: str = "owner_turn_end",
        value: bool = True,
    ) -> None:
        super().__init__(name, description, duration=duration, tick_scope=tick_scope)
        self.flag_name = flag_name
        self.value = value

    def bind(self, owner: HeroUnit) -> "FlagStatus":
        super().bind(owner)
        setattr(owner, self.flag_name, self.value)
        return self

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            still_active = any(
                (isinstance(status, FlagStatus) and status.flag_name == self.flag_name and status.value == self.value and getattr(status, "flag_active", True))
                or (self.value and (self.flag_name in getattr(status, "provided_flags", ())
                                   or self.flag_name in getattr(status, "locked_flags", ())))
                for status in self.owner.statuses
            )
            setattr(self.owner, self.flag_name, self.value if still_active else False)


@original_probe_component
class StatModifierStatus(StatusEffect):
    def __init__(
        self,
        name: str,
        *,
        attack_delta: float = 0.0,
        defense_delta: float = 0.0,
        speed_delta: float = 0.0,
        range_delta: float = 0.0,
        mana_delta: float = 0.0,
        description: str = "",
        duration: Optional[int] = None,
        tick_scope: str = "owner_turn_end",
    ) -> None:
        super().__init__(name, description, duration=duration, tick_scope=tick_scope)
        self.attack_delta = attack_delta
        self.defense_delta = defense_delta
        self.speed_delta = speed_delta
        self.range_delta = range_delta
        self.mana_delta = mana_delta

    @property
    def public_status_description(self) -> str:
        if self.description or self.stat_modifiers_suppressed:
            return self.description
        return "，".join(f"{label} {value:+g}" for label, value in (
            ("攻击", self.attack_delta), ("防御", self.defense_delta), ("速度", self.speed_delta),
            ("射程", self.range_delta), ("魔力上限", self.mana_delta),
        ) if value)

    @stat_dependencies(
        'attack_delta', 'defense_delta', 'speed_delta', 'range_delta', 'mana_delta', query_only=True)
    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name == "attack":
            return value + self.attack_delta
        if stat_name == "defense":
            return value + self.defense_delta
        if stat_name == "speed":
            return value + self.speed_delta
        if stat_name == "attack_range":
            return value + self.range_delta
        if stat_name == "mana":
            return value + self.mana_delta
        return value


class SourcedDefenseStatus(StatusEffect):
    def __init__(
        self,
        name: str,
        *,
        source_unit_id: str,
        defense_delta: float,
        description: str = "",
        duration: Optional[int] = None,
        tick_scope: str = "owner_turn_end",
    ) -> None:
        super().__init__(name, description, duration=duration, tick_scope=tick_scope)
        self.source_unit_id = source_unit_id
        self.defense_delta = defense_delta

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name == "defense":
            return value + self.defense_delta
        return value


class MagicImmunityStatus(StatusEffect):
    public_status_flags = ("magic_immunity",)

    def __init__(self, *, source_name: str = "洗礼", duration: int = 1) -> None:
        super().__init__(
            f"魔免（来自{source_name}）" if source_name else "魔免",
            "敌方主动技能造成的伤害与效果无效，但仍会受到场地效果影响。",
            duration=duration,
            tick_scope="owner_turn_start",
        )

    def bind(self, owner: HeroUnit) -> "MagicImmunityStatus":
        super().bind(owner)
        owner.magic_immunity = True
        return self

    def on_removed(self, battle: Battle) -> None:
        if self.owner is None:
            return
        still_active = any(
            status is not self and (isinstance(status, MagicImmunityStatus) or "magic_immunity" in getattr(status, "provided_flags", ()))
            for status in self.owner.statuses
        )
        self.owner.magic_immunity = still_active


class NextNormalMoveBoostStatus(StatusEffect):
    def __init__(self, amount: int, *, duration: int = 1) -> None:
        super().__init__(
            "神速",
            f"本回合内下一次普通移动格数 +{amount}。",
            duration=duration,
            tick_scope="owner_turn_end",
        )
        self.amount = amount

    def modify_normal_move_distance(self, value: int) -> int:
        return value + self.amount

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        if self.owner is None:
            return
        if ctx.unit.unit_id != self.owner.unit_id or ctx.via_skill:
            return
        self.owner.remove_status(self, battle)


class SlowStatus(StatusEffect):
    def __init__(self, amount: int, *, duration: int = 1) -> None:
        super().__init__("迟缓", f"速度 -{amount}", duration=duration, tick_scope="owner_turn_end")
        self.amount = amount

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name == "speed":
            return max(1.0, value - self.amount)
        return value


class CrystalBallStatus(StatusEffect):
    def __init__(self, *, duration: int = 4) -> None:
        super().__init__("水晶球", "目标范围改为全图，攻击和技能可选场上任何单位。", duration=duration, tick_scope="owner_turn_start")

    def modify_targeting_range(self, value: int) -> int:
        return 99

    def ignores_direct_unit_target_line(self, battle: Battle, actor: HeroUnit) -> bool:
        return True


class FirstHostileEffectNegationStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("爆头准备", "本回合第一次受到的敌方效果无效。", duration=1, tick_scope="owner_turn_end")

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self.owner is None:
            return
        if ctx.target.unit_id != self.owner.unit_id or not ctx.is_hostile:
            return
        ctx.cancelled = True
        ctx.reason = f"{self.owner.name} 的爆头准备抵消了这次效果。"
        self.owner.remove_status(self, battle)


class NextAttackBuffStatus(StatusEffect):
    def __init__(
        self,
        name: str,
        *,
        bonus_attack: float = 0.0,
        ignore_shield: bool = False,
        description: str = "",
        duration: Optional[int] = None,
        tick_scope: str = "owner_turn_end",
        consume_on_attack_attempt: bool = False,
        normal_attack_only: bool = False,
    ) -> None:
        super().__init__(name, description, duration=duration, tick_scope=tick_scope)
        self.bonus_attack = bonus_attack
        self.ignore_shield = ignore_shield
        self.consume_on_attack_attempt = consume_on_attack_attempt
        self.normal_attack_only = normal_attack_only

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self.owner is None or ctx.source is None:
            return
        if ctx.source.unit_id != self.owner.unit_id or "attack" not in ctx.tags:
            return
        if self.normal_attack_only and ctx.is_skill:
            return
        ctx.attack_power += self.bonus_attack
        if self.ignore_shield:
            ctx.ignore_shield = True
        self.owner.remove_status(self, battle)

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self.owner is None:
            return
        if ctx.actor.unit_id != self.owner.unit_id or "attack" not in ctx.tags:
            return
        if self.normal_attack_only and ctx.is_skill:
            return
        if self.ignore_shield:
            ctx.ignore_shield = True


class HeadshotStanceStatus(StatusEffect):
    def __init__(self, *, duration: int = 1) -> None:
        super().__init__(
            "爆头姿态",
            "本回合内攻击只能选择直线或对角线上的目标。",
            duration=duration,
            tick_scope="owner_turn_end",
        )

    def can_attack_target(self, battle: Battle, actor: HeroUnit, target: HeroUnit) -> tuple[bool, str]:
        if self.owner is None or actor.unit_id != self.owner.unit_id:
            return True, ""
        if actor.position is None or target.position is None:
            return True, ""
        try:
            straight_direction(actor.position, target.position)
        except ActionError:
            return False, "爆头状态下只能攻击直线上的目标。"
        return True, ""

    def can_attack_target_with_payload(
        self,
        battle: Battle,
        actor: HeroUnit,
        target: HeroUnit,
        payload: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        if self.owner is None or actor.unit_id != self.owner.unit_id:
            return True, ""
        if actor.position is None or target.position is None:
            return True, ""
        if not payload or payload.get("x") is None or payload.get("y") is None:
            return self.can_attack_target(battle, actor, target)
        declared = battle.declared_cell_for_target(actor, target, payload)
        if declared is None:
            return self.can_attack_target(battle, actor, target)
        try:
            straight_direction(actor.position, declared)
        except ActionError:
            return False, "爆头状态下只能点击直线上的目标格。"
        return True, ""


class ExperimentCountdownStatus(StatusEffect):
    def __init__(self, *, duration: int = 3) -> None:
        super().__init__("实验倒计时", "目标自己的 3 轮结束后直接死亡。", duration=duration, tick_scope="owner_turn_end")

    def on_removed(self, battle: Battle) -> None:
        if self.duration == 0 and self.owner is not None and self.owner.alive:
            self.owner.take_damage_fraction(self.owner.current_hp)
            battle.log(f"{self.owner.name} 的实验强化失控，直接阵亡。")


class CurseStatus(StatusEffect):
    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner is None:
            return
        damage = round(self.owner.current_hp / 2, 4)
        if damage <= 0:
            return
        battle.log(f"{self.owner.name} \u7684\u8bc5\u5492\u53d1\u4f5c\u3002")
        battle.resolve_damage(
            DamageContext(
                source=None,
                target=self.owner,
                attack_power=0,
                is_skill=True,
                action_name="\u8bc5\u5492",
                raw_damage=damage,
                ignore_shield=True,
                ignore_magic_immunity=False,
                cannot_evade=True,
                tags={"curse"},
            )
        )

    def __init__(self) -> None:
        super().__init__("诅咒", "每个己方回合开始时当前生命减半。", duration=None, tick_scope="owner_turn_start")


class DelayedDarknessStatus(StatusEffect):
    flag_name = "cannot_heal"
    provided_flags = ("cannot_heal",)

    def __init__(
        self,
        *,
        duration: int = 2,
        bonus_attack_on_attack: float = 0.0,
        ignore_shield_on_attack: bool = False,
        attack_buff_name: str = "黑暗突袭",
        attack_buff_description: str = "",
    ) -> None:
        super().__init__(
            "遁入黑暗",
            description="持续期间无法回复；若以普攻现身，则那次普攻伤害 +1 且破魔。",
            duration=duration,
            tick_scope="owner_turn_start",
        )
        self.bonus_attack_on_attack = bonus_attack_on_attack
        self.ignore_shield_on_attack = ignore_shield_on_attack
        self.attack_buff_name = attack_buff_name
        self.attack_buff_description = attack_buff_description
        self.attack_bonus_spent = False

    def bind(self, owner: HeroUnit) -> "DelayedDarknessStatus":
        super().bind(owner)
        owner.cannot_heal = True
        return self

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.cannot_heal = any(
                getattr(status, "flag_name", "") == "cannot_heal"
                or "cannot_heal" in getattr(status, "provided_flags", ())
                or "cannot_heal" in getattr(status, "locked_flags", ())
                for status in self.owner.statuses
            )

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self.owner is None or self.attack_bonus_spent:
            return
        if ctx.actor.unit_id != self.owner.unit_id or "attack" not in ctx.tags:
            return
        if self.ignore_shield_on_attack:
            ctx.ignore_shield = True

    def on_owner_action_declared(self, battle: Battle, action_type: str, payload: dict[str, Any]) -> None:
        if self.owner is None or self.attack_bonus_spent:
            return
        if action_type not in {"attack", "skill"}:
            return
        if action_type == "attack" and (self.bonus_attack_on_attack or self.ignore_shield_on_attack):
            self.owner.add_status(
                NextAttackBuffStatus(
                    self.attack_buff_name,
                    bonus_attack=self.bonus_attack_on_attack,
                    ignore_shield=self.ignore_shield_on_attack,
                    description=self.attack_buff_description,
                )
            )
            battle.log(f"{self.owner.name} 发动黑暗突袭，这次普攻伤害 +1 且破魔。")
        self.attack_bonus_spent = True


class InvincibleUntilActionStatus(StatusEffect):
    def __init__(
        self,
        *,
        duration: Optional[int] = None,
        tick_scope: str = "owner_turn_end",
        bonus_attack_on_attack_break: float = 0.0,
        ignore_shield_on_attack_break: bool = False,
        attack_break_buff_name: str = "现身突袭",
        attack_break_buff_description: str = "",
    ) -> None:
        super().__init__(
            "隐身",
            "仅己方可见；敌方不能直接选中，但点地施放的技能仍可能命中，直到自己下次普攻或使用技能前。",
            duration=duration,
            tick_scope=tick_scope,
        )
        self.bonus_attack_on_attack_break = bonus_attack_on_attack_break
        self.ignore_shield_on_attack_break = ignore_shield_on_attack_break
        self.attack_break_buff_name = attack_break_buff_name
        self.attack_break_buff_description = attack_break_buff_description
        self.grants_stealth = True

    def on_owner_action_declared(self, battle: Battle, action_type: str, payload: dict[str, Any]) -> None:
        if self.owner is None:
            return
        if action_type not in {"attack", "skill"}:
            return
        if action_type == "skill" and getattr(
            self.owner.skill_map().get(str(payload.get("skill_code") or "")),
            "preserves_stealth_on_use", False,
        ):
            return
        if action_type == "attack" and (
            self.bonus_attack_on_attack_break != 0 or self.ignore_shield_on_attack_break
        ):
            self.owner.add_status(
                NextAttackBuffStatus(
                    self.attack_break_buff_name,
                    bonus_attack=self.bonus_attack_on_attack_break,
                    ignore_shield=self.ignore_shield_on_attack_break,
                    description=self.attack_break_buff_description,
                )
            )
            battle.log(f"{self.owner.name} 因现身发动突袭，这次普攻伤害 +1 且破魔。")
        self.owner.remove_status(self, battle)


@readonly_query_methods('modify_attack_actions_per_turn')
class AttackCountTrait(Trait):
    def __init__(self, attacks_per_turn: int) -> None:
        super().__init__(f"攻击 {attacks_per_turn} 次", f"每回合可攻击 {attacks_per_turn} 次。")
        self.attacks_per_turn = attacks_per_turn

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return max(value, self.attacks_per_turn)


class FlyingTrait(Trait):
    def __init__(self) -> None:
        super().__init__("飞行", "移动时无视其他单位。")

    def original_text(self) -> str:
        # Granted flight (e.g. 飞王魔术) has no row on the owner's card.
        return super().original_text() or "飞行"

    def bind(self, owner: HeroUnit) -> "FlyingTrait":
        super().bind(owner)
        owner.ignore_units_while_moving = True
        owner.has_flying = True
        return self

    @staticmethod
    def refresh_flight_state(owner: Unit, *, suppressing: bool = False) -> None:
        """Keep native suppression and independent temporary flight compatible."""
        native = any(isinstance(trait, FlyingTrait) for trait in owner.traits)
        suppressed = suppressing or any(getattr(status, "suppresses_native_flying", False)
                                        for status in owner.statuses)
        temporary = any(getattr(status, "provides_temporary_flight", False)
                        for status in owner.statuses)
        if native:
            owner.has_flying = (not suppressed and not owner.innate_traits_suppressed()) or temporary
            owner.ignore_units_while_moving = owner.has_flying or any(
                getattr(trait, "grants_pass_through", False) for trait in owner.traits
                if not owner.innate_traits_suppressed())


class OverhealTrait(Trait):
    def __init__(self) -> None:
        super().__init__("超量生命", "回复时可以超过基础生命上限。")

    def bind(self, owner: HeroUnit) -> "OverhealTrait":
        super().bind(owner)
        owner.allow_overheal = True
        return self


class BlockCounterTrait(Trait):
    def __init__(self) -> None:
        super().__init__("可格挡反击", "拥有格挡与反击两个连锁速度 2 的行动。")

    def grants_block_counter(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner


class StationaryRecoveryTrait(Trait):
    def __init__(self) -> None:
        super().__init__("原地回复", "若本回合未移动，则回魔并回血。")

    def ai_move_departure_score(self, score: float) -> float:
        owner = self.owner
        if owner is None:
            return score
        score -= min(1.0, max(0.0, owner.max_mana() - owner.current_mana)) * 18.0
        if not owner.cannot_heal:
            score -= min(0.25, max(0.0, owner.max_health - owner.current_hp)) * 120.0
        return score

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.owner is None or self.owner.moved_this_turn:
            return
        self.owner.gain_mana(1)
        battle.heal(HealContext(source=self.owner, target=self.owner, amount=0.25, action_name="原地回复"))


class PrecisionTrainingTrait(Trait):
    PROC_TAG = "precision_training_slow_proc"
    CHECKED_TAG = "precision_training_slow_checked"

    def __init__(self) -> None:
        super().__init__("压制射击", "普攻有 1/3 概率附带破魔减速，使目标下回合速度 -2，最低到 1。")

    def _is_owners_attack(self, ctx: DamageContext) -> bool:
        return (
            self.owner is not None
            and ctx.source is not None
            and ctx.source.unit_id == self.owner.unit_id
            and "attack" in ctx.tags
            and not ctx.is_skill
            and ctx.target.unit_id != self.owner.unit_id
        )

    def _roll_proc(self, battle: Battle, tags: set[str]) -> None:
        if self.CHECKED_TAG in tags:
            return
        tags.add(self.CHECKED_TAG)
        if battle.roll_chance(1 / 3, action_name="精兵压制判定",
                              beneficiary_player_id=self.owner.player_id):
            tags.add(self.PROC_TAG)

    def _apply_slow(self, battle: Battle, target: HeroUnit) -> None:
        amount = min(2, max(0, target.stat("speed") - 1)) / 3 if direct_scoring() else 2
        target.add_status(SlowStatus(amount, duration=1), source_component=self)
        battle.log(f"{target.name} 被精兵压制，下一回合速度下降。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if not self._is_owners_attack(ctx):
            return
        if direct_scoring():
            ctx.tags.add(self.CHECKED_TAG)
            ctx.tags.add(self.PROC_TAG)
            return
        if getattr(battle, "_ai_probe_active", False):
            return
        self._roll_proc(battle, ctx.tags)

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if not self._is_owners_attack(ctx):
            return
        if self.PROC_TAG not in ctx.tags:
            return
        self._apply_slow(battle, ctx.target)  # type: ignore[arg-type]

    def on_damage_cancelled(self, battle: Battle, ctx: DamageContext) -> None:
        if not self._is_owners_attack(ctx):
            return
        if self.PROC_TAG not in ctx.tags or not ctx.shield_consumed:
            return
        self._apply_slow(battle, ctx.target)  # type: ignore[arg-type]


class MagicImmuneWhenAttackOneTrait(Trait):
    def __init__(self) -> None:
        super().__init__("攻一魔免", "攻击为 1 时不受技能影响。")

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self.owner is None:
            return
        if ctx.target.unit_id != self.owner.unit_id or not ctx.is_skill or not ctx.is_hostile or ctx.from_field_effect:
            return
        if self.owner.stat("attack") <= 1 and not ctx.ignore_magic_immunity:
            ctx.cancelled = True
            ctx.reason = f"{self.owner.name} 当前攻击为 1，进入魔免状态。"


class EllieWardTrait(Trait):
    def __init__(self) -> None:
        super().__init__("技能后免伤", "本回合已使用过主动技能的单位无法再伤害此单位。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self.owner is None or ctx.source is None:
            return
        if ctx.target.unit_id != self.owner.unit_id:
            return
        if ctx.source.performed_active_skill:
            ctx.cancelled = True
            ctx.preserve_followup_effects = True
            ctx.reason = f"{ctx.source.name} 已使用过主动技能，本回合无法伤害 {self.owner.name}。"


class NoMoveActiveSkillImmunityTrait(Trait):
    def __init__(self) -> None:
        super().__init__("静止克制", "没有移动过的敌方单位，其主动技能对自己无效。")

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self.owner is None:
            return
        if ctx.target.unit_id != self.owner.unit_id:
            return
        if ctx.is_skill and ctx.is_hostile and not ctx.from_field_effect and not ctx.actor.moved_this_turn:
            ctx.cancelled = True
            ctx.reason = f"{ctx.actor.name} 本回合尚未移动，主动技能对 {self.owner.name} 无效。"


class SelfBuffSkill(Skill):
    def __init__(self, code: str, name: str, description: str, **kwargs: Any) -> None:
        super().__init__(code, name, description, target_mode="self", **kwargs)

    def apply_to_self(self, battle: Battle, actor: HeroUnit) -> None:
        raise NotImplementedError

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        self.apply_to_self(battle, actor)
        if not actor.skill_non_damage_effects_blocked():
            battle.record_skill_effect(actor)

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        return {
            "cells": [actor.position.to_dict()] if actor.position else [],
            "target_unit_ids": [actor.unit_id],
            "secondary_cells": [],
            "requires_target": False,
        }


class ShensuSkill(SelfBuffSkill):
    def ai_fusion_preparation_blocked(self, actor: Unit) -> bool:
        return self.code == "shensu" and (actor.move_used or actor.cannot_move or actor.cannot_normal_move)

    def ai_self_buff_score(self, context: AISkillScoreContext) -> float:
        actor, battle = context.actor, context.battle
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None and not unit.banished]
        if (not enemies or actor.cannot_move or actor.cannot_normal_move
                or actor.remaining_normal_move_distance(battle) == 0):
            return -6.0
        nearest = min(context.shared.unit_distance(battle, actor, unit) for unit in enemies)
        bonus = 10.0 if self.code == "big_shensu" else 0.0
        return (30.0 + bonus) if nearest > actor.normal_move_distance() else (8.0 + bonus)

    def __init__(self) -> None:
        super().__init__(
            "shensu",
            "神速",
            "普通技能：费 1 魔，本回合内下一次普通移动的格数 +3。",
            mana_cost=1,
            max_uses_per_turn=1,
        )

    def apply_to_self(self, battle: Battle, actor: HeroUnit) -> None:
        existing = actor.get_status("神速")
        if existing is not None:
            actor.remove_status(existing, battle)
        actor.add_status(NextNormalMoveBoostStatus(3), source_component=self)
        battle.log(f"{actor.name} 获得了神速，本回合下一次普通移动格数 +3。")


class InstantMoveReactionMixin:
    """Instant moves that select the same single landing cell in either window."""

    ai_owned_reaction_only = True
    ai_reaction_score_phase = "after_hidden_source"

    def reaction_preview(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> dict[str, Any]:
        return self.preview(battle, actor)

    def can_react_with_payload(
        self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction,
        payload: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        try:
            payload_position(payload or {})
        except (ActionError, TypeError, ValueError):
            return False, f"请先在棋盘上选择【{self.name}】的落点。"
        if actor.cannot_move or actor.position is None:
            return False, "当前无法位移。"
        return super().can_react_with_payload(battle, actor, queued_action, payload)

    def ai_reaction_score(self, context: AIReactionScoreContext) -> float:
        # Hero-specific scoring (e.g. storm crossing damage) takes precedence.
        destination = context.destination()
        if (destination is None or context.actor.unit_id not in context.queued_action.reaction_target_unit_ids
                or context.destination_still_targeted(destination)):
            return -1000.0
        threat = context.threat(context.actor)
        if threat <= 0:
            return -1000.0
        skill_context = context.skill_context(self.code)
        return threat + skill_context.move_score(destination, skill_context.hero_style()) / 2.0

    def ai_lightweight_reaction_candidates(
        self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction,
    ) -> list[tuple[float, dict[str, Any]]]:
        window = battle.pending_chain
        if (window is None or actor.position is None
                or actor.unit_id not in queued_action.reaction_target_unit_ids):
            return []
        option = next((entry for entry in window.options_by_unit.get(actor.unit_id, ())
                       if entry.action_code == self.code), None)
        if option is None:
            return []
        # Use the offered cells once. A short escape conserves distance-based mana.
        danger = set(queued_action.target_cells)
        cells = (payload_position(cell) for cell in option.preview.get("cells", ()))
        safe = (cell for cell in cells if danger.isdisjoint(battle.unit_cells_at(actor, cell)))
        destination = min(safe, key=actor.position.distance_to, default=None)
        if destination is None:
            return []
        return [(90.0, {"type": "chain_react", "unit_id": actor.unit_id,
                        "action_code": self.code, **destination.to_dict()})]


class DashMoveSkill(Skill):
    is_displacement_skill = True
    def __init__(
        self,
        code: str,
        name: str,
        description: str,
        *,
        max_distance: int,
        mana_cost: float,
        max_uses_per_turn: int,
        straight_only: bool = False,
        ignore_units: bool = False,
        allow_anywhere: bool = False,
        exact_distance: int | None = None,
    ) -> None:
        super().__init__(
            code,
            name,
            description,
            mana_cost=mana_cost,
            max_uses_per_turn=max_uses_per_turn,
            target_mode="cell",
        )
        self.max_distance = max_distance
        self.straight_only = straight_only
        self.ignore_units = ignore_units
        self.allow_anywhere = allow_anywhere
        self.exact_distance = exact_distance

    def can_use(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.cannot_move:
            return False, f"{actor.name} 当前无法移动。"
        return True, ""

    def prepay_resources(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any] | None = None) -> None:
        if payload and ('x' in payload or 'y' in payload or payload.get('type') in ('skill', 'chain_react')):
            destination = payload_position(payload)
            if destination == actor.position or not battle.can_place_unit(actor, destination, ignore=actor, mover=actor):
                raise ActionError("请选择合法的位移落点。")
            battle.find_path(actor, destination, max_distance=self.max_distance, exact_distance=self.exact_distance,
                             straight_only=self.straight_only, ignore_units=self.ignore_units, allow_anywhere=self.allow_anywhere)
        super().prepay_resources(battle, actor, payload)

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        destination = payload_position(payload)
        battle.move_unit(
            actor,
            destination,
            via_skill=True,
            straight_only=self.straight_only,
            ignore_units=self.ignore_units,
            allow_anywhere=self.allow_anywhere,
            max_distance=self.max_distance,
            exact_distance=self.exact_distance,
            tags={self.code},
        )

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        if actor.cannot_move:
            return {"cells": [], "target_unit_ids": [], "secondary_cells": [], "requires_target": True}
        cells = battle.reachable_positions(
            actor,
            max_distance=self.max_distance,
            exact_distance=self.exact_distance,
            straight_only=self.straight_only,
            ignore_units=self.ignore_units,
            allow_anywhere=self.allow_anywhere,
        )
        return {"cells": positions_to_dict(cells), "target_unit_ids": [], "secondary_cells": [], "requires_target": True}


class WindowChargeSkill(Skill):
    def __init__(
        self,
        code: str,
        name: str,
        description: str,
        *,
        window_rounds: int,
        window_uses: int,
        mana_cost: float = 0.0,
        cooldown_turns: int = 0,
        max_uses_per_turn: Optional[int] = None,
        max_uses_per_battle: Optional[int] = None,
        target_mode: str = "none",
        passive: bool = False,
        timing: str = "active",
        direction_mode: str = "none",
    ) -> None:
        super().__init__(
            code,
            name,
            description,
            mana_cost=mana_cost,
            cooldown_turns=cooldown_turns,
            max_uses_per_turn=max_uses_per_turn,
            max_uses_per_battle=max_uses_per_battle,
            target_mode=target_mode,  # type: ignore[arg-type]
            passive=passive,
            timing=timing,  # type: ignore[arg-type]
            direction_mode=direction_mode,  # type: ignore[arg-type]
        )
        self.window_rounds = max(1, int(window_rounds))
        self.window_duration_turns = self.window_rounds
        self.base_window_uses = max(0, int(window_uses))
        self.bonus_window_uses = 0
        self.window_remaining_turns = 0
        self.window_remaining_uses = 0

    def total_window_uses(self) -> int:
        return max(0, self.base_window_uses + self.bonus_window_uses)

    def window_is_active(self) -> bool:
        return self.window_remaining_turns > 0

    def available_uses(self) -> int:
        if self.window_is_active():
            return max(0, self.window_remaining_uses)
        return self.total_window_uses()

    def use_cost(
        self,
        battle: Battle,
        actor: HeroUnit,
        payload: Optional[dict[str, Any]] = None,
    ) -> int:
        return 1

    def can_use(
        self,
        battle: Battle,
        actor: HeroUnit,
        payload: Optional[dict[str, Any]] = None,
    ) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cost = max(1, self.use_cost(battle, actor, payload))
        if cost > self.available_uses():
            return False, "当前窗口剩余次数不足。"
        return True, ""

    def can_react_to(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if self.available_uses() <= 0:
            return False, "当前窗口剩余次数已用完。"
        return True, ""

    def can_react_with_payload(
        self,
        battle: Battle,
        actor: HeroUnit,
        queued_action: QueuedAction,
        payload: Optional[dict[str, Any]] = None,
    ) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        cost = max(1, self.use_cost(battle, actor, payload))
        if cost > self.available_uses():
            return False, "当前窗口剩余次数不足。"
        return True, ""

    def prepay_resources(
        self,
        battle: Battle,
        actor: HeroUnit,
        payload: Optional[dict[str, Any]] = None,
    ) -> None:
        cost = max(1, self.use_cost(battle, actor, payload))
        available = self.available_uses()
        if cost > available:
            raise ActionError("当前窗口剩余次数不足。")
        actor.spend_mana(self.mana_cost_for_payload(battle, actor, payload))
        if not self.window_is_active():
            self.window_remaining_turns = self.window_duration_turns
            self.window_remaining_uses = self.total_window_uses()
        self.window_remaining_uses = max(0, self.window_remaining_uses - cost)
        self.uses_this_turn += cost
        self.uses_this_battle += cost
        if self.cooldown_turns:
            self.cooldown_remaining = self.cooldown_turns

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        super().on_any_turn_end(battle, ended_player_id)

    def on_owner_turn_start(self, battle: Battle) -> None:
        super().on_owner_turn_start(battle)
        if not self.window_is_active():
            return
        self.window_remaining_turns = max(0, self.window_remaining_turns - 1)
        if self.window_remaining_turns == 0:
            self.window_remaining_uses = 0

    def increase_window_uses(self, amount: int, *, apply_to_active_window: bool = True) -> None:
        delta = max(0, int(amount))
        if delta <= 0:
            return
        self.bonus_window_uses += delta
        if apply_to_active_window and self.window_is_active():
            self.window_remaining_uses += delta

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data.update(
            {
                "window_rounds": self.window_rounds,
                "window_total_uses": self.total_window_uses(),
                "window_active": self.window_is_active(),
                "window_remaining_uses": self.available_uses(),
                "window_remaining_turns": self.window_remaining_turns,
            }
        )
        return data


class MultiTargetChainShieldSkill(Skill):
    ai_reaction_shield = True
    shield_amount = 1

    def ally_targets(self, battle: Battle, actor: HeroUnit) -> list[HeroUnit]:
        return [
            unit
            for unit in battle.effect_units(battle.player_units(actor.player_id))
            if unit.position is not None
            and battle.effect_recipient(unit).can_gain_new_shields()
            and not battle.effect_recipient(unit).skill_non_damage_effects_blocked()
            and actor.position is not None
            and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
        ]

    def threatened_allies(
        self,
        battle: Battle,
        actor: HeroUnit,
        queued_action: QueuedAction,
        *,
        ignore_existing_shields: bool = False,
    ) -> list[HeroUnit]:
        threatened: list[HeroUnit] = []
        seen: set[str] = set()
        for unit_id in queued_action.reaction_target_unit_ids:
            unit = battle.units.get(unit_id)
            if unit is None or unit.player_id != actor.player_id or unit.position is None or unit.banished or not unit.alive:
                continue
            unit = battle._reaction_effect_recipient(unit, queued_action)
            if unit.unit_id in seen or not battle.target_can_chain_against(unit, queued_action):
                continue
            seen.add(unit.unit_id)
            if not ignore_existing_shields and battle.shield_auto_blocks_chain(unit, queued_action):
                continue
            threatened.append(unit)  # type: ignore[arg-type]
        return threatened

    def selectable_targets(
        self,
        battle: Battle,
        actor: HeroUnit,
        queued_action: QueuedAction,
        *,
        ignore_existing_shields: bool = False,
    ) -> list[HeroUnit]:
        threatened_ids = {
            unit.unit_id
            for unit in self.threatened_allies(
                battle,
                actor,
                queued_action,
                ignore_existing_shields=ignore_existing_shields,
            )
        }
        return [unit for unit in self.ally_targets(battle, actor) if unit.unit_id in threatened_ids]

    def affordable_target_limit(self, battle: Battle, actor: HeroUnit,
                                queued_action: Optional[QueuedAction] = None) -> int:
        if self.extra_turn_use_provider(battle, actor) is not None:
            return 99
        multiplier = (
            max(0.0, float(queued_action.payload.get("reaction_mana_multiplier", 1.0) or 1.0))
            if queued_action is not None else 1.0
        )
        cost_per_target = self.mana_cost * multiplier
        extra_cost = 0.0
        for effect in list(battle.field_effects):
            extra_cost = effect.modify_skill_mana_cost(battle, actor, self, None, extra_cost)
        if cost_per_target <= 0:
            return 99 if actor.current_mana + 1e-9 >= extra_cost else 0
        return max(0, int((actor.current_mana - extra_cost + 1e-9) // cost_per_target))

    def can_react_to(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if self.affordable_target_limit(battle, actor, queued_action) < 1:
            return False, "魔力不足。"
        return True, ""

    def mana_cost_for_payload(
        self,
        battle: Battle,
        actor: HeroUnit,
        payload: Optional[dict[str, Any]] = None,
    ) -> float:
        if self.extra_turn_use_provider(battle, actor) is not None:
            return 0.0
        if payload is None or (not payload.get("target_unit_id") and not payload.get("target_unit_ids")):
            target_count = 1
        else:
            target_count = len(battle.effect_units(payload_target_units(battle, payload)))
        cost = float(target_count * self.mana_cost)
        if self.is_reaction and battle.pending_chain is not None:
            multiplier = float(battle.pending_chain.queued_action.payload.get("reaction_mana_multiplier", 1.0) or 1.0)
            cost *= max(0.0, multiplier)
        for component in list(actor.iter_components()):
            if component is self:
                continue
            cost = component.modify_skill_mana_cost(battle, actor, self, payload, cost)
        for effect in list(battle.field_effects):
            cost = effect.modify_skill_mana_cost(battle, actor, self, payload, cost)
        return round(max(0.0, cost), 2)

    def mana_cost_text(self) -> Optional[str]:
        return f"费 {int(self.mana_cost) if float(self.mana_cost).is_integer() else self.mana_cost} 魔/目标"

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        # A custom wall can charge one fixed fee for any number of targets.
        # Only quote a linear price when the normal one-target rate applies.
        if type(self).mana_cost_for_payload is MultiTargetChainShieldSkill.mana_cost_for_payload:
            rate = self.mana_cost
            if self.is_reaction and battle.pending_chain is not None:
                payload = battle.pending_chain.queued_action.payload
                rate *= max(0.0, float(payload.get("reaction_mana_multiplier", 1.0) or 1.0))
            if data["mana_cost"] == rate or data["extra_turn_uses_available"]:
                data["mana_cost_per_target"] = data["mana_cost"]
        if (type(self).react is MultiTargetChainShieldSkill.react
                and type(self).apply_shields is MultiTargetChainShieldSkill.apply_shields):
            data["temporary_shield_gain"] = self.shield_amount
        return data

    def can_react_with_payload(
        self,
        battle: Battle,
        actor: HeroUnit,
        queued_action: QueuedAction,
        payload: Optional[dict[str, Any]] = None,
    ) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        reaction_payload = dict(payload or {})
        selectable_units = self.selectable_targets(battle, actor, queued_action, ignore_existing_shields=True)
        selectable = {unit.unit_id for unit in selectable_units}
        if not reaction_payload.get("target_unit_id") and not reaction_payload.get("target_unit_ids"):
            if actor.unit_id in selectable:
                reaction_payload["target_unit_id"] = actor.unit_id
            elif len(selectable) == 1:
                reaction_payload["target_unit_id"] = next(iter(selectable))
        try:
            targets = self.chosen_targets(battle, actor, reaction_payload)
        except ActionError as exc:
            return False, str(exc)
        if not targets:
            return False, "需要选择至少一个目标。"
        if any(target.unit_id not in selectable for target in targets):
            return False, "存在不能被当前护盾保护的目标。"
        if len(targets) > self.affordable_target_limit(battle, actor, queued_action):
            return False, "当前资源不足，无法同时保护这么多目标。"
        return True, ""

    def chosen_targets(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[HeroUnit]:
        valid_targets: list[HeroUnit] = []
        seen: set[str] = set()
        target_ids = battle.payload_target_unit_ids(payload)
        if not target_ids:
            target_ids = [str(payload.get("target_unit_id"))] if payload.get("target_unit_id") else []
        for target_id in target_ids:
            target = battle.units.get(target_id)
            if target is None or not target.alive or target.banished:
                continue
            target = battle.effect_recipient(target)
            ensure_ally(actor, target)
            battle.require_unit_target_in_range_and_line(
                actor,
                target,
                actor.targeting_range(),
                action_name=self.name,
            )
            if target.unit_id in seen:
                continue
            seen.add(target.unit_id)
            valid_targets.append(target)
        return valid_targets

    def apply_shields(self, battle: Battle, actor: HeroUnit, targets: list[HeroUnit]) -> None:
        for target in battle.effect_units(targets):
            if not target.can_gain_new_shields() or target.skill_non_damage_effects_blocked():
                continue
            if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=self.name):
                continue
            target.add_temporary_shields(self.shield_amount)
            battle.record_skill_effect(target)
            battle.log(f"{target.name} 获得了 {self.shield_amount} 层临时护盾。")

    def react(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any], queued_action: QueuedAction) -> None:
        selectable_units = self.selectable_targets(battle, actor, queued_action, ignore_existing_shields=True)
        selectable = {unit.unit_id: unit for unit in selectable_units}
        reaction_payload = dict(payload)
        if not reaction_payload.get("target_unit_id") and not reaction_payload.get("target_unit_ids"):
            if actor.unit_id in selectable:
                reaction_payload["target_unit_id"] = actor.unit_id
            elif len(selectable) == 1:
                reaction_payload["target_unit_id"] = next(iter(selectable))
        # Declaration already checked range and paid for the selected targets. A
        # faster reaction may move one of them before this shield resolves.
        target_ids = battle.payload_target_unit_ids(reaction_payload)
        targets = [selectable[target_id] for target_id in target_ids if target_id in selectable]
        if not targets:
            battle.log(f"{actor.name} 的【{self.name}】因目标已离开保护范围而未能生效。")
            return
        self.apply_shields(battle, actor, targets)

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        return multi_unit_selection_preview(
            self.ally_targets(battle, actor),
            max_targets=self.affordable_target_limit(battle, actor),
        )

    def reaction_preview(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> dict[str, Any]:
        return multi_unit_selection_preview(
            self.selectable_targets(battle, actor, queued_action),
            max_targets=self.affordable_target_limit(battle, actor, queued_action),
        )


class MagicWallSkill(MultiTargetChainShieldSkill):
    shield_amount = 1

    def __init__(self) -> None:
        super().__init__(
            "magic_wall",
            "魔墙",
            "被动技能：连锁速度 2，可选择多个当前受影响的己方目标；每个目标费 1 魔，各获得 1 层临时护盾，只持续到这次连锁结束。",
            mana_cost=1,
            target_mode="ally",
            timing="passive",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        raise ActionError("魔墙只能通过连锁使用。")

    def can_react_to(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.source_player_id == actor.player_id:
            return False, "只能对敌方动作连锁。"
        if not self.selectable_targets(battle, actor, queued_action):
            return False, "当前动作没有影响到可施放魔墙的己方目标。"
        return True, ""


class LightWallSkill(MultiTargetChainShieldSkill):
    ai_paid_reaction_shield = True

    shield_amount = 1

    def __init__(self) -> None:
        super().__init__(
            "light_wall",
            "光墙",
            "被动技能：连锁速度 2，可选择多个当前受影响的己方目标；每个目标费 1 魔，各获得 1 层临时护盾，只持续到这次连锁结束。",
            mana_cost=1,
            target_mode="ally",
            timing="passive",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        raise ActionError(f"{self.name}只能通过连锁使用。")

    def can_react_to(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.source_player_id == actor.player_id:
            return False, "只能对敌方动作连锁。"
        if not self.selectable_targets(battle, actor, queued_action):
            return False, f"当前动作没有影响到可施放{self.name}的己方目标。"
        return True, ""


class StoneWallSkill(MultiTargetChainShieldSkill):
    shield_amount = 1

    def __init__(self) -> None:
        super().__init__(
            "stone_wall",
            "石墙",
            "被动技能：连锁速度 2，可选择多个当前受影响的己方目标；每个目标费 1 魔，各获得 1 层临时护盾，只持续到这次连锁结束。",
            mana_cost=1,
            target_mode="ally",
            timing="passive",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        raise ActionError("石墙只能通过连锁使用。")

    def can_react_to(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.source_player_id == actor.player_id:
            return False, "只能对敌方动作连锁。"
        if not self.selectable_targets(battle, actor, queued_action):
            return False, "当前动作没有影响到可施放石墙的己方目标。"
        return True, ""


class DrainManaSkill(Skill):
    def ai_control_bonus(self, context: AISkillScoreContext, targets: list[Unit]) -> float:
        return sum(min(unit.current_mana, 1.0) * 45.0
                   for unit in targets if unit.player_id != context.actor.player_id)

    def ai_extra_effect_applies(self, target):
        return target.current_mana > 0

    def ai_hostile_target_impact(self, battle, actor, payload, target):
        return False if target.current_mana <= 0 and target.total_shields() <= 0 else None

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return context.shared.drain_mana_score(context)

    def __init__(self) -> None:
        super().__init__("drain_mana", "吸魔", "命中后令目标魔力 -1，自身魔力 +1。", target_mode="enemy", max_uses_per_turn=1)

    def can_use(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if ok and payload and payload.get("target_unit_id"):
            target = battle.units.get(str(payload["target_unit_id"]))
            if target is not None and target.player_id == actor.player_id:
                return False, "只能选择敌方单位。"
        return ok, reason

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        ensure_enemy(actor, target)
        if not battle.is_declared_resolution(actor, payload, {"skill"}):
            ensure_distance(actor, target, self.direct_unit_target_range(battle, actor, payload))
        target_ctx = battle.validate_target(actor, target, action_name="吸魔", is_skill=True,
                                            is_hostile=True, record_effect_on_validation=False)
        if target_ctx.cancelled:
            battle.log(target_ctx.reason)
            return
        if is_mana_drain_immune(target):
            battle.log(f"{target.name} 无法被吸魔。")
            return
        lost = target.drain_mana(1.0)
        actor.gain_mana(lost)
        if lost > 0:
            battle.record_skill_effect(target)
        battle.log(f"{actor.name} 吸取了 {target.name} 的 {lost} 点魔力。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        reach = self.direct_unit_target_range(battle, actor)
        targets = [unit for unit in battle.enemy_units(actor.player_id)
                   if battle.unit_target_in_range_and_line(actor, unit, reach)]
        return {"cells": [cell.to_dict() for unit in targets for cell in battle.unit_cells(unit)],
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}


class HardenSkill(SelfBuffSkill):
    def ai_self_buff_score(self, context: AISkillScoreContext) -> float:
        return 28.0 if context.actor.current_hp <= 0.75 else 12.0

    def __init__(self) -> None:
        super().__init__(
            "harden",
            "变硬",
            "守 +1，持续 2轮。",
            mana_cost=1,
            max_uses_per_turn=1,
        )

    def can_use(self, battle: Battle, actor: HeroUnit, payload: Optional[dict[str, Any]] = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.has_status("变硬"):
            return False, "变硬效果尚未结束。"
        return True, ""

    def apply_to_self(self, battle: Battle, actor: HeroUnit) -> None:
        if actor.has_status("变硬"):
            raise ActionError("变硬效果尚未结束。")
        actor.add_status(
            StatModifierStatus(
                "变硬",
                defense_delta=1,
                duration=2,
                tick_scope="owner_turn_start",
                description="守 +1。",
            ),
            source_component=self,
        )
        battle.log(f"{actor.name} 进入变硬状态。")


class PierceSkill(Skill):
    ai_area_bonus_codes = frozenset({
        "pierce", "hell_spear", "hell_spear_free", "hell_ranged_spear",
        "hell_ranged_spear_free", "large_pierce_plus",
    })

    def __init__(self) -> None:
        super().__init__(
            "pierce",
            "穿刺",
            "主动技能：费 1.5 魔，每回合最多 2 次，逐格选择一段连续直线 2 格；只要整段里至少有一格紧贴自己就算合法，贴边时按实际存在的格子结算。",
            mana_cost=1.5,
            max_uses_per_turn=2,
            target_mode="cell",
        )

    def directions(self) -> list[tuple[int, int]]:
        return [
            (-1, -1),
            (-1, 0),
            (-1, 1),
            (0, -1),
            (0, 1),
            (1, -1),
            (1, 0),
            (1, 1),
        ]

    def selectable_cells(self, battle: Battle, actor: HeroUnit) -> list[Position]:
        return dedupe_positions([cell for pattern in self.patterns(battle, actor) for cell in pattern])

    def patterns(self, battle: Battle, actor: HeroUnit) -> list[list[Position]]:
        patterns: list[list[Position]] = []
        seen: set[tuple[tuple[int, int], ...]] = set()
        actor_cells = {(cell.x, cell.y) for cell in battle.unit_cells(actor)}
        origins = battle.unit_cells(actor) or ([actor.position] if actor.position else [])
        for origin in origins:
            for pattern in localized_line_patterns(
                battle,
                origin,
                self.directions(),
                2,
                max_distance=2,
                touch_distance=1,
            ):
                if any((cell.x, cell.y) in actor_cells for cell in pattern):
                    continue
                key = pattern_signature(pattern)
                if key in seen:
                    continue
                seen.add(key)
                patterns.append(pattern)
        return patterns

    def chosen_cells(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        units = battle.effect_units_at_cells(cells)
        if battle.is_declared_resolution(actor, payload, {"skill"}):
            declared = set(battle.resolving_action.target_unit_ids)
            units = [unit for unit in units if unit.unit_id in declared]
        for unit in units:
            battle.resolve_damage(
                DamageContext(
                    source=actor,
                    target=unit,
                    attack_power=actor.stat("attack"),
                    is_skill=True,
                    action_name=self.name,
                    area_cell_hits=battle.unit_hit_count_for_cells(unit, cells),
                    tags={"skill", "attack", "pierce"},
                )
            )

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[HeroUnit]:
        return list(battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload)))  # type: ignore[return-value]


class KnockbackSkill(Skill):
    is_displacement_skill = True

    def moves_owner_on_use(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any] | None) -> bool:
        return False

    ai_reaction_score_phase = "after_hidden_source"

    def __init__(self) -> None:
        super().__init__(
            "knockback",
            "震开",
            "被动：连锁速度 2，被敌方攻击或主动技能影响时，先获得 1 层护盾，再将周围单位尽量向外推开 1 格。",
            mana_cost=1,
            timing="passive",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        raise ActionError("震开只能通过连锁使用。")

    def ai_reaction_score(self, context: AIReactionScoreContext) -> float:
        battle, actor = context.battle, context.actor
        proxy_target = context.proxy_target()
        if battle.field_effects:
            from wujiang.tactical.heroes.ancient_orc import roar_invalidates_displacement

            if roar_invalidates_displacement(battle, lambda: self.apply_from_center(battle, proxy_target)):
                return -1000.0
        threat = context.threat(proxy_target)
        # The shield is gained before the incoming effect even when immunity
        # prevents the push or the current attack's damage.
        shield_value = 65.0 if proxy_target.total_shields() == 0 else 30.0
        score = threat * 0.8 + 18.0 + shield_value
        adjacent_units = [
            unit for unit in battle.all_units()
            if unit.unit_id != actor.unit_id and unit.position is not None
            and battle.distance_between_units(actor, unit) <= 1
        ]
        displaced_units = [unit for unit in adjacent_units
                           if self.outward_destination(battle, proxy_target, unit) is not None]
        nearby_enemies = [unit for unit in displaced_units if unit.player_id != actor.player_id]
        nearby_allies = [unit for unit in displaced_units if unit.player_id == actor.player_id]
        future_melee_value = sum(context.damage(enemy, actor.stat("attack")) * 55.0
                                 for enemy in nearby_enemies)
        score -= min(110.0, future_melee_value)
        score -= len(nearby_allies) * 12.0
        urgent = proxy_target.current_hp <= max(0.25, threat / 100.0)
        if self.code != "hell_pressure_free" and actor.current_mana <= 1.0 + 1e-9 and not urgent:
            score -= 55.0
        return score

    def can_react_to(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.source_player_id == actor.player_id:
            return False, "只能对敌方动作连锁。"
        if battle.reaction_proxy_target(actor, queued_action) is None:
            return False, "当前动作没有影响到自己。"
        return True, ""

    def outward_destination(self, battle: Battle, actor: HeroUnit, unit: HeroUnit) -> Position | None:
        if actor.position is None or unit.position is None or unit.cannot_move:
            return None
        if (getattr(unit, "standable_terrain", False)
                or getattr(unit, "attached_to_unit_id", None)
                or unit.magic_immunity
                or unit.direct_effects_blocked()
                or unit.skill_non_damage_effects_blocked()):
            return None
        actor_cells = battle.unit_cells(actor)
        target_cells = battle.unit_cells(unit)
        if not actor_cells or not target_cells:
            return None
        pairs = sorted(
            (
                (origin.distance_to(target_cell), origin, target_cell)
                for origin in actor_cells
                for target_cell in target_cells
                if origin != target_cell
            ),
            key=lambda item: (item[0], item[2].y, item[2].x, item[1].y, item[1].x),
        )
        for _, origin, target_cell in pairs:
            dx = target_cell.x - origin.x
            dy = target_cell.y - origin.y
            step_x = 0 if dx == 0 else dx // abs(dx)
            step_y = 0 if dy == 0 else dy // abs(dy)
            destination = unit.position.offset(step_x, step_y)
            if not battle.in_bounds(destination):
                continue
            if not battle.can_place_unit(unit, destination, ignore=unit):
                continue
            if not battle.terrain_step_allowed(unit, unit.position, destination):
                continue
            if battle.is_forced_movement_blocked(destination):
                continue
            return destination
        return None

    def react(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any], queued_action: QueuedAction) -> None:
        center = battle.reaction_proxy_target(actor, queued_action) or actor
        self.apply_from_center(battle, center)

    def apply_from_center(self, battle: Battle, center: HeroUnit) -> None:
        """Apply 震开 from an explicit center when granted by another skill."""
        if center.can_gain_new_shields():
            center.shields += 1
            battle.record_skill_effect(center)
            battle.log(f"{center.name} 通过震开获得了 1 层护盾。")
        if center.position is None:
            return
        actor_cells = battle.unit_cells(center)
        actor_cell_keys = {(cell.x, cell.y) for cell in actor_cells}
        adjacent_cells = dedupe_positions(
            [
                neighbor
                for cell in actor_cells
                for neighbor in battle.neighbors(cell)
                if (neighbor.x, neighbor.y) not in actor_cell_keys
            ]
        )
        neighbors = battle.effect_units_at_cells(adjacent_cells, ignore=center)
        for unit in neighbors:
            destination = self.outward_destination(battle, center, unit)  # type: ignore[arg-type]
            if destination is None:
                continue
            try:
                battle.move_unit(
                    unit,
                    destination,
                    via_skill=True,
                    triggered_by_reaction=True,
                    max_distance=1,
                    tags={"knockback"},
                    forced=True,
                )
            except ActionError as exc:
                if str(exc) not in {"找不到可行的移动路径。", "目标位置已被占用。"}:
                    raise
                battle.log(f"{unit.name} 的震开位移因路径失效而落空。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        return {
            "cells": [actor.position.to_dict()] if actor.position else [],
            "target_unit_ids": [actor.unit_id],
            "secondary_cells": positions_to_dict(
                dedupe_positions(
                    [
                        neighbor
                        for cell in battle.unit_cells(actor)
                        for neighbor in battle.neighbors(cell)
                        if neighbor not in battle.unit_cells(actor)
                    ]
                )
            ) if actor.position else [],
            "requires_target": False,
        }

    def reaction_preview(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> dict[str, Any]:
        return self.preview(battle, battle.reaction_proxy_target(actor, queued_action) or actor)


from wujiang.tactical.settlement_reuse import AreaDamageSpec, independent_area_skill


@independent_area_skill('r18')
class MachineGunSkill(Skill):
    ai_area_bonus_codes = frozenset({"machine_gun"})
    line_length = 3

    @property
    def ai_omit_surviving_displacement_value(self) -> bool:
        return self.code == "machine_gun"

    @property
    def ai_legal_shortlist(self):
        return self.shortlist_machine_gun_lines if self.code == "machine_gun" else None

    def shortlist_machine_gun_lines(self, battle: Battle, actor: Unit, payloads: Any, shared: Any) -> list[dict]:
        attack = actor.stat("attack")

        def value(payload: dict) -> float:
            cells = shared.positions(payload.get("cells"))
            score = 0.0
            for recipient in battle.effect_units_at_cells(cells):
                hostile = recipient.player_id != actor.player_id
                if recipient.magic_immunity or (hostile and recipient.is_stealthed()):
                    continue
                if recipient.total_shields():
                    impact = 20.0
                else:
                    power = attack + max(0, battle.unit_hit_count_for_cells(recipient, cells) - 1)
                    damage = min(recipient.current_hp,
                                 battle.damage_rule.calculate_damage(power, recipient.stat("defense")))
                    impact = damage * 100.0 + (90.0 if damage >= recipient.current_hp else 0.0)
                score += impact if hostile else -1.3 * impact
            return score

        return sorted(payloads, key=value, reverse=True)[:4]

    def ai_direct_area_patterns(self, battle: Battle, actor: Unit):
        return self.patterns(battle,actor)

    def ai_direct_area_spec(self, battle: Battle, actor: Unit, payload: dict[str, Any], cells=None) -> AreaDamageSpec:
        power = actor.stat('attack')
        return AreaDamageSpec(cells if cells is not None else tuple(self.chosen_line(battle, actor, payload)),
            {'attack_power':power,'is_skill':True,'action_name':self.name,
             'tags':{'skill',self.code},'declared_source_attack':power})

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return context.r18_effect_score(self)


    def __init__(self) -> None:
        super().__init__(
            "machine_gun",
            "机枪",
            "普通技能：0魔、每回合最多1次；选择连续直线3格，其中至少一格紧贴本人身体，裁边后对双方实际受体分别结算技能伤害。",
            max_uses_per_turn=1,
            target_mode="cell",
        )

    def selectable_cells(self, battle: Battle, actor: HeroUnit) -> list[Position]:
        return dedupe_positions([cell for pattern in self.patterns(battle, actor) for cell in pattern])

    def directions(self) -> list[tuple[int, int]]:
        return [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]

    def patterns(self, battle: Battle, actor: HeroUnit) -> list[list[Position]]:
        patterns: list[list[Position]] = []
        seen: set[tuple[tuple[int, int], ...]] = set()
        actor_cells = {(cell.x, cell.y) for cell in battle.unit_cells(actor)}
        origins = battle.unit_cells(actor) or ([actor.position] if actor.position else [])
        for origin in origins:
            for pattern in localized_line_patterns(
                battle,
                origin,
                self.directions(),
                self.line_length,
                max_distance=self.line_length,
                touch_distance=1,
            ):
                if any((cell.x, cell.y) in actor_cells for cell in pattern):
                    continue
                key = pattern_signature(pattern)
                if key in seen:
                    continue
                seen.add(key)
                patterns.append(pattern)
        return patterns

    def chosen_line(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        cells = self.chosen_line(battle, actor, payload)
        units = battle.effect_units_at_cells(cells)
        if battle.is_declared_resolution(actor, payload, {"skill"}):
            declared = set(battle.resolving_action.target_unit_ids)
            units = [unit for unit in units if unit.unit_id in declared]
        for unit in units:
            battle.resolve_damage(
                DamageContext(
                    source=actor,
                    target=unit,
                    attack_power=actor.stat("attack"),
                    is_skill=True,
                    action_name=self.name,
                    area_cell_hits=battle.unit_hit_count_for_cells(unit, cells),
                    tags={"skill", self.code},
                )
            )

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        cells = self.selectable_cells(battle, actor)
        targets = [
            unit.unit_id
            for unit in battle.effect_units_at_cells(cells)
            if battle.unit_can_be_selected(unit, actor=actor)[0]
        ]
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview.update({"target_unit_ids": targets, "secondary_cells": [], "requires_target": True})
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return self.chosen_line(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[HeroUnit]:
        return battle.effect_units_at_cells(self.chosen_line(battle, actor, payload))  # type: ignore[return-value]


class HeadshotSkill(SelfBuffSkill):
    def ai_self_buff_score(self, context: AISkillScoreContext) -> float:
        actor, battle = context.actor, context.battle
        if actor.attacks_used >= actor.attack_actions_per_turn() or actor.has_status("爆头强化"):
            return -1000.0
        before = context.best_attack_score()
        with context.probe_rollback():
            self.apply_to_self(battle, actor)
            actor.performed_active_skill = True
            after = context.best_attack_score()
        return after + 20.0 if after > before + 1.0 else -1000.0

    def __init__(self) -> None:
        super().__init__(
            "headshot",
            "爆头",
            "本回合内失去周围方形普攻特性；本回合内下一次攻击伤害 +2 且破魔。",
            max_uses_per_turn=1,
        )

    def apply_to_self(self, battle: Battle, actor: HeroUnit) -> None:
        actor.add_status(HeadshotStanceStatus(duration=1), source_component=self)
        actor.add_status(
            NextAttackBuffStatus(
                "爆头强化",
                bonus_attack=2,
                ignore_shield=True,
                description="本回合内下一次攻击伤害 +2 且破魔。",
                duration=1,
                consume_on_attack_attempt=True,
                normal_attack_only=True,
            ),
            source_component=self,
        )
        battle.log(f"{actor.name} 进入爆头准备状态。")


class DefendTwiceSkill(Skill):
    def ai_ally_buff_score(self, context: AISkillScoreContext, target: Unit) -> float:
        if any(status.name == "守*2" and getattr(status, "source_unit_id", None) == context.actor.unit_id
               for status in target.statuses):
            return -1000.0
        return context.shared.ally_value(target) * 0.4 + 18.0

    def __init__(self) -> None:
        super().__init__(
            "defend_twice",
            "守*2",
            "普通技能：费 1 魔，每回合最多 1 次，可对己方单位或自己使用；目标守 +1，持续 1 轮，来自同一武将的不叠加。",
            mana_cost=1,
            max_uses_per_turn=1,
            target_mode="ally",
        )

    def can_use(self, battle: Battle, actor: HeroUnit, payload: Optional[dict[str, Any]] = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("target_unit_id"):
            target = payload_target_unit(battle, payload)
            if any(status.name == "守*2" and getattr(status, "source_unit_id", None) == actor.unit_id for status in target.statuses):
                return False, "来自同一武将的守*2效果不能叠加。"
        return True, ""

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        ensure_ally(actor, target)
        ensure_distance(actor, target, actor.targeting_range())
        existing = next(
            (
                status
                for status in target.statuses
                if isinstance(status, SourcedDefenseStatus)
                and status.name == "守*2"
                and status.source_unit_id == actor.unit_id
            ),
            None,
        )
        if existing is not None:
            raise ActionError("来自同一武将的守*2效果不能叠加。")
        target.add_status(
            SourcedDefenseStatus(
                "守*2",
                source_unit_id=actor.unit_id,
                defense_delta=1,
                duration=1,
                tick_scope="owner_turn_start",
                description="守 +1。",
            ),
            source_component=self,
        )
        battle.log(f"{target.name} 获得了来自 {actor.name} 的守*2加成。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        targets = [
            unit
            for unit in battle.player_units(actor.player_id)
            if unit.position is not None
            and actor.position is not None
            and battle.distance_between_units(actor, unit) <= actor.targeting_range()
        ]
        return {"cells": positions_to_dict([unit.position for unit in targets if unit.position]), "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [], "requires_target": True}


class HealSkill(Skill):
    def ai_heal_score(self, context: AISkillScoreContext, healed: Unit) -> float:
        return context.shared.probed_heal_score(context, self, healed)

    def __init__(self) -> None:
        super().__init__(
            "heal",
            "回血",
            "普通技能：费1魔，每回合一次，己方目标回复1/4生命；暗属性、灵体或恶魔目标改为失去1/4生命。",
            mana_cost=1,
            max_uses_per_turn=1,
            target_mode="ally",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        target = battle.effect_recipient(payload_target_unit(battle, payload))
        ensure_ally(actor, target)
        ensure_distance(actor, target, actor.targeting_range())
        if target.attribute == "暗" or target.race in {"灵体", "恶魔"}:
            battle.resolve_damage(DamageContext(source=actor, target=target, attack_power=0, raw_damage=0.25,
                                                is_skill=True, action_name="回血反转", tags={"skill", "heal_reversal"}))
            return
        ctx = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                     is_hostile=False, record_effect_on_validation=False)
        if not ctx.cancelled:
            battle.heal(HealContext(source=actor, target=target, amount=0.25, action_name="回血"))

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        targets = [unit for unit in battle.effect_units(battle.player_units(actor.player_id))
                   if unit.position and actor.position and battle.unit_can_be_selected(unit, actor=actor)[0]
                   and battle.distance_between_units(actor, unit) <= actor.targeting_range()]
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [], "requires_target": True}


class BaptismSkill(Skill):
    def ai_ally_buff_score(self, context: AISkillScoreContext, target: Unit) -> float:
        if target.magic_immunity or target.race != "人类":
            return -1000.0
        return context.shared.ally_value(target) * 0.35 + 10.0

    def __init__(self) -> None:
        super().__init__(
            "baptism",
            "洗礼",
            "普通技能：费 2 魔，仅对人类使用，使其获得 1 轮魔免。魔免只抵消敌方主动技能的伤害与效果，不会抵消场地效果。",
            mana_cost=2,
            target_mode="ally",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        ensure_ally(actor, target)
        ensure_distance(actor, target, actor.targeting_range())
        if target.race != "人类":
            raise ActionError("洗礼只能对人类使用。")
        target.add_status(MagicImmunityStatus(source_name="洗礼", duration=1), source_component=self)
        battle.log(f"{target.name} 获得了魔免（来自洗礼）。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        targets = [unit for unit in battle.player_units(actor.player_id) if unit.race == "人类" and unit.position and actor.position and battle.distance_between_units(actor, unit) <= actor.targeting_range()]
        return {"cells": positions_to_dict([unit.position for unit in targets if unit.position]), "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [], "requires_target": True}


class ChantSkill(Skill):
    def ai_ally_buff_score(self, context: AISkillScoreContext, target: Unit) -> float:
        reserve = max(4.0, max((float(getattr(skill, "mana_point_cost", 0) or 0)
                                for skill in target.skills), default=0.0))
        if (target.player_id == context.actor.player_id
                and context.shared.has_mana_point_skill(target) and target.mana_points < reserve):
            return 55.0 + context.shared.ally_value(target) * 0.25
        return -1000.0

    def __init__(self) -> None:
        super().__init__(
            "chant",
            "吟唱",
            "普通技能：不费魔，每回合最多 1 次，选择一个范内目标，令其魔力点 +2。",
            max_uses_per_turn=1,
            target_mode="unit",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        ensure_distance(actor, target, actor.targeting_range())
        gained = target.gain_mana_points(2)
        battle.log(f"{target.name} 获得了 {gained} 点魔力点。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        targets = [unit for unit in battle.all_units() if unit.position and actor.position and battle.distance_between_units(actor, unit) <= actor.targeting_range()]
        return {"cells": positions_to_dict([unit.position for unit in targets if unit.position]), "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [], "requires_target": True}


class GreatHolyLightField(BattleFieldEffect):
    def __init__(self, owner_unit_id: str, *, duration: int = 5) -> None:
        super().__init__("大圣光", "以吟游诗人为中心的持续圣光场。", duration=duration)
        self.owner_unit_id = owner_unit_id
        self.first_owner_end = True

    def get_owner_unit(self, battle: Battle) -> Optional[HeroUnit]:
        unit = battle.units.get(self.owner_unit_id)
        if unit is None:
            return None
        return unit  # type: ignore[return-value]

    def affected_cells(self, battle: Battle) -> list[Position]:
        owner = self.get_owner_unit(battle)
        if owner is None or owner.position is None or owner.banished:
            return []
        return [
            Position(x, y)
            for x in range(battle.width)
            for y in range(battle.height)
            if owner.position.distance_to(Position(x, y)) <= 5
        ]

    def board_marker(self, battle: Battle) -> str:
        return "圣"

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.get_owner_unit(battle)
        if owner is None or owner.position is None or owner.banished:
            return
        if ctx.unit.player_id == owner.player_id:
            return
        if ctx.via_skill or ctx.triggered_by_reaction:
            return
        if not any(cell.distance_to(owner.position) <= 5 for cell in battle.unit_cells_at(ctx.unit, ctx.end)):
            return
        battle.log(f"{ctx.unit.name} 触发了大圣光。")
        battle.resolve_damage(
            DamageContext(
                source=owner,
                target=ctx.unit,
                attack_power=4,
                is_skill=True,
                from_field_effect=True,
                action_name="大圣光",
                cannot_evade=True,
                tags={"holy_light"},
            )
        )

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.get_owner_unit(battle)
        if owner is None or not owner.alive:
            battle.remove_field_effect(self)
            return
        if owner.position is not None and not owner.banished:
            for unit in battle.player_units(owner.player_id):
                if unit.position is not None and not unit.banished and battle.unit_belongs_to_current_turn(unit) and any(cell.distance_to(owner.position) <= 5 for cell in battle.unit_cells(unit)):
                    existing = unit.get_status("大圣光守备")
                    if existing is not None:
                        unit.remove_status(existing, battle)
                    unit.add_status(
                        StatModifierStatus(
                            "大圣光守备",
                            defense_delta=1,
                            duration=1,
                            tick_scope="owner_turn_start",
                            description="直到下次己方回合开始前守 +1。",
                        ),
                        source_component=self,
                    )
                    battle.log(f"{unit.name} 获得了大圣光的守备加成。")
        if battle.unit_belongs_to_current_turn(owner) and self.duration is not None:
            # Five half-rounds: cast-turn end, then two further own turn ends.
            self.duration -= 1 if self.first_owner_end else 2
            self.first_owner_end = False
            if self.duration <= 0:
                battle.remove_field_effect(self)


class GreatHolyLightSkill(SelfBuffSkill):
    ai_enemy_impact_requirement = False
    def ai_field_score(self, battle: Battle, actor: Unit, targets: list[Unit], distance) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None and not unit.banished]
        nearby_enemies = sum(1 for unit in enemies if not unit.cannot_normal_move
                             and distance(battle, actor, unit) <= 5)
        if not nearby_enemies:
            return -8.0
        allies = [unit for unit in battle.player_units(actor.player_id)
                  if unit.alive and unit.position is not None and not unit.banished]
        nearby_allies = sum(1 for unit in allies if distance(battle, actor, unit) <= 5)
        return nearby_enemies * 16.0 + nearby_allies * 10.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return context.shared.field_skill_score(context)

    def __init__(self) -> None:
        super().__init__("great_holy_light", "大圣光", "大招：持续 2.5 轮，以自己为中心生成范围会变化的圣光场。", max_uses_per_battle=1)

    def apply_to_self(self, battle: Battle, actor: HeroUnit) -> None:
        battle.add_field_effect(GreatHolyLightField(actor.unit_id, duration=5))


class PassiveProtectionSkill(MultiTargetChainShieldSkill):
    shield_amount = 2

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        if (type(self).react is PassiveProtectionSkill.react
                and type(self).apply_shields is PassiveProtectionSkill.apply_shields):
            data["shield_gain"] = self.shield_amount
        return data

    def __init__(self) -> None:
        super().__init__(
            "protection",
            "保护",
            "被动技能：连锁速度 2，费 1 魔，只保护自己并获得 2 层护盾，持续到回合结束。",
            mana_cost=1,
            max_uses_per_turn=1,
            target_mode="ally",
            timing="passive",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        raise ActionError("保护只能通过连锁使用。")

    def can_react_to(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.source_player_id == actor.player_id:
            return False, "只能对敌方动作连锁。"
        proxy = battle.reaction_proxy_target(actor, queued_action)
        if proxy is not None and not proxy.can_gain_new_shields():
            return False, "目标不受护盾效果影响。"
        if proxy is None:
            return False, "当前动作没有影响到自己。"
        return True, ""

    def can_react_with_payload(
        self,
        battle: Battle,
        actor: HeroUnit,
        queued_action: QueuedAction,
        payload: Optional[dict[str, Any]] = None,
    ) -> tuple[bool, str]:
        proxy = battle.reaction_proxy_target(actor, queued_action)
        if proxy is not None:
            own_ids = {actor.unit_id, proxy.unit_id}
            if any(unit_id not in own_ids for unit_id in battle.payload_target_unit_ids(payload or {})):
                return False, "保护只能选择自身或实际承受该动作的坐骑。"
        return super().can_react_with_payload(battle, actor, queued_action, payload)

    def apply_shields(self, battle: Battle, actor: HeroUnit, targets: list[HeroUnit]) -> None:
        for target in targets:
            if not target.can_gain_new_shields():
                continue
            target.shields += self.shield_amount
            target.protection_shields += self.shield_amount
            battle.log(f"{target.name} 获得了 {self.shield_amount} 层护盾，持续到回合结束。")

    def react(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any], queued_action: QueuedAction) -> None:
        proxy_target = battle.reaction_proxy_target(actor, queued_action)
        if proxy_target is None:
            battle.log(f"{actor.name} 的【保护】因之前的连锁移走了受影响目标而落空。")
            return
        self.apply_shields(battle, actor, [proxy_target])  # type: ignore[list-item]

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        return {
            "cells": [actor.position.to_dict()] if actor.position else [],
            "target_unit_ids": [actor.unit_id],
            "secondary_cells": [],
            "requires_target": False,
        }

    def reaction_preview(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> dict[str, Any]:
        return self.preview(battle, battle.reaction_proxy_target(actor, queued_action) or actor)


class PassiveEvasionSkill(Skill):
    is_displacement_skill = True
    ai_reaction_score_phase = "after_hidden_source"

    def __init__(self) -> None:
        super().__init__(
            "evasion",
            "回避",
            "被动：连锁速度 2，每回合最多 2 次，直线移动恰好 1 格。",
            mana_cost=0.5,
            max_uses_per_turn=2,
            timing="passive",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        raise ActionError("回避只能通过连锁使用。")

    def ai_reaction_score(self, context: AIReactionScoreContext) -> float:
        destination = context.destination()
        if destination is None:
            return -5.0
        if any(component.evasion_stays_in_place(context.battle, context.actor)
               for component in context.actor.iter_components()):
            return -1000.0
        if context.destination_still_targeted(destination):
            return -50.0
        skill_context = context.skill_context(self.code)
        return (context.threat(context.proxy_target())
                + skill_context.move_score(destination, skill_context.hero_style()) / 2.0 + 18.0)

    def evade_cells(self, battle: Battle, actor: HeroUnit) -> list[Position]:
        if (actor.position is None or actor.cannot_move or getattr(actor, "attached_to_unit_id", None)
                or getattr(actor, "standable_terrain", False)):
            return []
        from wujiang.tactical.heroes.mechanics.weather_benefit import ignores_adverse_weather
        if battle.unit_in_weather("沙尘", actor) and not ignores_adverse_weather(battle, actor, "沙尘"):
            return []
        if any(component.evasion_stays_in_place(battle, actor)
               for component in actor.iter_components()):
            return [actor.position]
        cells = battle.reachable_positions(
            actor, max_distance=1, exact_distance=1, straight_only=True, ignore_units=True,
        )
        return sorted((cell for cell in cells
                       if battle.terrain_step_allowed(actor, actor.position, cell)),
                      key=lambda cell: (cell.y, cell.x))

    def declared_reaction_landing_valid(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> bool:
        return payload_position(payload) in self.evade_cells(battle, actor)

    def can_react_to(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.payload.get("cannot_evade"):
            return False, "该动作无法回避。"
        if queued_action.source_player_id == actor.player_id or actor.unit_id not in queued_action.reaction_target_unit_ids:
            return False, "当前不能回避。"
        if not self.evade_cells(battle, actor):
            return False, "没有可用于回避的落点。"
        return True, ""

    def can_react_with_payload(
        self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction,
        payload: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        payload = payload or {}
        try:
            destination = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError):
            return False, "回避需要选择落点。"
        if destination not in self.evade_cells(battle, actor):
            return False, "该位置不能用于回避。"
        return True, ""

    def react(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any], queued_action: QueuedAction) -> None:
        if payload.get("x") is None or payload.get("y") is None:
            raise ActionError("回避需要选择落点。")
        destination = Position(int(payload["x"]), int(payload["y"]))
        if destination not in self.evade_cells(battle, actor):
            raise ActionError("该位置不能用于回避。")
        original_recipient_id = battle.effect_recipient(actor).unit_id
        before = actor.position
        if destination != actor.position:
            battle.move_unit(
                actor,
                destination,
                via_skill=True,
                straight_only=True,
                ignore_units=True,
                triggered_by_reaction=True,
                max_distance=1,
                tags={"evasion"},
            )
        if queued_action.action_type == "attack":
            evaded = queued_action.payload.setdefault("evaded_unit_ids", [])
            if actor.unit_id not in evaded:
                evaded.append(actor.unit_id)
        if (queued_action.action_type == "attack"
                or (queued_action.payload.get("track_evasion_movement") and actor.position != before)):
            completed = queued_action.payload.setdefault("completed_evasion_unit_ids", [])
            if original_recipient_id not in completed:
                completed.append(original_recipient_id)
        battle.log(f"{actor.name} 使用回避{'，已移动' if before != actor.position else '，但没有位移'}。")

    def reaction_preview(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> dict[str, Any]:
        cells = self.evade_cells(battle, actor)
        return {
            "cells": [cell.to_dict() for cell in cells],
            "target_unit_ids": [],
            "secondary_cells": [actor.position.to_dict()] if actor.position else [],
            "requires_target": True,
        }


class BackstepShotSkill(Skill):
    is_displacement_skill = True
    ai_reaction_score_phase = "after_hidden_source"

    def __init__(self) -> None:
        super().__init__(
            "backstep_shot",
            "撤步射击",
            "被动技能：费 0.5 魔，连锁速度 2，受到敌方动作影响时先由玩家选择一个直线穿人的 2 格撤步落点；随后可选择是否只反击连锁来源的对象。",
            mana_cost=0.5,
            max_uses_per_turn=2,
            timing="passive",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        raise ActionError("撤步射击只能通过连锁使用。")

    def ai_reaction_score(self, context: AIReactionScoreContext) -> float:
        battle, actor, payload = context.battle, context.actor, context.payload
        threat = context.threat(context.proxy_target())
        destination = context.destination()
        if destination is None:
            return -5.0
        skill_context = context.skill_context(self.code)
        score = threat + skill_context.move_score(destination, skill_context.hero_style()) / 2.0 + 12.0
        if context.destination_still_targeted(destination):
            score -= threat + 30.0
        if payload.get("target_unit_id"):
            attacker = battle.get_unit(context.queued_action.actor_id)
            expected = context.damage(attacker, battle.basic_attack_preview_power(actor))
            score += expected * 85.0 + context.profile.aggressive_bonus
        return score

    def can_react_to(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.source_player_id == actor.player_id:
            return False, "只能连锁敌方动作。"
        if actor.unit_id not in queued_action.reaction_target_unit_ids:
            return False, "当前动作没有影响到自己。"
        if not self.retreat_cells(battle, actor):
            return False, "没有可用于撤步射击的落点。"
        return True, ""

    def retreat_cells(self, battle: Battle, actor: HeroUnit) -> list[Position]:
        if actor.position is None or actor.cannot_move:
            return []
        cells = battle.reachable_positions(actor, max_distance=2, exact_distance=2, straight_only=True, ignore_units=True)
        return sorted(cells, key=lambda cell: (cell.y, cell.x))

    def declared_reaction_landing_valid(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> bool:
        return payload_position(payload) in self.retreat_cells(battle, actor)

    def counter_target_after_retreat(
        self,
        battle: Battle,
        actor: HeroUnit,
        destination: Position,
        queued_action: QueuedAction,
    ) -> HeroUnit | None:
        source = battle.units.get(queued_action.actor_id)
        if source is None or source.player_id == actor.player_id:
            return None
        if actor.position is None:
            return None
        actual_position = actor.position
        actor.position = destination
        try:
            ok, _ = battle.attack_target_allowed(
                actor,
                source,
                ignore_stealth=battle.attack_ignores_stealth(actor, source),
            )
            return source if ok else None
        finally:
            actor.position = actual_position

    def available_retreat_cells(
        self,
        battle: Battle,
        actor: HeroUnit,
        queued_action: QueuedAction,
    ) -> list[Position]:
        return self.retreat_cells(battle, actor)

    def follow_up_target_ids_by_retreat(
        self,
        battle: Battle,
        actor: HeroUnit,
        queued_action: QueuedAction,
    ) -> dict[str, list[str]]:
        mapping: dict[str, list[str]] = {}
        for cell in self.retreat_cells(battle, actor):
            target = self.counter_target_after_retreat(battle, actor, cell, queued_action)
            mapping[f"{cell.x},{cell.y}"] = [target.unit_id] if target is not None else []
        return mapping

    def resolve_retreat_effect(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> None:
        destination = payload_position(queued_action.payload)
        battle.move_unit(
            actor,
            destination,
            via_skill=True,
            straight_only=True,
            exact_distance=2,
            ignore_units=True,
            triggered_by_reaction=True,
            max_distance=2,
            tags={"backstep"},
        )
        battle.log(f"{actor.name} 触发撤步射击。")

    def resolve_counter_effect(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> None:
        target = battle.get_unit(queued_action.payload["target_unit_id"])
        ok, _ = battle.attack_target_allowed(
            actor,
            target,
            ignore_stealth=battle.attack_ignores_stealth(actor, target),
        )
        if not ok:
            raise ActionError("撤步后无法攻击原连锁来源。")
        battle.resolve_attack_damage(actor, target, action_name="撤步反击", tags={"counter"})

    def react(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any], queued_action: QueuedAction) -> None:
        if payload.get("x") is None or payload.get("y") is None:
            raise ActionError("撤步射击需要选择落点。")
        destination = Position(int(payload["x"]), int(payload["y"]))
        if destination not in self.retreat_cells(battle, actor):
            raise ActionError("该位置不能用于撤步射击。")
        retreat_effect = battle.build_skill_effect_action(
            actor=actor,
            display_name="撤步射击",
            effect_code="backstep_retreat",
            payload={"x": destination.x, "y": destination.y},
            include_cell_units=False,
            hostile=False,
            effect_resolver=self.resolve_retreat_effect,
        )
        battle.resolve_skill_effect(actor, retreat_effect)
        if not payload.get("target_unit_id"):
            battle.log(f"{actor.name} 撤步后放弃了反击。")
            return
        target = self.counter_target_after_retreat(battle, actor, destination, queued_action)
        if target is None:
            raise ActionError("撤步后无法攻击原连锁来源。")
        if payload.get("target_unit_id") != target.unit_id:
            raise ActionError("撤步射击只能反击原连锁来源。")
        counter_effect = battle.build_skill_effect_action(
            actor=actor,
            display_name="撤步反击",
            effect_code="backstep_counter",
            payload={"target_unit_id": target.unit_id},
            target_units=[target],
            target_cells=battle.unit_cells(target),
            include_cell_units=False,
            hostile=True,
            effect_resolver=self.resolve_counter_effect,
        )
        battle.resolve_skill_effect(actor, counter_effect)

    def reaction_preview(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> dict[str, Any]:
        return {
            "cells": positions_to_dict(self.retreat_cells(battle, actor)),
            "target_unit_ids": [],
            "secondary_cells": [actor.position.to_dict()] if actor.position else [],
            "follow_up_target_ids_by_cell": self.follow_up_target_ids_by_retreat(battle, actor, queued_action),
            "requires_target": True,
        }


class StealthSkill(SelfBuffSkill):
    def next_enemy_basic_attack_is_lethal(self, battle: Battle, actor: Unit) -> bool:
        from wujiang.tactical.rooms.ai import estimate_attack_damage

        enemy = battle.peek_next_turn_unit()
        if (enemy is None or not enemy.alive or enemy.banished or enemy.position is None
                or enemy.player_id == actor.player_id or enemy.cannot_attack):
            return False
        if actor.unit_id not in battle.basic_attack_target_ids_for_payload(enemy):
            return False
        attack = {"type": "attack", "unit_id": enemy.unit_id, "target_unit_id": actor.unit_id}
        return estimate_attack_damage(battle, enemy, actor, attack,
                                      attack_power=enemy.stat("attack")) >= actor.current_hp

    def ai_self_buff_score(self, context: AISkillScoreContext) -> float:
        return max(context.profile.action_threshold + 1.0,
                   34.0 if context.actor.current_hp <= 0.75 else 18.0)

    def __init__(self) -> None:
        super().__init__("stealth", "隐身", "普通技能：费 1.5 魔，仅己方可见，直到自己第一次普攻或使用技能后解除。", mana_cost=1.5)

    def can_use(
        self,
        battle: Battle,
        actor: HeroUnit,
        payload: Optional[dict[str, Any]] = None,
    ) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        from wujiang.tactical.heroes.mechanics.weather_benefit import ignores_adverse_weather
        if battle.unit_in_weather("沙尘", actor) and not ignores_adverse_weather(battle, actor, "沙尘"):
            return False, "沙尘天气中不能使用隐身。"
        return True, ""

    def apply_to_self(self, battle: Battle, actor: HeroUnit) -> None:
        existing = actor.get_status("隐身")
        if existing is not None:
            actor.remove_status(existing, battle)
        actor.add_status(InvincibleUntilActionStatus(), source_component=self)
        glove = actor.skill_map().get("paralyzing_glove")
        if glove is not None:
            glove.cooldown_remaining = 0
            glove.uses_this_battle = max(glove.uses_this_battle - 1, 0)
        battle.log(f"{actor.name} 进入隐身状态。")
        battle.clear_all_stealth_if_all_heroes_stealthed()


class BlockSkill(SelfBuffSkill):
    def __init__(self) -> None:
        super().__init__("block", "格挡", "下一次伤害结算时守 +1。")

    def apply_to_self(self, battle: Battle, actor: HeroUnit) -> None:
        actor.add_status(
            TemporaryDefenseStatus(
                "格挡",
                defense_delta=1,
                description="下一次结算前守 +1。",
            ),
            source_component=self,
        )
        battle.log(f"{actor.name} 进入格挡姿态。")
