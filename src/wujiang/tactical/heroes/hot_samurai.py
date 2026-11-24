"""R234 Hot Samurai: a returning blade, end-turn heat, and skill pursuit."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Trait, Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.area_helpers import area_patterns_preview, combined_remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.declared_area import DeclaredAreaSkillMixin


class UniqueBladeSkill(DeclaredAreaSkillMixin, Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("unique_blade", "奇绝刃", "本场一次；在当前范内选可旋转2×4区域，以当前攻造成技能伤；热浪触发时重置。",
                         max_uses_per_battle=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return combined_remote_rectangle_patterns(battle, actor, [(2, 4), (4, 2)])

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)

    def directly_damages_on_use(self) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked: list[tuple[float, dict[str, Any]]] = []
        for cells in self.patterns(battle, actor):
            payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                       "cells": positions_to_dict(cells)}
            score = self.ai_payload_value(battle, actor, payload)
            if score > 0:
                ranked.append((score, payload))
        ranked.sort(key=lambda entry: entry[0], reverse=True)
        return [payload for _, payload in ranked[:24]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_empty_payload_filter_reason(self, context: Any, patterns: list) -> str | None:
        """Explain an intentionally empty candidate set to the audit."""
        offered = self.patterns(context.battle, context.actor)
        if not offered:
            return "no_legal_blade_area"
        for cells in offered:
            payload = {"type": "skill", "unit_id": context.actor.unit_id,
                       "skill_code": self.code, "cells": positions_to_dict(cells)}
            if self.ai_payload_value(context.battle, context.actor, payload) > 0:
                return None
        return "all_legal_blade_areas_nonpositive"

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return any(target.player_id != actor.player_id and not target.magic_immunity and
                   (target.total_shields() > 0 or battle.damage_rule.calculate_damage(
                       actor.stat("attack"), target.stat("defense")) > 0)
                   for target in self.get_target_units_for_payload(battle, actor, payload))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        score = -20.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            if target.total_shields() > 0:
                impact = 20.0
            else:
                power = actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
                impact = min(target.current_hp, battle.damage_rule.calculate_damage(
                    power, target.stat("defense"))) * (125.0 if not target.is_summon else 65.0)
            score += impact if target.player_id != actor.player_id else -1.5 * impact
        return score

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        power = float(payload.get("declared_source_attack", actor.stat("attack")))
        for target in list(battle.effect_units_at_cells(cells, ignore=actor)):
            if target.alive and target.position is not None:
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=power, is_skill=True,
                    action_name=self.name, area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                    tags={"skill", self.code},
                ))


def _resolve_samurai_heat(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if target is not None and target.alive and target.position is not None:
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=4, is_skill=False,
                from_field_effect=True, action_name="热辣辣武士热浪", tags={"trait", "samurai_heat"},
            ))


class SamuraiHeatTrait(Trait):
    def __init__(self) -> None:
        super().__init__("热浪与奇绝刃重置", "周围7×7内其他单位在本人轮末受到威力4特性伤，每发动一次重置奇绝刃。")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if owner is None or not owner.alive or owner.banished or owner.position is None:
            return
        targets = [unit for unit in battle.current_turn_bundle_units(include_banished=False)
                   if unit is not owner and unit.alive and unit.position is not None
                   and battle.distance_between_units(owner, unit) <= 3]
        if not targets:
            return
        blade = owner.get_skill("unique_blade")
        if blade is not None:
            blade.uses_this_battle = 0
            blade.cooldown_remaining = 0
        for target in targets:
            battle.queue_skill_effect_action(
                actor=owner, display_name="热辣辣武士热浪", effect_code="samurai_heat",
                effect_resolver=_resolve_samurai_heat,
                payload={"after_death_effect": True}, target_units=[target],
                include_cell_units=False, hostile=target.player_id != owner.player_id,
            )
            battle.log_public_event(f"{owner.name} 的热浪在 {target.name} 轮末发动，奇绝刃重置。",
                                    source=owner, target=target)


def _resolve_samurai_warp(battle: Battle, owner: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("skill_user_id") or ""))
    if target is None or not target.alive or target.position is None:
        return
    trait = next((part for part in owner.iter_components() if isinstance(part, SamuraiSkillPursuitTrait)), None)
    if trait is None:
        return
    routes = trait.landings(battle, owner, target)
    if not routes:
        return
    choice = battle.optional_position_choice(owner, list(routes),
        action_name=f"热辣辣武士追击 {target.name}：选择瞬移落格", kind="samurai_skill_warp",
        choice_context={"skill_user_id": target.unit_id})
    if choice not in routes:
        return
    try:
        battle.move_unit(owner, routes[choice], via_skill=True, forced=True,
                         allow_anywhere=True, tags={"samurai_skill_warp", f"source:{owner.unit_id}"})
    except ActionError:
        return
    battle.log_public_event(f"{owner.name} 追随 {target.name} 的主动技能瞬移到 ({routes[choice].x},{routes[choice].y})。",
                            source=owner, target=target)


class SamuraiSkillPursuitTrait(Trait):
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("热辣辣武士追技", "对方使用主动技能并结算后，可瞬移到该施术者周围合法格。")

    def landings(self, battle: Battle, owner: Unit, target: Unit) -> dict[str, Position]:
        if (owner.position is None or target.position is None or owner.cannot_move
                or owner.banished or owner.direct_effects_blocked()
                or not battle.unit_can_be_selected(target, actor=owner)[0]):
            return {}
        return {f"{cell.x},{cell.y}": cell for body in battle.unit_cells(target)
                for cell in battle.neighbors(body)
                if cell != owner.position and battle.can_place_unit(owner, cell, ignore=owner, mover=owner)}

    def on_any_skill_declared(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        owner = self.owner
        if (owner is None or not owner.alive or owner.banished or owner.position is None
                or actor.player_id == owner.player_id or skill.timing != "active"
                or not self.landings(battle, owner, actor)):
            return
        battle.queue_skill_effect_action(
            actor=owner, display_name="热辣辣武士追技", effect_code="samurai_skill_warp",
            effect_resolver=_resolve_samurai_warp,
            payload={"skill_user_id": actor.unit_id}, target_units=[owner],
            include_cell_units=False, hostile=False,
        )

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if prompt.get("kind") != "samurai_skill_warp":
            return None
        context = prompt.get("choice_context") or {}
        target = battle.units.get(str(context.get("skill_user_id") or ""))
        if target is None or target.position is None or choice not in self.landings(battle, actor, target):
            return -1000.0
        destination = self.landings(battle, actor, target)[choice]
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        if not enemies or actor.position is None:
            return -1000.0
        before = min(battle.unit_distance_to_cell(unit, actor.position) for unit in enemies)
        after = min(battle.unit_distance_to_cell(unit, destination) for unit in enemies)
        before_threat = sum(battle.unit_distance_to_cell(unit, actor.position) <= unit.targeting_range()
                            for unit in enemies)
        after_threat = sum(battle.unit_distance_to_cell(unit, destination) <= unit.targeting_range()
                           for unit in enemies)
        return 9.0 * (before - after) - 15.0 * max(0, after_threat - before_threat) - 4.0
