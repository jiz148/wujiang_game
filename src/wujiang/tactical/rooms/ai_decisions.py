"""AI turn, reaction, and prompted-action coordination."""

from __future__ import annotations

from contextvars import copy_context
from copy import deepcopy
from dataclasses import replace
from functools import cache
from typing import TYPE_CHECKING, Any, Iterable, Optional, Protocol
from wujiang.tactical.engine.core import ActionError, Battle, BattleComponent, Position, Unit, battle_state_rollback
from wujiang.tactical.heroes.ai_policy import action_success_probability
from wujiang.tactical.prediction import direct_scoring, expected_local, record_candidates
from wujiang.tactical.rooms.ai_probe import ai_probe_rollback
from wujiang.tactical.rooms.ai_late_scoring import uesugi_damage_score, uesugi_damage_state
from wujiang.tactical.rooms.ai_targets import living_hostile_combatants

if TYPE_CHECKING:
    from wujiang.tactical.rooms.ai import AICandidate, DifficultyProfile


PositionReach = dict[str, tuple[int, tuple[Position, ...], int]]


def _weight_status_checks(unit: Unit, candidates: list[AICandidate]) -> list[AICandidate]:
    """Apply independent action checks once, after scoring the successful outcome."""
    if not candidates or not unit.statuses:
        return candidates
    chance = action_success_probability(unit)
    if chance <= 0:
        return []
    if chance == 1.0:
        return candidates
    return [replace(candidate, score=candidate.score * chance) for candidate in candidates]


def _position_reach(battle: Battle, units: Iterable[Unit], *, include_movement: bool = True) -> PositionReach:
    result = {}
    for unit in units:
        cells = tuple(battle.unit_cells(unit))
        if cells:
            reach = unit.targeting_range()
            if include_movement:
                reach += unit.normal_move_distance()
            result[unit.unit_id] = (unit.player_id, cells, reach)
    return result


def _directly_related_positions(geometry: PositionReach, affected: set[str]) -> set[str]:
    related = set(affected)
    for unit_id in affected:
        if unit_id not in geometry:
            continue
        team, cells, reach = geometry[unit_id]
        for other_id, (other_team, other_cells, other_reach) in geometry.items():
            if other_team == team or other_id in related:
                continue
            if any(left.distance_to(right) <= max(reach, other_reach) for left in cells for right in other_cells):
                related.add(other_id)
    return related


def _coarse_position_value(geometry: PositionReach, unit_id: str) -> float:
    if unit_id not in geometry:
        return 0.0
    team, cells, reach = geometry[unit_id]
    distance = min((left.distance_to(right) for other_team, other_cells, _ in geometry.values()
                    if other_team != team for left in cells for right in other_cells), default=float("inf"))
    return max(0.0, 6.0 - max(0.0, distance - reach))


def _custom_basic_attack_targets(battle: Battle, units: Iterable[Unit]) -> dict[str, set[str]]:
    result = {}
    for unit in units:
        if not unit.alive or unit.banished or unit.position is None or unit.cannot_attack:
            continue
        # Ordinary attacks already fit the footprint/range test. A component
        # can supply extra origins or an attack area extending beyond it.
        if any(type(component).basic_attack_preview is not BattleComponent.basic_attack_preview
               or type(component).basic_attack_area_cells is not BattleComponent.basic_attack_area_cells
               or type(component).basic_attack_origins is not BattleComponent.basic_attack_origins
               or type(component).allows_remote_basic_attack_target is not BattleComponent.allows_remote_basic_attack_target
               or component.ignores_direct_unit_target_line(battle, unit)
               or component.ignores_basic_attack_target_line(battle, unit)
               for component in unit.iter_components()) or any(
                   effect.ignores_direct_unit_target_line(battle, unit) for effect in battle.field_effects):
            result[unit.unit_id] = set(battle.basic_attack_target_ids_for_payload(unit, {}))
    return result


def _changed_immediate_positions(
    battle: Battle,
    before: PositionReach,
    after: PositionReach,
    before_custom: dict[str, set[str]],
    after_custom: dict[str, set[str]],
    affected: set[str],
) -> set[str]:
    def reaches(source: str, target: str, geometry: PositionReach, custom: dict[str, set[str]]) -> bool:
        if source not in geometry or target not in geometry or geometry[source][0] == geometry[target][0]:
            return False
        if source in custom:
            return target in custom[source]
        _, cells, limit = geometry[source]
        return any(left.distance_to(right) <= limit and battle.cells_are_straight_aligned(left, right)
                   for left in cells for right in geometry[target][1])

    scope = set(affected)
    for other in (before.keys() | after.keys()) - affected:
        if any(reaches(other, unit_id, before, before_custom) != reaches(other, unit_id, after, after_custom)
               or reaches(unit_id, other, before, before_custom) != reaches(unit_id, other, after, after_custom)
               for unit_id in affected):
            scope.add(other)
    return scope


class DecisionServices(Protocol):
    AICandidate: Any
    DifficultyProfile: Any
    ai_enemy_view: Any
    alexander_magic_coverage_value: Any
    available_hidden_target_skill_action: Any
    best_candidate: Any
    best_unit_candidate: Any
    build_attack_candidates: Any
    build_move_candidates: Any
    build_reaction_candidates: Any
    build_skill_candidates: Any
    clear_follow_anchor_cache: Any
    difficulty_profile: Any
    hero_style: Any
    r23_action_delta: Any
    r23_action_state: Any
    reviewed_r17_enemy_position_value_for_targets: Any
    reviewed_r17_position_value: Any
    score_respawn_destination: Any
    scored_death_probability: Any
    with_enemy_view: Any

class AIDecisionCoordinator:
    """Choose from candidate builders and handle constrained action windows."""

    def __init__(self, services: DecisionServices) -> None:
        self.services = services

    def choose_turn_action(self, battle: Battle, actor: Unit, difficulty: str) -> dict[str, Any]:
        self.services.clear_follow_anchor_cache(battle)
        profile = self.services.difficulty_profile(difficulty)
        candidates, move_candidates = self.turn_action_candidates(battle, actor, profile)
        best_non_move = self.services.best_candidate(candidates)
        best_move = self.services.best_candidate(move_candidates)
        if best_non_move is not None and best_non_move.score >= profile.action_threshold:
            return best_non_move.payload
        if best_move is not None and best_move.score >= 0:
            return best_move.payload
        if best_non_move is not None and best_non_move.score > 0:
            return best_non_move.payload
        required, _ = battle.required_turn_attack((actor,))
        return required or {"type": "end_turn"}


    def choose_turn_bundle_action(self, battle: Battle, units: Iterable[Unit], difficulty: str) -> tuple[dict[str, Any], Optional[Unit]]:
        self.services.clear_follow_anchor_cache(battle)
        profile = self.services.difficulty_profile(difficulty)
        units = tuple(units)
        non_move_candidates: list[tuple[Unit, self.services.AICandidate]] = []
        move_candidates: list[tuple[Unit, self.services.AICandidate]] = []
        fallback_candidates: list[tuple[Unit, self.services.AICandidate]] = []
        for unit in units:
            if not unit.can_take_turn_actions(battle):
                continue
            actor_candidates, actor_moves = self.turn_action_candidates(battle, unit, profile)
            for candidate in actor_candidates:
                if candidate.score >= profile.action_threshold:
                    non_move_candidates.append((unit, candidate))
                elif candidate.score > 0:
                    fallback_candidates.append((unit, candidate))
            for candidate in actor_moves:
                if candidate.score >= 0:
                    move_candidates.append((unit, candidate))

        chosen = self.services.best_unit_candidate(non_move_candidates)
        if chosen is not None:
            return chosen[1].payload, chosen[0]
        chosen = self.services.best_unit_candidate(move_candidates)
        if chosen is not None:
            return chosen[1].payload, chosen[0]
        chosen = self.services.best_unit_candidate(fallback_candidates)
        if chosen is not None:
            return chosen[1].payload, chosen[0]
        required, actor = battle.required_turn_attack(units)
        return (required or {"type": "end_turn"}), actor


    def turn_action_candidates(self,
        battle: Battle,
        actor: Unit,
        profile: DifficultyProfile,
    ) -> tuple[list[AICandidate], list[AICandidate]]:
        action_snapshot = battle.action_snapshot_for(actor)
        candidates: list[self.services.AICandidate] = []
        move_candidates: list[self.services.AICandidate] = []
        preserve_new_stealth = actor.is_stealthed() and any(
            action in {"skill:stealth", "skill:extra_stealth"}
            for action in actor.actions_taken_this_turn
        )
        for action in action_snapshot.get("actions", []):
            kind = str(action.get("kind") or "")
            if not action.get("available"):
                if kind != "skill" or preserve_new_stealth:
                    continue
                action = self.services.available_hidden_target_skill_action(battle, actor, str(action["code"]))
                if action is None:
                    continue
            if kind == "move":
                move_candidates.extend(self.services.build_move_candidates(battle, actor, action, profile))
            elif preserve_new_stealth:
                continue
            elif kind == "attack":
                candidates.extend(self.services.build_attack_candidates(battle, actor, action, profile))
            elif kind == "skill":
                candidates.extend(self.services.build_skill_candidates(battle, actor, action, profile, instant_only=False))
        if any(candidate.summary in {"skill:stealth", "skill:extra_stealth"} for candidate in candidates):
            can_reposition = any(candidate.score >= 0 for candidate in move_candidates)
            has_followup_action = any(
                candidate.score > 0 and candidate.summary not in {"skill:stealth", "skill:extra_stealth"}
                for candidate in candidates
            )
            if not can_reposition or has_followup_action:
                useful_candidates = []
                for candidate in candidates:
                    if candidate.summary not in {"skill:stealth", "skill:extra_stealth"}:
                        useful_candidates.append(candidate)
                        continue
                    if has_followup_action:
                        continue
                    skill = actor.get_skill(candidate.payload["skill_code"])
                    hide_before_passing = getattr(skill, "ai_can_hide_before_passing", None)
                    if hide_before_passing is not None and hide_before_passing(battle, actor):
                        useful_candidates.append(candidate)
                candidates = useful_candidates
        policy = getattr(actor, "ai_policy", None)
        if policy is not None and move_candidates:
            preparation = policy.preparatory_move(battle, actor, candidates, move_candidates, profile)
            if preparation is not None:
                move, score = preparation
                candidates.append(self.services.AICandidate(move.payload, score, move.summary))
                move_candidates = [candidate for candidate in move_candidates if candidate is not move]
        candidates = _weight_status_checks(actor, candidates)
        move_candidates = _weight_status_checks(actor, move_candidates)
        record_candidates(actor, candidates, move_candidates)
        return candidates, move_candidates


    def choose_instant_action(self, battle: Battle, units: Iterable[Unit], difficulty: str) -> Optional[dict[str, Any]]:
        self.services.clear_follow_anchor_cache(battle)
        profile = self.services.difficulty_profile(difficulty)
        candidates: list[self.services.AICandidate] = []
        for unit in units:
            snapshot = battle.action_snapshot_for(unit)
            for action in snapshot.get("actions", []):
                if action.get("kind") != "skill" or not action.get("available"):
                    continue
                if str(action.get("timing") or "") != "instant":
                    continue
                options = self.services.build_skill_candidates(battle, unit, action, profile, instant_only=True)
                candidates.extend(_weight_status_checks(unit, options))
        chosen = self.services.best_candidate(candidates)
        if chosen is None or chosen.score < profile.instant_threshold:
            return None
        return chosen.payload


    def choose_chain_reaction(self,
        battle: Battle,
        reactor: Unit,
        options: list[dict[str, Any]],
        difficulty: str,
    ) -> Optional[dict[str, Any]]:
        queued_action = battle.pending_chain.queued_action if battle.pending_chain is not None else None
        if queued_action is None:
            return None
        profile = self.services.difficulty_profile(difficulty)
        candidates: list[self.services.AICandidate] = []
        for option in options:
            candidates.extend(self.services.build_reaction_candidates(battle, reactor, queued_action, option, profile))
        chosen = self.services.best_candidate(_weight_status_checks(reactor, candidates))
        if chosen is None or chosen.score < profile.reaction_threshold:
            return None
        return chosen.payload


    def choose_respawn_action(self, battle: Battle, unit: Unit, options: list[Position], difficulty: str) -> Optional[dict[str, Any]]:
        if not options:
            return None
        profile = self.services.difficulty_profile(difficulty)
        role = self.services.hero_style(unit)
        best: tuple[float, Position] | None = None
        for destination in options:
            score = self.services.score_respawn_destination(battle, unit, destination, role, profile)
            if best is None or score > best[0]:
                best = (score, destination)
        if best is None:
            return None
        destination = best[1]
        return {"type": "respawn_select", "unit_id": unit.unit_id, "x": destination.x, "y": destination.y}


    def choose_damage_choice_action(self, battle: Battle) -> dict[str, Any]:
        prompt = battle.pending_damage_choice
        if prompt is None:
            raise ActionError("当前没有待选择的伤害。")
        unit = battle.choice_prompt_unit(prompt["unit_id"])
        if unit is None:
            mandatory = prompt.get("kind") in {"attack_swap", "formation", "required_unit_selection", "required_placement", "required_direction", "required_option_selection"}
            return {"type": "damage_choice", "unit_id": prompt["unit_id"],
                    "target_unit_id": prompt["options"][0] if mandatory and prompt.get("options") else "decline",
                    "stat_name": "decline"}
        if prompt.get("kind") == "probability_reroll":
            context = prompt.get("choice_context") or {}
            improvement = float(context.get("expected_score") or 0) - float(context.get("current_score") or 0)
            skill = unit.get_skill(str(context.get("skill_code") or ""))
            remaining = skill.remaining_probability_rerolls(battle) if skill is not None else 0
            choice = "reroll" if remaining > 0 and improvement > (8.0 if remaining >= 2 else 18.0) else "decline"
            return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": choice}
        if prompt.get("kind") == "gentleman_guard":
            with self.services.ai_enemy_view(battle, unit.player_id):
                protected = battle.units.get(str(prompt.get("protected_unit_id") or ""))
                damage = float(prompt.get("damage") or 0)
                guard = next((trait for trait in unit.traits if trait.name == "绅士防身"), None)
                remaining = guard.remaining(battle) if guard is not None else 0
                attacker = battle.current_turn_unit()
                followup_attacks = max(0, attacker.attack_actions_per_turn() - attacker.attacks_used) if attacker is not None else 0
                if protected is unit:
                    protect = (damage >= unit.current_hp or damage >= max(0.25, unit.current_hp * 0.4)
                               or remaining >= 2 and followup_attacks <= 0)
                elif protected is not None and protected.is_clone:
                    root_exposed = attacker is not None and attacker.position is not None and unit.position is not None and (
                        battle.distance_between_units(attacker, unit) <= attacker.targeting_range())
                    clone_useful = protected.position is not None and any(
                        enemy.position is not None and battle.distance_between_units(protected, enemy) <= 2
                        for enemy in living_hostile_combatants(battle, unit.player_id))
                    protect = remaining >= 2 and clone_useful and not root_exposed and followup_attacks <= 1
                else:
                    protect = False
                return {"type": "damage_choice", "unit_id": unit.unit_id,
                        "target_unit_id": "protect" if protect else "decline"}
        if prompt.get("kind") == "end_dash":
            with self.services.ai_enemy_view(battle, unit.player_id):
                return self.choose_uesugi_end_dash_action(battle, prompt, unit)
        if prompt.get("kind") == "electronic_teleport":
            with self.services.ai_enemy_view(battle, unit.player_id):
                return self.choose_electronic_teleport_action(battle, prompt, unit)
        if prompt.get("kind") == "hell_sacrifice":
            with self.services.ai_enemy_view(battle, unit.player_id):
                return self.choose_hell_sacrifice_action(battle, prompt, unit)
        if prompt.get("kind") == "hell_death_strike":
            with self.services.ai_enemy_view(battle, unit.player_id):
                return self.choose_hell_death_strike_action(battle, prompt, unit)
        if prompt.get("kind") == "hell_rescue":
            with self.services.ai_enemy_view(battle, unit.player_id):
                return self.choose_hell_rescue_action(battle, prompt, unit)
        if prompt.get("kind") in {"hell_dragon_first", "hell_dragon_second", "hell_dragon_effect"}:
            with self.services.ai_enemy_view(battle, unit.player_id):
                return self.choose_hell_dragon_sacrifice_action(battle, prompt, unit)
        if prompt.get("kind") in {"optional_placement", "required_placement", "required_direction", "required_option_selection", "optional_heal_target", "optional_unit_selection", "required_unit_selection", "optional_skill_use", "guardian_legacy"}:
            from wujiang.tactical.heroes.ai_policy import object_owned_optional_choice
            with self.services.ai_enemy_view(battle, unit.player_id):
                choice = object_owned_optional_choice(battle, unit, prompt)
            if choice is not None:
                return {"type": "damage_choice", "unit_id": unit.unit_id,
                        "target_unit_id": choice}
        if prompt.get("kind") in {"rotation", "attack_swap", "formation", "optional_swap", "optional_placement"}:
            with self.services.ai_enemy_view(battle, unit.player_id):
                return self.choose_rotation_damage_choice_action(battle, prompt, unit)
        damage = float(prompt["damage"])
        stats = list(prompt["stats"])
        choice = "decline"
        if stats and (damage >= unit.current_hp or damage >= max(0.4, unit.current_hp * 0.45)):
            costs = {"attack": 48, "defense": 52, "speed": 40, "attack_range": 44}
            choice = min(stats, key=lambda name: (costs[name] + (30 if unit.stat(name) <= 2 else 0), name))
        return {"type": "damage_choice", "unit_id": unit.unit_id, "stat_name": choice}


    def choose_hell_sacrifice_action(self, battle: Battle, prompt: dict[str, Any], unit: Unit) -> dict[str, Any]:
        """A free click is still a real allied death; decline unless rebirth repays it."""
        best = (0.0, "decline")
        for unit_id in prompt.get("options", []):
            target = battle.units.get(unit_id)
            if target is None or target.unit_id == unit.unit_id or not target.alive:
                continue
            recipient = battle.effect_recipient(target)
            if (recipient.magic_immunity or recipient.total_shields() > 0 or recipient.dodge_charges > 0
                    or recipient.skill_non_damage_effects_blocked()):
                continue
            future_gain = next((gain for component in recipient.traits
                                if callable(score := getattr(component, "ai_sacrifice_gain", None))
                                if (gain := score()) is not None), None)
            if future_gain is None:
                continue
            if not any(enemy.alive for enemy in living_hostile_combatants(battle, unit.player_id)):
                continue
            immediate_loss = (recipient.current_hp * 125.0 + recipient.stat("attack") * 14.0
                              + (35.0 if recipient.turn_ready else 0.0))
            if recipient.current_mana > 0:
                future_gain -= recipient.current_mana * 12.0
            score = future_gain - immediate_loss
            if score > best[0] + 12.0:
                best = (score, unit_id)
        return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": best[1]}


    def choose_hell_dragon_sacrifice_action(self, battle: Battle, prompt: dict[str, Any], unit: Unit) -> dict[str, Any]:
        kind = str(prompt.get("kind") or "")
        options = [battle.units.get(str(unit_id)) for unit_id in prompt.get("options", [])]

        @expected_local(battle)
        def death_effect_value(target: Unit) -> float:
            return next((score(battle) for component in target.traits
                         if callable(score := getattr(component, "ai_hell_death_effect_value", None))), 0.0)

        @expected_local(battle)
        def loss(target: Unit) -> float:
            recipient = battle.effect_recipient(target)
            if (recipient is not target or recipient.magic_immunity or recipient.total_shields() > 0
                    or recipient.dodge_charges > 0 or recipient.skill_non_damage_effects_blocked()):
                return 10000.0
            return (target.current_hp * 95.0 + target.stat("attack") * 12.0
                    + (25.0 if target.turn_ready else 0.0) - death_effect_value(target))

        viable = [target for target in options if target is not None and target.alive and loss(target) < 10000]
        choice = "decline"
        if kind == "hell_dragon_effect":
            if viable:
                choice = max(viable, key=lambda target: (death_effect_value(target), -loss(target), target.unit_id)).unit_id
        elif kind == "hell_dragon_second":
            candidate_trait = next((trait for trait in unit.traits
                                    if callable(getattr(trait, "sacrifice_candidates", None))), None)
            offered_ids = {target.unit_id for target in options if target is not None}
            first_id = next((target.unit_id for target in candidate_trait.sacrifice_candidates(battle)
                             if target.unit_id not in offered_ids), "") if candidate_trait is not None else ""
            safe = [target for target in viable
                    if any(hero.unit_id not in {first_id, target.unit_id}
                           for hero in battle.hero_units(unit.player_id)
                           if not bool(getattr(hero, "is_siege_structure", False)))]
            if safe:
                choice = min(safe, key=lambda target: (loss(target), target.unit_id)).unit_id
        else:
            ranked = sorted(viable, key=lambda target: (loss(target), target.unit_id))
            if len(ranked) >= 2:
                enemies = living_hostile_combatants(battle, unit.player_id)
                return_value = 185.0 + unit.stat("attack") * 14.0
                for first in ranked:
                    second = next((target for target in ranked if target.unit_id != first.unit_id
                                   and any(hero.unit_id not in {first.unit_id, target.unit_id}
                                           for hero in battle.hero_units(unit.player_id)
                                           if not bool(getattr(hero, "is_siege_structure", False)))), None)
                    if (second is not None and enemies
                            and return_value > loss(first) + loss(second) + 25.0):
                        choice = first.unit_id
                        break
        return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": choice}


    def choose_hell_dragon_return_action(self, battle: Battle, unit: Unit) -> Optional[dict[str, Any]]:
        if battle.winner is not None:
            return None
        options = battle.hell_dragon_return_options_for(unit)
        if not options:
            return None
        profile = self.services.difficulty_profile("标准")
        scored = [(self.services.score_respawn_destination(battle, unit, cell, self.services.hero_style(unit), profile), cell) for cell in options]
        best_score, destination = max(scored, key=lambda item: (item[0], -item[1].y, -item[1].x))
        allies = [ally for ally in battle.player_units(unit.player_id) if ally.alive and ally.unit_id != unit.unit_id]
        if allies and best_score < -125.0:
            return None
        return {"type": "hell_dragon_return", "unit_id": unit.unit_id,
                "x": destination.x, "y": destination.y}


    def choose_hell_rescue_action(self, battle: Battle, prompt: dict[str, Any], unit: Unit) -> dict[str, Any]:
        best = (0.0, "decline")
        needs_hero = not any(not bool(getattr(hero, "is_siege_structure", False))
                             for hero in battle.hero_units(unit.player_id))
        for unit_id in prompt.get("options", []):
            target = next((body for body in battle.destroyed_units if body.unit_id == unit_id), None)
            if target is None or target.alive or target.player_id != unit.player_id:
                continue
            if needs_hero and (target.is_summon or target.is_clone
                               or bool(getattr(target, "is_siege_structure", False))):
                continue
            if target.is_summon and target.summoner_id:
                summoner = battle.units.get(target.summoner_id)
                if summoner is None or not summoner.alive:
                    continue
            score = (120.0 + target.stat("attack") * 18.0 + target.stat("defense") * 10.0
                     + target.targeting_range() * 6.0)
            score += max((bonus() for component in target.traits
                          if callable(bonus := getattr(component, "ai_hell_rescue_bonus", None))), default=0.0)
            if score > best[0]:
                best = (score, str(unit_id))
        return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": best[1]}


    def choose_hell_death_strike_action(self, battle: Battle, prompt: dict[str, Any], unit: Unit) -> dict[str, Any]:
        best = (0.0, "decline")
        for unit_id in prompt.get("options", []):
            target = battle.units.get(str(unit_id))
            if target is None or not target.alive:
                continue
            recipient = battle.effect_recipient(target)
            guards = min(2, recipient.total_shields() + recipient.dodge_charges)
            hits = max(0, 2 - guards)
            harm = min(recipient.current_hp, hits * battle.damage_rule.calculate_damage(
                unit.stat("attack"), recipient.stat("defense")))
            score = (harm * 140.0 + guards * 12.0 + (75.0 if harm >= recipient.current_hp and harm > 0 else 0.0))
            if recipient.player_id == unit.player_id:
                score *= -1.4
            if score > best[0]:
                best = (score, unit_id)
        return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": best[1]}


    def choose_rotation_damage_choice_action(self, battle: Battle, prompt: dict[str, Any], unit: Unit) -> dict[str, Any]:
        if prompt.get("kind") == "formation" and len(prompt["options"]) == 1:
            # A mandatory formation with one legal choice has no score comparison.
            return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": prompt["options"][0]}
        units = list(battle.all_units())
        original_units = {candidate.unit_id: candidate for candidate in units}
        kind = prompt.get("kind")
        local_optional = (kind in {"optional_swap", "optional_placement"}
                          and getattr(unit.ai_policy, "ai_local_optional_position_scoring", False))
        local_attack_swap = kind == "attack_swap" and any(
            getattr(component, "ai_local_attack_swap_position_scoring", False)
            for component in unit.iter_components()
        )
        local_positions = (
            local_optional or local_attack_swap or kind == "rotation" and any(
                getattr(component, "code", None) == "battle_rotation"
                and getattr(component, "ai_local_position_scoring", False)
                for component in unit.iter_components()
            ) or kind == "formation" and any(
                getattr(component, "ai_local_formation_position_scoring", False)
                for component in unit.iter_components()
            )
        )
        original_geometry = _position_reach(battle, units, include_movement=not local_optional) if local_positions else {}
        original_attacks = _custom_basic_attack_targets(battle, units) if local_optional else {}
        original_combat_stats = {candidate.unit_id: (candidate.stat("attack"), candidate.stat("defense"))
                                 for candidate in units if candidate.unit_id in original_geometry} if local_optional else {}
        compare_surviving_targets = kind in {"rotation", "formation"} or (
            unit.hero_code == "excel_r196" and kind in {"optional_swap", "optional_placement"}
        )
        placement_value = (getattr(unit.ai_policy, "placement_attack_value", None)
                           if kind == "optional_placement" and unit.hero_code == "excel_r196" else None)
        original_allies = tuple(candidate for candidate in units
                               if candidate.player_id == unit.player_id and candidate.alive and candidate.position is not None)
        original_context = copy_context()
        initial = {
            candidate.unit_id: (candidate.current_hp, candidate.current_mana,
                                candidate.total_shields(), candidate.alive,
                                0.0 if local_positions else self.services.reviewed_r17_position_value(battle, unit, candidate),
                                self.services.alexander_magic_coverage_value(battle, unit, candidate) if prompt.get("kind") == "attack_swap" else 0.0)
            for candidate in units
        }

        @cache
        def original_position(unit_id: str) -> float:
            return original_context.run(self.services.reviewed_r17_position_value, battle, unit, original_units[unit_id])

        @cache
        def original_threat(enemy_id: str, ally_id: str) -> float:
            return original_context.run(
                self.services.reviewed_r17_enemy_position_value_for_targets,
                battle, unit, original_units[enemy_id], (ally_id,))

        @cache
        def original_placement(ally_id: str) -> float:
            return original_context.run(placement_value, battle, original_units[ally_id])

        @expected_local(battle)
        def outcome(choice: str) -> float:
            placement_attack = None
            after_position = {}
            affected = {unit.unit_id, choice.partition("@")[0]}
            if local_optional and (source_id := prompt["action_payload"].get("unit_id")):
                affected.add(source_id)
            with battle_state_rollback(battle, ai_probe=False):
                # The outer enemy-view context is itself a probe; replay the real
                # damage hooks against that visible view, then restore every state.
                battle._ai_probe_active = False
                battle.pending_damage_choice = None
                battle._damage_choice_active = True
                battle._damage_choice_decisions = [*prompt["decisions"], choice]
                battle._damage_choice_event_index = 0
                battle._damage_choice_probe_default = True
                try:
                    battle._perform_action_steps(deepcopy(prompt["action_payload"]))
                except (ActionError, KeyError, ValueError, TypeError):
                    return -1000.0
                score = 0.0
                for candidate in units:
                    hp, mana, shields, alive, position_value, magic_value = initial[candidate.unit_id]
                    new_shields = candidate.total_shields()
                    value = (hp - candidate.current_hp) * 100.0
                    value += (mana - candidate.current_mana) * 18.0
                    value += max(0, shields - new_shields) * 20.0
                    if alive and self.services.scored_death_probability(candidate) > 0:
                        value += (90.0 * self.services.scored_death_probability(candidate) if direct_scoring() else 90.0)
                    score += -value if candidate.player_id == unit.player_id else value
                    present = candidate.position is not None and candidate.alive
                    if local_positions:
                        if (hp, mana, shields, alive) != (candidate.current_hp, candidate.current_mana,
                                                           new_shields, candidate.alive):
                            affected.add(candidate.unit_id)
                    elif present:
                        position_gain = self.services.reviewed_r17_position_value(battle, unit, candidate) - position_value
                        score += position_gain * (0.8 if candidate.player_id == unit.player_id else -0.8)
                    if (present and mandatory and (not local_positions or local_attack_swap)
                            and candidate.player_id == unit.player_id and candidate.unit_id != unit.unit_id):
                        magic_gain = self.services.alexander_magic_coverage_value(battle, unit, candidate) - magic_value
                        score += magic_gain
                        if local_attack_swap and magic_gain:
                            affected.add(candidate.unit_id)
                if local_positions:
                    geometry = _position_reach(battle, units, include_movement=not local_optional)
                    affected.update(candidate_id for candidate_id in original_geometry.keys() | geometry.keys()
                                    if original_geometry.get(candidate_id) != geometry.get(candidate_id))
                    if local_optional:
                        affected.update(candidate.unit_id for candidate in units if candidate.unit_id in geometry
                                        and original_combat_stats.get(candidate.unit_id)
                                        != (candidate.stat("attack"), candidate.stat("defense")))
                        scope = _changed_immediate_positions(battle, original_geometry, geometry, original_attacks,
                                                             _custom_basic_attack_targets(battle, units), affected)
                    else:
                        scope = (_directly_related_positions(original_geometry, affected)
                                 | _directly_related_positions(geometry, affected))
                    after_position = {
                        candidate.unit_id: self.services.reviewed_r17_position_value(battle, unit, candidate)
                        for candidate in units if candidate.unit_id in scope and candidate.unit_id in geometry
                    }
                    if local_attack_swap or local_optional:
                        for candidate_id in geometry:
                            if candidate_id in scope:
                                continue
                            gain = (_coarse_position_value(geometry, candidate_id)
                                    - _coarse_position_value(original_geometry, candidate_id))
                            score += gain * (0.8 if original_units[candidate_id].player_id == unit.player_id else -0.8)
                if not compare_surviving_targets and not local_positions:
                    return score
                if placement_value is not None and choice != "decline":
                    ally_id = choice.rsplit("@", 1)[0]
                    ally = original_units.get(ally_id)
                    if ally is not None and ally.alive:
                        placement_attack = ally_id, placement_value(battle, ally)
                defeated_allies = [ally.unit_id for ally in original_allies if not ally.alive]
                surviving_enemies = [candidate.unit_id for candidate in units
                                     if candidate.player_id != unit.player_id and candidate.position is not None
                                     and candidate.alive and (not local_positions or candidate.unit_id in after_position)]
            for candidate_id, position_value in after_position.items():
                gain = position_value - original_position(candidate_id)
                score += gain * (0.8 if original_units[candidate_id].player_id == unit.player_id else -0.8)
            if not compare_surviving_targets:
                return score
            if placement_attack is not None:
                ally_id, attack_value = placement_attack
                score += attack_value - original_placement(ally_id)
            # Compare enemy reach against the same surviving allies on both boards.
            # The existing defeat penalty already accounts for the missing bodies.
            return score - 0.8 * sum(original_threat(enemy, ally)
                                     for enemy in surviving_enemies for ally in defeated_allies)

        mandatory = prompt.get("kind") in {"attack_swap", "formation"}
        baseline = outcome("decline") if not mandatory else -1000.0
        best = (baseline + 8.0, "decline")
        for ally_id in prompt["options"]:
            score = outcome(ally_id)
            if mandatory and best[1] == "decline" or score > best[0]:
                best = (score, ally_id)
        return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": best[1]}


    def choose_uesugi_end_dash_action(self, battle: Battle, prompt: dict[str, Any], unit: Unit) -> dict[str, Any]:
        trait = next((component for component in unit.iter_components() if component.name == "轮末穿行"), None)
        if trait is None:
            return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": "decline"}
        routes = trait.routes(battle, unit)
        best = (0.0, "decline")
        before = uesugi_damage_state(battle)
        for choice in prompt.get("options", []):
            path = routes.get(choice)
            if path is None:
                continue
            with ai_probe_rollback(battle):
                try:
                    battle.pending_damage_choice = None
                    if not trait.execute_route(battle, unit, path):
                        continue
                    battle.advance_followup_actions()
                    battle.resolve_automatic_reaction_choices()
                    while battle.pending_chain is not None and battle.pending_damage_choice is None:
                        reactor = battle.get_unit(battle.pending_chain.current_unit_id())
                        options = battle.reaction_snapshot_for(reactor)["actions"]
                        reaction = self.choose_chain_reaction(battle, reactor, options, "standard")
                        battle.perform_action(reaction or {"type": "chain_skip"})
                except (ActionError, KeyError, TypeError, ValueError):
                    continue
                score = uesugi_damage_score(unit, before)
                if score > best[0]:
                    best = (score, choice)
        return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": best[1]}


    def choose_electronic_teleport_action(self, battle: Battle, prompt: dict[str, Any], unit: Unit) -> dict[str, Any]:
        trait = next((component for component in unit.iter_components()
                      if component.name == "电子龙轮末瞬移"), None)
        if trait is None:
            return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": "decline"}
        routes = trait.routes(battle, unit)
        original_value = self.services.reviewed_r17_position_value(battle, unit, unit)
        original_hp = unit.current_hp
        best = (6.0, "decline")
        for choice in prompt.get("options", []):
            destination = routes.get(choice)
            if destination is None:
                continue
            with ai_probe_rollback(battle):
                try:
                    battle.move_unit(unit, destination, forced=True, allow_anywhere=True,
                                     tags={"electronic_teleport", f"source:{unit.unit_id}"})
                except (ActionError, KeyError, TypeError, ValueError):
                    continue
                score = self.services.reviewed_r17_position_value(battle, unit, unit) - original_value
                score += (unit.current_hp - original_hp) * 100.0
                if score > best[0]:
                    best = (score, choice)
        return {"type": "damage_choice", "unit_id": unit.unit_id, "target_unit_id": best[1]}
