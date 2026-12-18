"""R101 Hill Guardian: large-body defense, collisions, and two area ultimates."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, MoveContext, Position,
    QueuedAction, Skill, StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    DashMoveSkill, match_payload_pattern, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.area_helpers import (
    area_patterns_preview, combined_remote_rectangle_patterns, resolve_area_damage,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect
from wujiang.tactical.heroes.temple_archangel import LargeHardenSkill


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class HillLeapPiercing(StatusEffect):
    def __init__(self) -> None:
        super().__init__("巨型飞跃半破魔", "本本人轮结束前此单位造成的所有伤害半破魔。",
                         duration=1, tick_scope="owner_turn_end")

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.actor is self.owner and ctx.damage_target:
            ctx.half_ignore_shield = True

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner:
            ctx.half_ignore_shield = True


class HillGiantLeapSkill(DashMoveSkill):
    ai_enemy_impact_requirement = False
    ai_pure_movement = True

    def __init__(self) -> None:
        super().__init__("hill_giant_leap", "巨型飞跃",
                         "费1魔；直线飞跃5格，之后至本轮末此单位所有伤害半破魔。",
                         max_distance=5, exact_distance=5, mana_cost=1,
                         max_uses_per_turn=1, straight_only=True, ignore_units=True)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        super().execute(battle, actor, payload)
        if _present(actor):
            actor.add_status(HillLeapPiercing(), source=actor)

    def ai_move_score(self, context: Any, base_score: float,
                      destination: Position) -> float:
        actor = context.actor
        route = context.battle.find_path(actor, destination, max_distance=5,
                                         exact_distance=5, straight_only=True,
                                         ignore_units=True)
        return base_score + _crossing_ai_value(context.battle, actor, route) + 8.0


class HillGrowthTrait(Trait):
    def __init__(self) -> None:
        super().__init__("山岗蓄力", "本人轮不普攻则攻+1到6；普攻时恢复原攻。")
        self.bonus = 0
        self.attacked_this_turn = False

    def modify_stat(self, stat_name: str, value: float) -> float:
        return min(6.0, value + self.bonus) if stat_name == "attack" else value

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.attacked_this_turn = False

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        if action_type == "attack":
            self.attacked_this_turn = True
            self.bonus = 0

    def on_owner_turn_end(self, battle: Battle) -> None:
        if not self.attacked_this_turn and self.owner is not None and self.owner.alive:
            self.bonus = min(3, self.bonus + 1)


class HillDamageCellsTrait(Trait):
    def __init__(self) -> None:
        super().__init__("山岗厚重", "区域伤害对本体最多计算两个命中格。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner:
            ctx.area_cell_hits = min(2, ctx.area_cell_hits)


class HillLifestealTrait(Trait):
    def __init__(self) -> None:
        super().__init__("山岗吸血", "普攻造成生命伤害后回复1/4血。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is not None and owner.alive and ctx.source is owner and not ctx.is_skill
                and "attack" in ctx.tags and ctx.actual_damage > 0):
            battle.heal(HealContext(source=owner, target=owner, amount=0.25,
                                    action_name="山岗普攻吸血", effect_source=self))


class HillUltimateResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("山岗战果", "真正破坏敌方武将后重置已使用的大招。")

    def on_confirmed_damage_destruction(self, battle: Battle, ctx: DamageContext) -> None:
        owner, target = self.owner, ctx.target
        if (owner is None or ctx.source is not owner or target.player_id == owner.player_id
                or target.is_summon or target.is_clone):
            return
        for skill in owner.skills:
            if skill.is_ultimate:
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0


def _collision_damage(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    for target_id in queued.target_unit_ids:
        target = battle.units.get(target_id)
        if not _present(actor) or not _present(target) or target is actor:
            continue
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("defense"),
            is_skill=True, action_name="山岗穿人", tags={"skill", "hill_crossing"},
        ))


def _crossing_ai_value(battle: Battle, actor: Unit,
                       route: list[Position]) -> float:
    seen: set[str] = set()
    value = 0.0
    for target, _ in battle.path_crossing_events(actor, route):
        if target is actor or target.unit_id in seen:
            continue
        seen.add(target.unit_id)
        if target.player_id != actor.player_id and target.is_stealthed():
            continue
        shielded = target.total_shields() > 0
        if target.magic_immunity or (shielded and not actor.has_status("巨型飞跃半破魔")):
            continue
        power = actor.stat("defense") - int(shielded)
        damage = battle.damage_rule.calculate_damage(power, target.stat("defense"))
        amount = min(target.current_hp, target.damage_fraction_after_limits(damage))
        value += amount * (95.0 if target.player_id != actor.player_id else -115.0)
    return value


class HillCrossingTrait(Trait):
    grants_pass_through = True

    def __init__(self) -> None:
        super().__init__("山岗穿人", "可穿人；每次真实穿过各单位时给予当时守数值的伤害。")

    def bind(self, owner: Unit) -> HillCrossingTrait:
        super().bind(owner)
        owner.ignore_units_while_moving = True
        return self

    def ai_normal_move_candidate_score(self, battle: Battle, destination: Position,
                                       profile: Any, score: float, shared: Any) -> float:
        owner = self.owner
        if owner is None:
            return score
        route = battle.find_path(owner, destination,
                                 max_distance=owner.remaining_normal_move_distance(battle),
                                 use_movement_cost=True)
        return score + _crossing_ai_value(battle, owner, route)

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if owner is None or ctx.unit is not owner or len(ctx.path) < 2:
            return
        seen: set[str] = set()
        for target, cell in battle.path_crossing_events(owner, ctx.path):
            if target is owner or target.unit_id in seen:
                continue
            seen.add(target.unit_id)
            battle.queue_skill_effect_action(
                actor=owner, display_name="山岗穿人", effect_code="hill_crossing",
                effect_resolver=_collision_damage, target_units=[target],
                payload={"attack_power": owner.stat("defense"),
                         "half_ignore_shield": owner.has_status("巨型飞跃半破魔")},
                target_cells=[cell], include_cell_units=False,
                hostile=target.player_id != owner.player_id,
            )


def _front_wind_patterns(battle: Battle, actor: Unit) -> list[list[Position]]:
    occupied = battle.unit_cells(actor)
    if not occupied:
        return []
    xs, ys = [cell.x for cell in occupied], [cell.y for cell in occupied]
    cx, cy = (min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2
    patterns: list[list[Position]] = []
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        edge_x = max(xs) if dx > 0 else min(xs) if dx < 0 else cx
        edge_y = max(ys) if dy > 0 else min(ys) if dy < 0 else cy
        lateral = (-dy, dx)
        cells = [Position(edge_x + dx * forward + lateral[0] * side,
                          edge_y + dy * forward + lateral[1] * side)
                 for forward in range(1, 10) for side in range(-4, 5)]
        patterns.append([cell for cell in cells if battle.in_bounds(cell)])
    return patterns


class HillAreaSkill(Skill):
    ai_payload_value_owned = True
    requires_direct_unit_target_line = False
    is_ultimate = True

    def __init__(self, code: str, name: str, description: str) -> None:
        super().__init__(code, name, description, max_uses_per_battle=1,
                         target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        raise NotImplementedError

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        frozen = battle.payload_positions(payload, "hill_declared_cells")
        return frozen or match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "当前没有合法区域。"
        if payload and payload.get("cells"):
            try:
                self.selected_cells(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return list(battle.effect_units_at_cells(self.selected_cells(battle, actor, payload)))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"hill_declared_cells": positions_to_dict(
            match_payload_pattern(payload, self.patterns(battle, actor)))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = sorted(((self.score_cells(battle, actor, cells), cells)
                         for cells in self.patterns(battle, actor)),
                        key=lambda entry: entry[0], reverse=True)
        shortlist = [(score, cells) for score, cells in ranked[:12] if score > 0]
        if not shortlist and ranked:
            # Keep one legal fallback visible to the shared candidate gate.
            # Its negative score still prevents spending an ultimate for no gain.
            shortlist = ranked[:1]
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)}
                for _, cells in shortlist]

    def score_cells(self, battle: Battle, actor: Unit,
                    cells: list[Position]) -> float:
        raise NotImplementedError

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        return self.score_cells(battle, actor, self.selected_cells(battle, actor, payload))

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class HillRockfallSkill(HillAreaSkill):
    def __init__(self) -> None:
        super().__init__("hill_rockfall", "岩崩",
                         "大招：本场一次；范内选择横或竖3×4区域，按当前攻造成伤害。")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return combined_remote_rectangle_patterns(battle, actor, [(3, 4), (4, 3)])

    def score_cells(self, battle: Battle, actor: Unit,
                    cells: list[Position]) -> float:
        value = 0.0
        for target in battle.effect_units_at_cells(cells):
            damage = battle.damage_rule.calculate_damage(
                actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1),
                target.stat("defense"))
            if target.total_shields() > 0 or target.magic_immunity:
                damage = 0.0
            value += (100 if target.player_id != actor.player_id else -115) * min(target.current_hp, damage)
        return value - 18.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        resolve_area_damage(battle, actor, action_name=self.name,
                            cells=self.selected_cells(battle, actor, payload),
                            attack_power=actor.stat("attack"), tags={"skill", self.code})


class HillRockWindSlow(StatusEffect):
    def __init__(self) -> None:
        super().__init__("岩石风", "速降到1，持续5本人轮。",
                         duration=5, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return min(value, 1.0) if stat_name == "speed" else value


class HillRockWindSkill(HillAreaSkill):
    ai_always_hostile_effect = True

    def __init__(self) -> None:
        super().__init__("hill_rock_wind", "岩石风",
                         "大招：本场一次；身前9×9无伤破魔，命中者速降到1持续5本人轮。")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return _front_wind_patterns(battle, actor)

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def score_cells(self, battle: Battle, actor: Unit,
                    cells: list[Position]) -> float:
        value = 0.0
        for target in battle.effect_units_at_cells(cells):
            if target.magic_immunity or target.skill_non_damage_effects_blocked():
                continue
            loss = max(0.0, target.stat("speed") - 1)
            value += (24 if target.player_id != actor.player_id else -26) * loss
        return value - 22.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if not _present(target):
                continue
            if apply_piercing_status_effect(
                battle, actor, target, action_name=self.name, status=HillRockWindSlow(),
                is_skill=True, tags={"skill", self.code}, cannot_evade=False,
            ):
                battle.record_skill_effect(target)
