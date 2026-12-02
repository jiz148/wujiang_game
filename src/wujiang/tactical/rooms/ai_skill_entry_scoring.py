"""AISkillEntryScoring: shared AI scoring and queries for skill_entry."""

from __future__ import annotations

from contextvars import copy_context
from functools import cache
from typing import Any, Callable, Protocol
from typing import Any, Callable, Iterable, Optional
from wujiang.tactical.rooms.ai_probe import ai_probe_rollback
from wujiang.tactical.prediction import (expected_numeric, expected_local, forecasting_active, direct_scoring, rules_enabled,
    prediction_session, record_candidates, note, expected_attack_damage,
    attack_damage_distribution, sum_distributions, prediction_rollback, ForecastRandom, RULES_VERSION,
    expected_vector, joint_utilities_enabled, disable_joint_utilities, stable_observations, UnstableObservation)
from wujiang.tactical.engine.core import (
    ActionError,
    Battle,
    DamageContext,
    HealContext,
    HeroUnit,
    Position,
    QueuedAction,
    TemporaryDefenseStatus,
    Unit,
    battle_state_rollback,
)

class AISkillEntryScoringServices(Protocol):
    """The exact room services used by this scoring family."""
    DAMAGING_SKILL_CODES: Any
    DifficultyProfile: Any
    _score_skill_payload: Callable[..., Any]
    alexander_magic_coverage_value: Callable[..., Any]
    estimate_damage: Callable[..., Any]
    nova_paid_action_adjustment: Callable[..., Any]
    r23_action_delta: Callable[..., Any]
    r23_action_state: Callable[..., Any]
    reviewed_r17_position_value: Callable[..., Any]


class AISkillEntryScoring:
    """Owns this coherent family; the room keeps compatibility calls."""

    def __init__(self, services: AISkillEntryScoringServices) -> None:
        self.services = services

    def alexander_expected_swap_value(self, battle: Battle, actor: Unit) -> float:
        """Price the mandatory post-attack swap before spending an attack."""
        from wujiang.tactical.heroes.mechanics.alexander import AlexanderAfterAttackSwapTrait
        from wujiang.tactical.heroes.mechanics.gladiator_core import gladiator_swap
        from wujiang.tactical.rooms.ai_decisions import (
            _coarse_position_value, _directly_related_positions, _position_reach,
        )

        allies = AlexanderAfterAttackSwapTrait.legal_allies(battle, actor)
        if not allies:
            return 0.0
        units = list(battle.player_units(actor.player_id))
        originals = {unit.unit_id: unit for unit in units}
        original_geometry = _position_reach(battle, battle.all_units())
        original_context = copy_context()
        before_immunity = {unit.unit_id: unit.magic_immunity for unit in units}
        before_magic = {unit.unit_id: self.services.alexander_magic_coverage_value(battle, actor, unit) for unit in units}

        @cache
        def original_position(unit_id: str) -> float:
            return original_context.run(self.services.reviewed_r17_position_value, battle, actor, originals[unit_id])

        @cache
        def original_coarse_position(unit_id: str) -> float:
            return _coarse_position_value(original_geometry, unit_id)

        best = -1000.0
        for ally in allies:
            with ai_probe_rollback(battle):
                before_state = self.services.r23_action_state(battle)
                if not gladiator_swap(battle, actor, ally, skill_code="alexander_attack_swap", via_skill=False):
                    continue
                value = self.services.r23_action_delta(actor, before_state)
                geometry = _position_reach(battle, battle.all_units())
                affected = {actor.unit_id, ally.unit_id}
                affected.update(unit_id for unit_id in original_geometry.keys() | geometry.keys()
                                if original_geometry.get(unit_id) != geometry.get(unit_id))
                affected.update(
                    unit_id for unit_id, (unit, hp, mana, shields, dodges, alive, _) in before_state.items()
                    if (hp, mana, shields, dodges, alive) != (
                        unit.current_hp, unit.current_mana, unit.total_shields(), unit.dodge_charges, unit.alive)
                )
                affected.update(unit.unit_id for unit in units if unit.magic_immunity != before_immunity[unit.unit_id])
                scope = (_directly_related_positions(original_geometry, affected)
                         | _directly_related_positions(geometry, affected))
                after_positions = {
                    unit.unit_id: self.services.reviewed_r17_position_value(battle, actor, unit)
                    for unit in units if unit.unit_id in scope
                }
                value += sum(self.services.alexander_magic_coverage_value(battle, actor, unit) - before_magic[unit.unit_id]
                             for unit in units)

            value += 0.65 * sum(position - original_position(unit_id)
                                for unit_id, position in after_positions.items())
            value += 0.65 * sum(_coarse_position_value(geometry, unit_id) - original_coarse_position(unit_id)
                                for unit_id in originals if unit_id not in scope)
            best = max(best, value)
        return max(-100.0, min(100.0, best)) if best > -1000.0 else 0.0


    def alexander_magic_coverage_value(self, battle: Battle, actor: Unit, ally: Unit) -> float:
        if ally.player_id != actor.player_id or not ally.magic_immunity or not ally.alive or ally.position is None:
            return 0.0
        threats = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if enemy.alive and enemy.position is not None and not enemy.banished and not enemy.cannot_use_skills
                   and any(skill.timing == "active" and skill.code in self.services.DAMAGING_SKILL_CODES for skill in enemy.skills)
                   and battle.distance_between_units(enemy, ally) <= enemy.normal_move_distance() + enemy.targeting_range()]
        if not threats:
            return 0.0
        ally_cells = set(battle.unit_cells(ally))
        value = 0.0
        for enemy in threats:
            damage = self.services.estimate_damage(battle, ally, enemy.stat("attack"))
            pressure = min(48.0, min(ally.current_hp, damage) * 80.0)
            if actor.hero_code == "excel_r194" and damage >= ally.current_hp:
                # The ordinary HP utility is capped by remaining HP. For a
                # payable Pierce on the current grid, also value the saved unit.
                for code in ("pierce", "chess_synergy_pierce"):
                    skill = enemy.skill_map().get(code)
                    if (skill is not None and skill.cooldown_remaining == 0
                            and enemy.can_pay_mana(skill.mana_cost)
                            and any(not ally_cells.isdisjoint(line) for line in skill.patterns(battle, enemy))):
                        pressure += 90.0
                        break
            value = max(value, pressure)
        return value




    def nova_paid_action_adjustment(self, battle: Battle, actor: Unit, code: str, payload: dict[str, Any]) -> float:
        """Account for the payment event before the skill's ordinary effect score."""
        if not battle.has_weather("电磁场") and not any(
            unit.alive and any(getattr(component, "ai_nova_payment_field", False)
                               for component in unit.traits)
            for unit in battle.all_units()
        ):
            return 0.0
        try:
            skill = actor.get_skill(code)
            cost = skill.mana_cost_for_payload(battle, actor, payload)
            payer = skill.mana_payer(battle, actor)
        except (ActionError, ValueError, KeyError, TypeError):
            return 0.0
        if cost <= 0 or not payer.can_pay_mana(cost):
            return 0.0
        adjustment = 0.0
        if battle.unit_in_weather("电磁场", payer):
            loss = min(payer.current_hp, payer.max_health / 8.0)
            if payer.current_hp <= payer.max_health / 8.0 + 1e-9:
                return -1000.0
            adjustment -= loss * 170.0
        for nova in battle.all_units():
            if (not any(getattr(component, "ai_nova_payment_field", False)
                        for component in nova.traits) or not nova.alive or nova.banished
                    or nova.position is None or battle.distance_between_units(nova, payer) > 3):
                continue
            adjustment += 16.0 if nova.player_id == actor.player_id else -24.0
        return adjustment


    def hell_shuffle_score(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target is None or target.unit_id == actor.unit_id or target.player_id != actor.player_id:
            return -1000.0
        recipient = battle.effect_recipient(target)
        if (not recipient.alive or recipient.total_shields() > 0 or recipient.dodge_charges > 0
                or recipient.skill_non_damage_effects_blocked()):
            return -1000.0
        if not battle.hell_rebirth_options_for(recipient):
            return -1000.0
        rebirth_value = next((value for component in recipient.traits
                              if callable(score := getattr(component, "ai_shuffle_rebirth_value", None))
                              if (value := score(battle, actor)) is not None), None)
        if rebirth_value is None:
            return -1000.0
        lost_position = 16.0 if recipient.turn_ready else 0.0
        current_value = recipient.current_hp * 120.0 + recipient.current_mana * 13.0 + lost_position
        return rebirth_value - current_value - 22.0


_BOUND_SERVICE: AISkillEntryScoring | None = None

def bind_room(service: AISkillEntryScoring) -> None:
    global _BOUND_SERVICE
    _BOUND_SERVICE = service

def _require_service() -> AISkillEntryScoring:
    if _BOUND_SERVICE is None:
        raise RuntimeError("AI room services have not been bound")
    return _BOUND_SERVICE

@expected_numeric(independent=True)
def alexander_expected_swap_value(battle: Battle, actor: Unit) -> float:
    """Price the mandatory post-attack swap before spending an attack."""
    return _require_service().alexander_expected_swap_value(battle, actor)


@expected_numeric(independent=True)
def alexander_magic_coverage_value(battle: Battle, actor: Unit, ally: Unit) -> float:
    return _require_service().alexander_magic_coverage_value(battle, actor, ally)


@expected_numeric(independent=True)
def hell_shuffle_score(battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
    return _require_service().hell_shuffle_score(battle, actor, payload)
