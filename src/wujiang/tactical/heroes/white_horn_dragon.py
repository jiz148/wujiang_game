"""R190 白角龙: half-life growth, horn drill, paired gales and damage sustain."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ai_candidate_plan import RANKED_CANDIDATES
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, payload_direction, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_geometry import ORTHOGONAL_DIRECTIONS


ATTACK_LOCK_STATUS = "黑色狂风锁攻"


def _body_frame(battle: Battle, actor: Unit) -> tuple[int, int, int, int]:
    body = battle.unit_cells(actor)
    if not body:
        raise ActionError("白角龙不在场上。")
    return min(c.x for c in body), max(c.x for c in body), min(c.y for c in body), max(c.y for c in body)


def _direction(payload: dict[str, Any]) -> tuple[int, int]:
    direction = payload_direction(payload)
    if direction not in ORTHOGONAL_DIRECTIONS:
        raise ActionError("请选择正交方向。")
    return direction


def _front_cells(battle: Battle, actor: Unit, direction: tuple[int, int],
                 *, depth: int, width: int) -> list[Position]:
    left, right, top, bottom = _body_frame(battle, actor)
    dx, dy = direction
    if dx:
        edge = right if dx > 0 else left
        near = top - (width - (bottom - top + 1)) // 2
        cells = [Position(edge + dx * step, near + side)
                 for step in range(1, depth + 1) for side in range(width)]
    else:
        edge = bottom if dy > 0 else top
        near = left - (width - (right - left + 1)) // 2
        cells = [Position(near + side, edge + dy * step)
                 for step in range(1, depth + 1) for side in range(width)]
    return sorted({cell for cell in cells if battle.in_bounds(cell)}, key=lambda c: (c.y, c.x))


def _surrounding_cells(battle: Battle, actor: Unit) -> list[Position]:
    body = set(battle.unit_cells(actor))
    return sorted({neighbor for origin in body for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                   if (dx or dy) and battle.in_bounds(neighbor := origin.offset(dx, dy))
                   and neighbor not in body}, key=lambda c: (c.y, c.x))


class WhiteHornAreaSkill(Skill):
    """One player-selected area, including declaration and all three AI routes."""

    ai_payload_value_owned = True
    ai_candidate_plan = RANKED_CANDIDATES
    target_cells_are_geometry_only = True
    excludes_caster_from_effect = True

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 4, 4)

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return (battle.payload_positions(payload, f"declared_{self.code}_cells")
                or match_payload_pattern(payload, self.patterns(battle, actor)))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.targets_at_cells(battle, actor, self.chosen_cells(battle, actor, payload))

    def targets_at_cells(self, battle: Battle, actor: Unit, cells: list[Position]) -> list[Unit]:
        return battle.effect_units_at_cells(cells, ignore=actor)

    def settlement_targets(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                           cells: list[Position]) -> list[Unit]:
        targets = self.targets_at_cells(battle, actor, cells)
        if not battle.is_declared_resolution(actor, payload, {"skill"}):
            return targets
        declared = set(battle.resolving_action.target_unit_ids)
        return [target for target in targets if target.unit_id in declared]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {f"declared_{self.code}_cells": positions_to_dict(self.chosen_cells(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        score = -12.0
        enemy_hit = False
        missing_health = max(0.0, actor.max_health - actor.current_hp)
        for target in self.targets_at_cells(battle, actor, cells):
            if target.magic_immunity:
                continue
            hits = battle.unit_hit_count_for_cells(target, cells)
            power = self.estimated_hit(battle, actor, target, hits)
            if power <= 0:
                continue
            impact = power * 200.0
            if target.total_shields() and not self.ignores_shield_for_payload(battle, actor, payload):
                impact = 10.0
            if target.dodge_charges:
                impact = min(impact, 10.0)
            if target.player_id == actor.player_id:
                score -= impact * 1.5
            else:
                score += impact
                if impact > 10.0:
                    heal = min(0.25, missing_health)
                    score += heal * 80.0 + 6.0
                    missing_health -= heal
                    if isinstance(self, WhiteMiracleSkill) and not actor.has_status(ATTACK_LOCK_STATUS):
                        score += 35.0
                    if power >= target.current_hp:
                        score += 60.0
                enemy_hit = True
        if self.is_ultimate:
            score -= 25.0
        return score if enemy_hit and score > 0 else -1000.0

    def power(self, actor: Unit) -> float:
        return actor.stat("attack")

    def estimated_hit(self, battle: Battle, actor: Unit, target: Unit, area_cell_hits: int) -> float:
        power = self.power(actor) + max(0, area_cell_hits - 1)
        return max(0.0, battle.damage_rule.calculate_damage(power, target.stat("defense")))


class WhiteMiracleSkill(WhiteHornAreaSkill):
    def __init__(self) -> None:
        super().__init__("white_miracle", "白色的奇迹",
                         "本人轮一次；范内选4×4，敌方各失结算时当前血量一半，破魔；每个真命中使本体攻+1。",
                         max_uses_per_turn=1, target_mode="cell")

    def targets_at_cells(self, battle: Battle, actor: Unit, cells: list[Position]) -> list[Unit]:
        return [unit for unit in super().targets_at_cells(battle, actor, cells)
                if unit.player_id != actor.player_id]

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def estimated_hit(self, battle: Battle, actor: Unit, target: Unit, area_cell_hits: int) -> float:
        return target.current_hp / 2

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and "white_miracle" in ctx.tags:
            ctx.raw_damage = max(0.0, ctx.target.current_hp / 2)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        for target in self.settlement_targets(battle, actor, payload, cells):
            hit = battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=0, is_skill=True,
                action_name=self.name, ignore_shield=True,
                area_cell_hits=1, tags={"skill", self.code},
            ))
            if hit.actual_damage > 0 and actor.alive and not actor.has_status(ATTACK_LOCK_STATUS):
                actor.base_stats.attack += 1
                battle.log_public_event(f"{actor.name} 的白色奇迹命中 {target.name}，攻+1。",
                                        source=actor, target=target)


class WhiteHornDirectionSkill(WhiteHornAreaSkill):
    ai_complete_direction_payloads = True

    def directions(self, battle: Battle, actor: Unit) -> list[tuple[int, int]]:
        return [direction for direction in ORTHOGONAL_DIRECTIONS
                if self.pattern_for_direction(battle, actor, direction)]

    def pattern_for_direction(self, battle: Battle, actor: Unit,
                              direction: tuple[int, int]) -> list[Position]:
        raise NotImplementedError

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, f"declared_{self.code}_cells")
        return declared or self.pattern_for_direction(battle, actor, _direction(payload))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload is not None and "direction" in payload:
            try:
                if not self.chosen_cells(battle, actor, payload):
                    return False, "该方向没有有效格。"
            except (ActionError, TypeError, ValueError):
                return False, "请选择合法正交方向。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        directions = self.directions(battle, actor)
        all_cells = {cell for direction in directions
                     for cell in self.pattern_for_direction(battle, actor, direction)}
        return {"cells": [], "target_unit_ids": [],
                "secondary_cells": positions_to_dict(sorted(all_cells, key=lambda c: (c.y, c.x))),
                "requires_target": True,
                "selection": {"mode": "direction_only",
                              "directions": [{"dx": dx, "dy": dy, "label": f"{dx:+d},{dy:+d}"}
                                             for dx, dy in directions],
                              "prompt": f"选择{self.name}的方向。"}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "direction": {"dx": dx, "dy": dy}} for dx, dy in self.directions(battle, actor)]


class FatalHornDrillSkill(WhiteHornDirectionSkill):
    def __init__(self) -> None:
        super().__init__("fatal_horn_drill", "必杀角钻",
                         "本人轮一次；沿身体外选定方向直线3格以当前攻造成破魔伤害；使用后攻-3，最低1。",
                         max_uses_per_turn=1)

    def pattern_for_direction(self, battle: Battle, actor: Unit,
                              direction: tuple[int, int]) -> list[Position]:
        return _front_cells(battle, actor, direction, depth=3, width=2)

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = super().ai_payload_value(battle, actor, payload)
        if value > 0 and not actor.has_status(ATTACK_LOCK_STATUS):
            value -= max(0.0, min(3.0, actor.base_stats.attack - 1.0)) * 55.0
        return value

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        for target in self.settlement_targets(battle, actor, payload, cells):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
                action_name=self.name, ignore_shield=True,
                area_cell_hits=battle.unit_hit_count_for_cells(target, cells), tags={"skill", self.code},
            ))
        if not actor.has_status(ATTACK_LOCK_STATUS):
            actor.base_stats.attack = max(1.0, actor.base_stats.attack - 3.0)
            battle.log_public_event(f"{actor.name} 使用必杀角钻后，攻降至 {actor.stat('attack'):g}。", source=actor)


class WhiteHornGaleSkill(WhiteHornDirectionSkill):
    def pattern_for_direction(self, battle: Battle, actor: Unit,
                              direction: tuple[int, int]) -> list[Position]:
        return sorted(set(_surrounding_cells(battle, actor)) |
                      set(_front_cells(battle, actor, direction, depth=4, width=4)),
                      key=lambda c: (c.y, c.x))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        for target in self.settlement_targets(battle, actor, payload, cells):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=self.power(actor), is_skill=True,
                action_name=self.name, area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))


class SilverGaleSkill(WhiteHornGaleSkill):
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("silver_gale", "银色狂风",
                         "大招：本场一次；对身体周围及身前4×4按固定威力4造成伤害。",
                         max_uses_per_battle=1)

    def power(self, actor: Unit) -> float:
        return 4.0


class WhiteHornAttackLockStatus(StatusEffect):
    negative_effect = False

    def __init__(self, attack: float) -> None:
        super().__init__(ATTACK_LOCK_STATUS, f"本场攻击固定为 {attack:g}。")
        self.attack = attack

    def finalize_stat(self, stat_name: str, value: float) -> float:
        return self.attack if stat_name == "attack" else value


class BlackGaleSkill(WhiteHornGaleSkill):
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("black_gale", "黑色狂风",
                         "大招：本场一次；对身体周围及身前4×4按当前攻伤害，结算后本场攻击固定为当时数值。",
                         max_uses_per_battle=1)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        super().execute(battle, actor, payload)
        if actor.alive and not actor.has_status(ATTACK_LOCK_STATUS):
            attack = actor.stat("attack")
            actor.add_status(WhiteHornAttackLockStatus(attack), source=actor)
            battle.log_public_event(f"{actor.name} 的攻击在本场固定为 {attack:g}。", source=actor)


class WhiteHornGuardStatus(StatusEffect):
    def __init__(self, applied_turn: int) -> None:
        super().__init__("白角龙战意守护", "每次真伤后守+1，到本体下个本人回合结束。")
        self.applied_turn = applied_turn

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name == "defense" else value

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.owner is not None and battle.turn_number > self.applied_turn:
            self.owner.remove_status(self, battle)


class WhiteHornSustainTrait(Trait):
    def __init__(self) -> None:
        super().__init__("白角龙战意", "每次实际造成生命伤害后，自身血+1/4、守+1到下个本人回合结束。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if owner is None or ctx.source is not owner or ctx.actual_damage <= 0 or not owner.alive:
            return
        battle.heal(HealContext(source=owner, target=owner, amount=0.25,
                                action_name="白角龙战意回血"))
        owner.add_status(WhiteHornGuardStatus(battle.turn_number), source=owner)
        battle.log_public_event(f"{owner.name} 造成伤害，血+1/4且守+1至下个本人回合结束。", source=owner)
