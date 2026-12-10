"""R216 青冰白玉龙: front control, Frost weather, and conditional damage guard."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    StatModifierStatus, match_payload_pattern,
    pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.mechanics.dragon_breath import RemoteDragonBreathSkill
from wujiang.tactical.heroes.mechanics.frost_weather import FrostWeatherEffect, ice_lineage as _ice_lineage
from wujiang.tactical.heroes.mechanics.next_five_effects import damage_followup_effect_applies
from wujiang.tactical.heroes.mechanics.next_five_geometry import ORTHOGONAL_DIRECTIONS


class FrostDragonAIPolicy(HeroAIPolicy):
    def normal_move_shortlist(self, battle: Battle, actor: Unit, cells: list[Position]):
        from wujiang.tactical.rooms.ai_move_candidates import NormalMoveShortlist, normal_move_details
        from wujiang.tactical.rooms.ai_targets import living_hostile_combatants

        if not actor.has_flying:
            return NormalMoveShortlist(tuple(cells), None, None)
        attack_values: dict[Position, float] = {}
        if actor.cannot_attack or actor.attacks_used >= actor.attack_actions_per_turn():
            return normal_move_details(battle, actor, cells, attack_values)

        attack, reach = actor.stat("attack"), actor.targeting_range()
        targets = []
        for enemy in living_hostile_combatants(battle, actor.player_id):
            if enemy.physical_immunity or enemy.total_shields() or enemy.dodge_charges:
                continue
            damage = enemy.damage_fraction_after_limits(
                battle.damage_rule.calculate_damage(attack, enemy.stat("defense")))
            if damage > 0:
                value = min(damage, enemy.current_hp) * 100 + 90 * (damage >= enemy.current_hp)
                targets.append((enemy, battle.unit_cells(enemy), value))

        origin = actor.position
        try:
            for cell in cells:
                actor.position = cell
                body = battle.unit_cells_at(actor, cell)
                for enemy, footprint, value in targets:
                    if value <= attack_values.get(cell, 0):
                        continue
                    for target_cell in footprint:
                        if not any(part.distance_to(target_cell) <= reach
                                   and battle.cells_are_straight_aligned(part, target_cell) for part in body):
                            continue
                        payload = {"target_unit_id": enemy.unit_id, **target_cell.to_dict()}
                        if battle.attack_target_allowed(actor, enemy, payload=payload)[0]:
                            attack_values[cell] = value
                            break
        finally:
            actor.position = origin
        return normal_move_details(battle, actor, cells, attack_values)


class FrostRemoteDragonLeech(RemoteDragonBreathSkill):
    """The source's 远程龙吸 is the established ranged dragon-breath family."""

    def __init__(self) -> None:
        super().__init__()
        self.name = "远程龙吸"
        self.description = "远程龙吸：费2魔，每本人轮最多2次，范内选择2×2区域，按当前攻造成技能伤。"

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return (battle.payload_positions(payload, "declared_area_cells")
                or super().get_target_cells_for_payload(battle, actor, payload))

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.get_target_cells_for_payload(battle, actor, payload), ignore=actor)


class FrostWeatherSkill(Skill):
    def __init__(self) -> None:
        super().__init__("frost_weather", "寒霜",
                         "将全场天气改为寒霜；非冰武将及其召唤链速-1，施技付费前魔费+1。",
                         target_mode="self")

    def ai_priority_score(self, context: Any) -> float:
        battle, actor = context.battle, context.actor
        if battle.has_weather("寒霜"):
            return -100.0
        score = 45.0
        for unit in battle.all_units():
            if not unit.alive or unit.banished or unit.position is None or _ice_lineage(battle, unit):
                continue
            score += 35.0 if unit.player_id != actor.player_id else -45.0
        return score

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        battle.add_field_effect(FrostWeatherEffect(), source=actor)


class FrostDragonWeatherTrait(Trait):
    def __init__(self) -> None:
        super().__init__("寒霜龙体", "寒霜中速+1，且每段将受实际伤害时有1/3概率取消该段。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        battle_ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = battle_ref() if battle_ref is not None else None
        return value + 1 if stat_name == "speed" and battle is not None and battle.has_weather("寒霜") else value

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.target is self.owner and battle.has_weather("寒霜")
                and ctx.raw_damage is not None and ctx.raw_damage > 0):
            ctx.complete_block_chance = 1 - (1 - ctx.complete_block_chance) * (2 / 3)
            ctx.complete_block_label = "青冰白玉龙寒霜免伤"


def _front_cells(battle: Battle, actor: Unit, direction: tuple[int, int],
                 *, depth: int, width: int) -> list[Position]:
    body = battle.unit_cells(actor)
    if not body:
        return []
    left, right = min(c.x for c in body), max(c.x for c in body)
    top, bottom = min(c.y for c in body), max(c.y for c in body)
    dx, dy = direction
    if dx:
        edge = right if dx > 0 else left
        near = top - (width - (bottom - top + 1)) // 2
        cells = (Position(edge + dx * step, near + side)
                 for step in range(1, depth + 1) for side in range(width))
    else:
        edge = bottom if dy > 0 else top
        near = left - (width - (right - left + 1)) // 2
        cells = (Position(near + side, edge + dy * step)
                 for step in range(1, depth + 1) for side in range(width))
    return sorted((cell for cell in cells if battle.in_bounds(cell)), key=lambda c: (c.y, c.x))


class FrostFrontSkill(Skill):
    """Player and all AI routes use the same four body-relative patterns."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        raise NotImplementedError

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
        return list(battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {f"declared_{self.code}_cells": positions_to_dict(self.chosen_cells(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, ValueError, TypeError):
            return -1000.0
        score = -8.0 - 8.0 * self.mana_cost_for_payload(battle, actor, payload)
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if (target.skill_non_damage_effects_blocked()
                    or (target.magic_immunity and target.player_id != actor.player_id)):
                continue
            impact = 12.0 if target.total_shields() and not self.ignores_shield_for_payload(
                battle, actor, payload) else self.target_value(target)
            score += impact if target.player_id != actor.player_id else -impact * 1.5
        return score

    def target_value(self, target: Unit) -> float:
        raise NotImplementedError

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets=None,
                                  shared=None, action=None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        battle.queue_skill_effect_action(
            actor=actor, display_name=self.name, effect_code=f"{self.code}_effect",
            target_units=battle.effect_units_at_cells(cells, ignore=actor),
            target_cells=cells, include_cell_units=False,
            payload={f"declared_{self.code}_cells": positions_to_dict(cells)},
            effect_resolver=self._resolve)

    def _resolve(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        raise NotImplementedError


class FrostGaleSkill(FrostFrontSkill):
    ai_nonhostile_throttle_exempt = True

    def __init__(self) -> None:
        super().__init__("frost_gale", "冰霜狂风",
                         "本人轮首次免费，此后费1.5魔；身前4×4无伤破魔命中，速守各-1三本人轮，可叠加。",
                         mana_cost=1.5, target_mode="cell")

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        self.sync_turn_scope(battle)
        return 0.0 if self.uses_this_turn == 0 else super().mana_cost_for_payload(battle, actor, payload)

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        patterns = [_front_cells(battle, actor, direction, depth=4, width=4)
                    for direction in ORTHOGONAL_DIRECTIONS]
        return [cells for cells in patterns if cells]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["free_uses_remaining"] = int(self.uses_this_turn == 0)
        return result

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> bool:
        return True

    def target_value(self, target: Unit) -> float:
        speed_loss = min(1.0, max(0.0, target.stat("speed") - target.stat_minimums["speed"]))
        defense_loss = min(1.0, max(0.0, target.stat("defense") - target.stat_minimums["defense"]))
        value = speed_loss * 24.0 + defense_loss * 48.0
        if not value and any(status.name == "冰霜狂风" and status.duration in (1, 2) for status in target.statuses):
            value = 12.0
        return value + (12.0 if target.total_shields() > 0 else 0.0)

    def _resolve(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        for unit_id in queued.target_unit_ids:
            target = battle.units.get(unit_id)
            if (target is None or not target.alive or target.banished
                    or not set(battle.unit_cells(target)).intersection(queued.target_cells)):
                continue
            target = battle.effect_recipient(target)
            if target.direct_effects_blocked():
                continue
            hostile = target.player_id != actor.player_id
            ctx = battle.validate_target(
                actor, target, action_name=self.name, is_skill=True,
                is_hostile=hostile, ignore_shield=True,
                resolve_defenses=False, tags={"skill", self.code})
            if ctx.cancelled:
                continue
            if target.total_shields() > 0:
                target.consume_one_shield()
                battle.log_public_event(f"{target.name} 的一层护盾被冰霜狂风贯穿。",
                                        source=actor, target=target)
            if hostile and target.dodge_charges > 0 and not ctx.cannot_evade:
                target.dodge_charges -= 1
                battle.log_public_event(f"{target.name} 闪避了冰霜狂风。",
                                        source=actor, target=target)
                continue
            if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=self.name):
                continue
            status = StatModifierStatus("冰霜狂风", speed_delta=-1, defense_delta=-1,
                                        duration=3, description="速、守各-1；可叠加，持续3本人轮。")
            status.is_skill_effect = True
            target.add_status(status, source=actor)
            battle.record_skill_effect(target)
            battle.log_public_event(f"{target.name} 被冰霜狂风命中，速守各-1（三轮）。",
                                    source=actor, target=target)


class IceThornSkill(FrostFrontSkill):
    def __init__(self) -> None:
        super().__init__("ice_thorn", "寒冰之刺",
                         "每3本人轮一次，从身体正面任选一条直线六格，按当前攻伤害且将命中的单位当前魔归零。",
                         cooldown_turns=3, target_mode="cell")

    def directly_damages_on_use(self) -> bool:
        return True

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        body = battle.unit_cells(actor)
        if not body:
            return []
        result: list[list[Position]] = []
        seen: set[tuple[Position, ...]] = set()
        for dx, dy in ORTHOGONAL_DIRECTIONS:
            for origin in body:
                if origin.offset(dx, dy) in body:
                    continue
                cells = [cell for step in range(1, 7)
                         if battle.in_bounds(cell := origin.offset(dx * step, dy * step))]
                key = tuple(cells)
                if cells and key not in seen:
                    result.append(cells)
                    seen.add(key)
        return result

    def target_value(self, target: Unit) -> float:
        return 16.0 + 22.0 * max(0.0, target.current_mana)

    def _resolve(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        for unit_id in queued.target_unit_ids:
            target = battle.units.get(unit_id)
            if (target is None or not target.alive or target.banished
                    or not set(battle.unit_cells(target)).intersection(queued.target_cells)):
                continue
            hit = battle.resolve_damage(DamageContext(
                source=actor, target=target, action_name=self.name, is_skill=True,
                attack_power=actor.stat("attack"),
                area_cell_hits=battle.unit_hit_count_for_cells(target, queued.target_cells),
                tags={"skill", self.code},
            ))
            target = hit.target
            if (not target.alive or target.banished or target.skill_non_damage_effects_blocked()
                    or not damage_followup_effect_applies(hit)):
                continue
            lost = target.drain_mana(target.current_mana)
            if lost:
                battle.log_public_event(f"{target.name} 被寒冰之刺命中，失去 {lost:g} 魔。",
                                        source=actor, target=target)
