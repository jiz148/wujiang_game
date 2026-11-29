"""R114 source-confirmed extra move and nearby injury resource engine."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, MoveContext, Position,
    QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_signature, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon, maybe_swap_new_clones
from wujiang.tactical.heroes.mechanics.h1_line_damage import H1LineDamageSkill
from wujiang.tactical.heroes.mechanics.mana_point_cost import ManaPointCostSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


DRAGON_BODY = ((0, 0), (1, 0), (0, 1), (1, 1))


class StarMeteorSkill(H1LineDamageSkill):
    """A six-cell attack line starting at a cell selected by current range."""

    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("star_meteor", "流星",
                         "费2魔；从当前范内所选起格沿一个方向攻击直线6格。",
                         length=6, mana_cost=2)

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        patterns: list[list[Position]] = []
        seen = set()
        occupied = set(battle.unit_cells(actor))
        for x in range(battle.width):
            for y in range(battle.height):
                start = Position(x, y)
                if (start in occupied or
                        battle.unit_distance_to_cell(actor, start) > actor.targeting_range()):
                    continue
                for dx, dy in ALL_DIRECTIONS:
                    cells = [start.offset(dx * step, dy * step) for step in range(6)]
                    if not all(battle.in_bounds(cell) for cell in cells):
                        continue
                    key = pattern_signature(cells)
                    if key not in seen:
                        seen.add(key)
                        patterns.append(cells)
        return patterns

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload:
            try:
                match_payload_pattern(payload, self.patterns(battle, actor))
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择从当前范起的一条合法六格攻击线。"
        return True, ""

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        by_recipients = {}
        for cells in self.patterns(battle, actor):
            enemies = tuple(sorted(unit.unit_id for unit in battle.effect_units_at_cells(cells)
                                   if unit.player_id != actor.player_id and unit.alive
                                   and battle.unit_can_be_selected(unit, actor=actor)[0]))
            if enemies:
                by_recipients.setdefault(enemies, {"type": "skill", "unit_id": actor.unit_id,
                                                   "skill_code": self.code,
                                                   "cells": positions_to_dict(cells)})
        if not by_recipients and self.patterns(battle, actor):
            by_recipients[()] = {"type": "skill", "unit_id": actor.unit_id,
                                 "skill_code": self.code,
                                 "cells": positions_to_dict(self.patterns(battle, actor)[0])}
        return sorted(by_recipients.values(),
                      key=lambda payload: self.ai_payload_value(battle, actor, payload),
                      reverse=True)[:18]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = 0.0
        for unit in battle.effect_units_at_cells(cells):
            if unit.player_id != actor.player_id and not battle.unit_can_be_selected(unit, actor=actor)[0]:
                continue
            if unit.magic_immunity:
                continue
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), unit.stat("defense"))
            impact = (min(damage, unit.current_hp) * 100.0 if unit.total_shields() == 0
                      else 18.0)
            value += impact if unit.player_id != actor.player_id else -impact * 1.3
        return value - 16.0 if value > 0 else -1000.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


def dragon_crossing_encounters(battle: Battle, actor: Unit,
                               path: list[Position]) -> list[tuple[Unit, list[Position]]]:
    """Count one continuous body overlap, then count a later re-entry anew."""
    encounters: list[tuple[Unit, list[Position]]] = []
    previous: set[str] = set()
    for anchor in path[1:-1]:
        crossed_cells = battle.unit_cells_at(actor, anchor)
        crossing = {unit.unit_id: unit for unit in battle.effect_units_at_cells(crossed_cells)
                    if unit is not actor and unit.alive and not unit.banished}
        for target_id, target in crossing.items():
            if target_id not in previous:
                touched = [cell for cell in crossed_cells if cell in battle.unit_cells(target)]
                if touched:
                    encounters.append((target, touched))
        previous = set(crossing)
    return encounters


def _still_in_crossed_cells(battle: Battle, target: Unit,
                            queued: QueuedAction) -> Position | None:
    if not target.alive or target.banished or target.position is None:
        return None
    return next((cell for cell in queued.target_cells if cell in battle.unit_cells(target)), None)


def _resolve_dragon_cross_damage(battle: Battle, source: Unit,
                                 queued: QueuedAction) -> None:
    for target_id in queued.target_unit_ids:
        target = battle.units.get(target_id)
        if target is None:
            continue
        cell = _still_in_crossed_cells(battle, target, queued)
        if cell is None:
            continue
        battle.resolve_damage(DamageContext(
            source=source, target=target, target_cell=cell, attack_power=4,
            is_skill=True, action_name="宇宙飞龙经过伤害",
            tags={"skill", "star_dragon_cross"},
        ))


class StarDragonActiveSeal(StatusEffect):
    def __init__(self) -> None:
        super().__init__("宇宙飞龙封技", "下个本人进攻回合不能使用主动技能。")
        self.active = False

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.active = True

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.active and self.owner is not None:
            self.owner.remove_status(self, battle)

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if self.active and actor is self.owner and skill.timing == "active":
            return True, "宇宙飞龙封技：本回合不能使用主动技能。"
        return False, ""


def _resolve_dragon_cross_seal(battle: Battle, source: Unit,
                               queued: QueuedAction) -> None:
    for target_id in queued.target_unit_ids:
        target = battle.units.get(target_id)
        if (target is None or target.player_id == source.player_id
                or _still_in_crossed_cells(battle, target, queued) is None):
            continue
        if apply_piercing_status_effect(
            battle, source, target, action_name="宇宙飞龙经过封技",
            status=StarDragonActiveSeal(), is_skill=True,
            tags={"skill", "star_dragon_cross_seal"},
            ignore_targeting_restrictions=True, cannot_evade=False,
        ):
            battle.record_skill_effect(target)
            battle.log_public_event(f"{target.name} 下个本人回合不能使用主动技能。",
                                    source=source, target=target)


class StarStepStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("星辰步", "本人的这个进攻回合可普通移动两次。")

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        return max(value, 2)

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.remove_status(self, battle)


class StarStepSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("star_step", "星辰步", "每3本人轮一次；本轮可普通移动两次。",
                         cooldown_turns=3, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.has_status("星辰步"):
            return False, "本回合已获得第二次普通移动。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: AISkillScoreContext) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.has_status("星辰步") or actor.cannot_move or actor.cannot_normal_move:
            return -1000.0
        if not any(unit.alive and not unit.banished for unit in battle.enemy_units(actor.player_id)):
            return -1000.0
        landings = battle.reachable_positions(
            actor, max_distance=actor.normal_move_distance(), use_movement_cost=True)
        if not any(all(component.normal_move_destination_allowed(battle, actor, cell)
                       for component in actor.iter_components()) for cell in landings):
            return -1000.0
        return 24.0 if actor.normal_move_actions_used else 13.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(StarStepStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 使用星辰步，本轮普通移动次数为2。", source=actor)


class StarInjuryField(BattleFieldEffect):
    """Observe every real damage event rather than only hits on the owner."""

    def __init__(self, source_id: str) -> None:
        super().__init__("星辰感应", "本体周围7×7内任意单位实际受伤时本人魔力点+1。")
        self.source_unit_id = source_id

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = battle.units.get(self.source_unit_id)
        target = ctx.target
        if (owner is None or not owner.alive or owner.banished or owner.position is None
                or owner.innate_traits_suppressed()
                or ctx.actual_damage <= 0 or target.position is None):
            return
        nearby = any(abs(own_cell.x - hit_cell.x) <= 3
                     and abs(own_cell.y - hit_cell.y) <= 3
                     for own_cell in battle.unit_cells(owner)
                     for hit_cell in battle.unit_cells(target))
        if nearby:
            gained = owner.gain_mana_points(1)
            if gained:
                battle.log_public_event(f"{owner.name} 感应周围受伤，魔力点+{gained:g}。",
                                        source=owner, target=target)

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        if destroyed_unit.unit_id == self.source_unit_id:
            battle.remove_field_effect(self)


class StarInjuryTrait(Trait):
    def __init__(self) -> None:
        super().__init__("星辰感应", "周围7×7内任何单位（包括本人）实际受伤时，魔力点+1。")
        self.field: StarInjuryField | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is not None and self.field is None:
            self.field = StarInjuryField(self.owner.unit_id)
            battle.add_field_effect(self.field, source=self.owner)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.field is not None and self.field in battle.field_effects:
            battle.remove_field_effect(self.field)
        self.field = None


class StarDragonCloneLifecycle(BattleFieldEffect):
    """Keep clone expiry tied to its creator even if the dragon form is dispelled."""

    def __init__(self, source_id: str) -> None:
        super().__init__("星辰分身轮次", "敌方英雄回合结束时分身清零，幻影巨龙存续时暂停。")
        self.source_unit_id = source_id

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = battle.units.get(self.source_unit_id)
        if (owner is None or not owner.alive or ended_player_id == owner.player_id
                or owner.has_status("幻影巨龙。星辰")):
            return
        for clone in list(battle.all_units()):
            if clone.is_clone and clone.summoner_id == owner.unit_id and clone.alive:
                clone.alive = False
                battle.remove_unit(clone)
                battle.log_public_event(f"{owner.name} 的分身在敌方回合结束后消失。",
                                        source=owner)

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        if destroyed_unit.unit_id == self.source_unit_id:
            battle.remove_field_effect(self)


class StarCosmicDragonForm(StatusEffect):
    """Permanent form, with chainable effects for each crossed unit encounter."""

    suppresses_innate_traits = True
    provides_temporary_flight = True
    FORM_STATS = {"attack": 4.0, "defense": 5.0, "speed": 8.0,
                  "attack_range": 3.0, "mana": 0.0}

    def __init__(self, previous_body: tuple[tuple[int, int], ...]) -> None:
        super().__init__("宇宙飞龙。星辰", "攻4守5速8范3魔0、占2×2、飞行；原生特性暂停。")
        self.previous_body = previous_body
        self.previous_flying = False
        self.previous_pass_through = False

    def bind(self, owner: Unit) -> "StarCosmicDragonForm":
        super().bind(owner)
        self.previous_flying = owner.has_flying
        self.previous_pass_through = owner.ignore_units_while_moving
        owner.has_flying = True
        owner.ignore_units_while_moving = True
        return self

    def modify_stat(self, stat_name: str, value: float) -> float:
        return self.FORM_STATS.get(stat_name, value)

    def finalize_stat(self, stat_name: str, value: float) -> float:
        return self.FORM_STATS.get(stat_name, value)

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if owner is None or ctx.unit is not owner or not owner.alive or len(ctx.path) < 3:
            return
        for target, touched in dragon_crossing_encounters(battle, owner, ctx.path):
            battle.queue_skill_effect_action(
                actor=owner, display_name="宇宙飞龙经过伤害",
                effect_code="star_dragon_cross_damage",
                target_units=[target], target_cells=touched, include_cell_units=False,
                hostile=target.player_id != owner.player_id,
                effect_resolver=_resolve_dragon_cross_damage,
            )
            if target.player_id != owner.player_id:
                battle.queue_skill_effect_action(
                    actor=owner, display_name="宇宙飞龙经过封技",
                    effect_code="star_dragon_cross_seal",
                    target_units=[target], target_cells=touched, include_cell_units=False,
                    hostile=True, effect_resolver=_resolve_dragon_cross_seal,
                )
        new_clones: list[StandardCloneSummon] = []
        for step in range(0, len(ctx.path) - 1, 2):
            anchor = ctx.path[step]
            clone = StandardCloneSummon(owner.player_id, owner)
            if battle.can_place_unit(clone, anchor):
                battle.summon_unit(clone, anchor, summoner=owner)
                new_clones.append(clone)
        if new_clones:
            own_clones = [unit for unit in battle.all_units()
                          if isinstance(unit, StandardCloneSummon) and unit.alive
                          and unit.summoner_id == owner.unit_id]
            exchanged = maybe_swap_new_clones(battle, owner, own_clones)
            battle.log_public_event(
                f"{owner.name} 留下{len(new_clones)}个分身"
                + ("，并与其中一只换位。" if exchanged else "。"), source=owner)

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        owner.set_footprint_offsets(self.previous_body)
        other_flight = any(status is not self and getattr(status, "provides_temporary_flight", False)
                           for status in owner.statuses)
        owner.has_flying = self.previous_flying or other_flight
        owner.ignore_units_while_moving = self.previous_pass_through or owner.has_flying
        owner.clamp_mana()


class StarCosmicDragonSkill(ManaPointCostSkill):
    """Pay five points and install the confirmed form and path effects."""

    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("star_cosmic_dragon", "宇宙飞龙。星辰",
                         "本场一次；消耗5魔力点，变为攻4守5速8范3魔0、2×2飞行；经过单位受威力4伤，敌人另受破魔封技。",
                         mana_point_cost=5, max_uses_per_battle=1, target_mode="self")

    @staticmethod
    def form_fits(battle: Battle, actor: Unit) -> bool:
        if actor.position is None or actor.has_status("宇宙飞龙。星辰"):
            return False
        previous = tuple(actor.footprint_offsets)
        try:
            actor.set_footprint_offsets(DRAGON_BODY)
            return battle.can_place_unit(actor, actor.position, ignore=actor, mover=actor)
        finally:
            actor.set_footprint_offsets(previous)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return ((True, "") if self.form_fits(battle, actor)
                else (False, "当前位置放不下宇宙飞龙的2×2身体。"))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return ([{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]
                if self.can_use(battle, actor)[0] else [])

    def ai_candidate_payloads(self, context: AISkillScoreContext) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        nearby_enemies = sum(enemy.alive and not enemy.banished and enemy.position is not None
                             and battle.distance_between_units(actor, enemy) <= 5
                             for enemy in battle.enemy_units(actor.player_id))
        return 36.0 + 16.0 * nearby_enemies - min(6.0, actor.current_mana) * 5.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not self.form_fits(battle, actor):
            battle.log_public_event(f"{actor.name} 周围没有合法的飞龙形态空间。", source=actor)
            return
        previous = tuple(actor.footprint_offsets)
        actor.set_footprint_offsets(DRAGON_BODY)
        actor.add_status(StarCosmicDragonForm(previous), source=actor)
        battle.add_field_effect(StarDragonCloneLifecycle(actor.unit_id), source=actor)
        actor.clamp_mana()
        battle.log_public_event(f"{actor.name} 化为宇宙飞龙，变成2×2飞行形态。",
                                source=actor, target=actor)


class StarPhantomDragonStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("幻影巨龙。星辰", "三轮内本人的分身不会在敌方英雄回合结束时消失。")
        self.turns_left = 3

    def on_owner_turn_end(self, battle: Battle) -> None:
        self.turns_left -= 1
        if self.turns_left <= 0 and self.owner is not None:
            self.owner.remove_status(self, battle)


class StarPhantomDragonSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("star_phantom_dragon", "幻影巨龙。星辰",
                         "本场一次；三轮内自己的分身不会在敌方英雄回合结束时清零。",
                         max_uses_per_battle=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        clones = sum(unit.is_clone and unit.alive and unit.summoner_id == actor.unit_id
                     for unit in battle.all_units())
        return 16.0 + clones * 16.0 if actor.has_status("宇宙飞龙。星辰") else -1000.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(StarPhantomDragonStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 的分身三轮内不会随敌方回合清零。", source=actor)


class StarDragonMovePolicy(HeroAIPolicy):
    """Price visible crossed units and offer explicit fly-through routes."""

    @staticmethod
    def _path_value(battle: Battle, actor: Unit, path: list[Position]) -> float:
        value = 0.0
        for target, _ in dragon_crossing_encounters(battle, actor, path):
            if target.player_id != actor.player_id and not battle.unit_can_be_selected(
                    target, actor=actor)[0]:
                continue
            if target.magic_immunity:
                continue
            damage = battle.damage_rule.calculate_damage(4, target.stat("defense"))
            shields = target.total_shields()
            hp_loss = min(target.current_hp, damage) if shields <= 0 else 0.0
            if target.player_id == actor.player_id:
                value -= hp_loss * 135.0 + min(1.0, shields) * 15.0
            else:
                active_skills = any(skill.timing == "active" for skill in target.skills)
                seal = (75.0 if active_skills and not target.direct_effects_blocked()
                        and not target.skill_non_damage_effects_blocked()
                        and not target.has_status("宇宙飞龙封技") else 0.0)
                value += hp_loss * 105.0 + min(2.0, shields) * 13.0 + seal
        return value

    @staticmethod
    def _direct_path(start: Position, destination: Position) -> list[Position]:
        path = [start]
        current = start
        while current != destination:
            dx = (destination.x > current.x) - (destination.x < current.x)
            dy = (destination.y > current.y) - (destination.y < current.y)
            current = current.offset(dx, dy)
            path.append(current)
        return path

    def _crossing_routes(self, battle: Battle, actor: Unit) -> list[tuple[dict[str, Any], list[Position]]]:
        if not actor.has_status("宇宙飞龙。星辰") or actor.position is None:
            return []
        remaining = actor.remaining_normal_move_distance(battle)
        if remaining < 2:
            return []
        visible_enemies = [unit for unit in battle.enemy_units(actor.player_id)
                           if unit.alive and not unit.banished and unit.position is not None
                           and battle.unit_can_be_selected(unit, actor=actor)[0]]
        visible_enemies.sort(key=lambda unit: battle.distance_between_units(actor, unit))
        routes: list[tuple[dict[str, Any], list[Position]]] = []
        seen: set[tuple[Position, ...]] = set()
        for target in visible_enemies:
            ingress = {cell.offset(-dx, -dy) for cell in battle.unit_cells(target)
                       for dx, dy in DRAGON_BODY}
            for through in sorted(ingress, key=lambda cell: actor.position.distance_to(cell)):
                if (not battle.in_bounds(through)
                        or actor.position.distance_to(through) >= remaining):
                    continue
                approach = self._direct_path(actor.position, through)
                for dx, dy in ALL_DIRECTIONS:
                    exit_cell = through
                    continuation: list[Position] = []
                    for _ in range(4):
                        exit_cell = exit_cell.offset(dx, dy)
                        continuation.append(exit_cell)
                        if not battle.in_bounds(exit_cell):
                            break
                        if (not set(battle.unit_cells_at(actor, exit_cell))
                                .intersection(battle.unit_cells(target))
                                and battle.can_place_unit(actor, exit_cell, ignore=actor, mover=actor)):
                            path = [*approach, *continuation]
                            key = tuple(path)
                            if key in seen or len(path) - 1 > remaining:
                                break
                            seen.add(key)
                            payload = {"type": "move", "unit_id": actor.unit_id,
                                       "x": exit_cell.x, "y": exit_cell.y,
                                       "path": positions_to_dict(path[1:])}
                            try:
                                battle.build_queued_action(payload)
                            except ActionError:
                                break
                            if self._path_value(battle, actor, path) > 0:
                                routes.append((payload, path))
                            break
        routes.sort(key=lambda item: self._path_value(battle, actor, item[1]), reverse=True)
        return routes[:16]

    def extra_normal_move_candidates(self, battle: Battle, actor: Unit,
                                     role: str, profile: Any, builder: Any) -> list[Any]:
        if actor.position is None:
            return []
        origin_score = builder.services.score_move_destination(
            battle, actor, actor.position, role, profile)
        candidates = []
        for payload, path in self._crossing_routes(battle, actor):
            destination = path[-1]
            score = (builder.services.score_move_destination(
                battle, actor, destination, role, profile) - origin_score - 1.0
                + self._path_value(battle, actor, path))
            candidates.append(builder.services.AICandidate(
                payload=payload, score=score,
                summary=f"move:star-dragon:{destination.x},{destination.y}"))
        return candidates

    def lightweight_normal_move_payload(self, battle: Battle, actor: Unit,
                                        cells: list[Position], *,
                                        retreating: bool = False) -> dict[str, Any] | None:
        if retreating:
            return None
        allowed = set(cells)
        return next((payload for payload, path in self._crossing_routes(battle, actor)
                     if path[-1] in allowed), None)

    def normal_move_candidate_score(self, battle: Battle, actor: Unit,
                                    destination: Position, profile: Any,
                                    score: float, shared: Any) -> float:
        if not actor.has_status("宇宙飞龙。星辰"):
            return score
        try:
            path = battle.find_path(actor, destination,
                                    max_distance=actor.remaining_normal_move_distance(battle),
                                    use_movement_cost=True)
        except ActionError:
            return score
        return score + self._path_value(battle, actor, path)
