"""Small, shared AI features; skill owners choose weights and strategy.

These deliberately estimate capability rather than executing future actions.
Position/target queries belong inside the caller's complete probe boundary.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable
from wujiang.tactical.engine.core import ActionError, Battle, Position, Skill, Unit
from wujiang.tactical.engine import core
from wujiang.tactical.direct_queries import _raw
from wujiang.tactical.prediction import direct_scoring, note
from wujiang.tactical import stat_queries
import os

_WINDOW_BINDINGS=tuple((owner,name,getattr(owner,name),getattr(owner,name).__code__)
    for owner,names in ((Battle,('unit_cells','unit_cells_at','attack_target_allowed')),
                       (Unit,('footprint_cells_at','targeting_range','iter_components')),
                       (core.BattleComponent,('modify_targeting_range','basic_attack_origins')),
                       (core.BattleFieldEffect,('adjust_unit_targeting_range','can_attack_target','modify_unit_stat')),
                       (stat_queries,('stat_values_for',))) for name in names)


def ready_skills(battle: Battle, unit: Unit, *, timings=('active',), horizon=0, check_control=True) -> list[Skill]:
    if unit.cannot_use_skills:
        return []
    components = list(unit.iter_components()) if check_control else []
    return [skill for skill in unit.action_skills()
            if skill.timing in timings and skill.cooldown_remaining <= horizon
            and (skill.max_uses_per_battle is None
                 or skill.uses_this_battle < skill.max_uses_per_battle + skill.additional_battle_uses(battle, unit))
            and not any(component.blocks_skill_use(battle, unit, skill)[0] for component in components)]


def attack_scale_hint(skill: Skill, damaging: Callable[[str], bool]) -> float:
    """Owner-declared scaling takes priority over the older code catalog."""
    declared = getattr(skill, 'ai_heuristic_attack_scale', None)
    return max(0.0, float(declared)) if declared is not None else float(damaging(skill.code))


def damage_capability(skill: Skill, damaging: Callable[[str], bool]) -> bool:
    return bool(getattr(skill, 'ai_heuristic_damage', False)
                or attack_scale_hint(skill, damaging) > 0 or damaging(skill.code))


def extension_fraction(old_status, old_duration, new_status) -> float:
    if new_status is None or new_status is old_status:
        return 0.0
    if old_status is not None and old_duration is None:
        return 0.0
    duration = new_status.duration or 0
    return min(1.0, max(0, duration - max(0, old_duration or 0)) / max(1, duration))


def present_enemies(battle: Battle, actor: Unit) -> list[Unit]:
    return [unit for unit in battle.effect_units(battle.enemy_units(actor.player_id))
            if unit.alive and unit.position is not None and not unit.banished]


def ordinary_origins(battle: Battle, unit: Unit, *, future=False) -> list[Position]:
    if unit.position is None:
        return []
    cells = [unit.position]
    if not unit.cannot_move and not unit.cannot_normal_move:
        distance = unit.normal_move_distance() if future else unit.remaining_normal_move_distance(battle)
        if distance > 0:
            cells += battle.reachable_positions(unit, max_distance=distance, use_movement_cost=True)
    return list(dict.fromkeys(cells))


def has_attack_window(battle: Battle, source: Unit, target: Unit, origins: list[Position]) -> bool:
    original = source.position
    try:
        for cell in sorted(origins, key=lambda position: position.distance_to(target.position)):
            source.position = cell
            if battle.attack_target_allowed(source, target)[0]:
                return True
        return False
    finally:
        source.position = original


def attack_window_predicate(battle: Battle,source: Unit,origins: list[Position]):
    """Discard only range-impossible origins after proving queries readonly.

    Declared dependencies prove this one-cell actor's range has no position read.
    Remaining candidates still use the original complete legality function.
    """
    original=lambda target:has_attack_window(battle,source,target,origins)
    if not direct_scoring() or os.environ.get('WUJIANG_AI_ATTACK_WINDOW_PREFILTER','1')=='0':
        return original
    from wujiang.tactical.rooms import ai
    from wujiang.tactical.query_purity import position_queries_readonly
    if (type(battle) is not Battle or not ai._lazy_position_query_bindings_match()
            or any(getattr(owner,name) is not function or function.__code__ is not code
                   for owner,name,function,code in _WINDOW_BINDINGS)
            or not position_queries_readonly(battle.all_units())):
        return original
    data=vars(source)
    offsets=data.get('footprint_offsets')
    if (type(offsets) is not list or len(offsets)!=1 or type(offsets[0]) is not tuple
            or any(type(value) is not int for value in offsets[0]) or offsets[0]!=(0,0)):
        return original
    for part in source.iter_components():
        from wujiang.tactical.component_providers import EmptyComponentBranch
        if ('basic_attack_origins' in vars(part)
                or _raw(type(part),'basic_attack_origins') is not core.BattleComponent.basic_attack_origins):
            return original
        range_modifier=_raw(type(part),'modify_targeting_range')
        if range_modifier is not core.BattleComponent.modify_targeting_range:
            declaration=getattr(type(part),'_position_independent_queries',{}).get('modify_targeting_range')
            if type(declaration) is not EmptyComponentBranch or not declaration.matches(range_modifier):
                return original
        modifier=_raw(type(part),'modify_stat')
        if modifier is not core.BattleComponent.modify_stat:
            dependency=vars(modifier).get('_stat_dependencies') or vars(modifier).get('_readonly_stat_dependencies')
            if type(dependency) is not stat_queries.StatDependencies or not dependency.matches(modifier):
                return original
            if not dependency.position_independent:
                if any(type(getattr(owner,name)) not in (str,int,float,bool,type(None))
                       and not (owner is part and name=='owner' and getattr(part,name) is source and dependency.owner_fields)
                       for owner,names in ((part,dependency.fields),(source,dependency.owner_fields)) for name in names):
                    return original
    for effect in battle.field_effects:
        if any(name in vars(effect) or _raw(type(effect),name) is not getattr(core.BattleFieldEffect,name)
               for name in ('adjust_unit_targeting_range','can_attack_target')):
            return original
    reach=source.targeting_range()
    def evaluate(target):
        target_cells=battle.unit_cells(target)
        cells=[cell for cell in origins if any(cell.distance_to(spot)<=reach for spot in target_cells)]
        note('attack_window_origins_eliminated',len(origins)-len(cells))
        return has_attack_window(battle,source,target,cells)
    return evaluate


@dataclass(frozen=True)
class Threat:
    source: Unit
    power: float
    attacks: float
    spells: float
    exposure: float


def local_threats(battle: Battle, actor: Unit, damaging: Callable[[str], bool], *, minimum_attack=0) -> list[Threat]:
    """At most one reachability query per relevant enemy; no skill payloads."""
    rows = []
    for enemy in present_enemies(battle, actor):
        power = enemy.stat('attack')
        if power < minimum_attack:
            continue
        distance = battle.distance_between_units(enemy, actor)
        reach = enemy.targeting_range()
        if distance > reach + (0 if enemy.cannot_move or enemy.cannot_normal_move else enemy.normal_move_distance()):
            continue
        attacks = 0 if enemy.cannot_attack else min(2, enemy.attack_actions_per_turn())
        if attacks and any(not component.can_attack_target(battle, enemy, actor)[0]
                           for component in enemy.iter_components()):
            attacks = 0
        spells = min(2, sum(damage_capability(skill, damaging) for skill in ready_skills(battle, enemy, horizon=1)))
        if not attacks and not spells:
            continue
        current = battle.unit_target_in_range_and_line(enemy, actor, reach)
        if not current:
            origins = ordinary_origins(battle, enemy, future=True)
            original = enemy.position
            try:
                reachable = False
                for cell in sorted(origins, key=lambda position: position.distance_to(actor.position)):
                    enemy.position = cell
                    if battle.unit_target_in_range_and_line(enemy, actor, reach):
                        reachable = True
                        break
                if not reachable:
                    continue
            finally:
                enemy.position = original
        rows.append(Threat(enemy, power, attacks, spells, 1.0 if current else .6))
    return rows


def pressure_damage(battle: Battle, target: Unit, threats: list[Threat], *, minimum_attack=0) -> float:
    defense = target.stat('defense')
    value = 0.0
    for row in threats:
        if row.power < minimum_attack:
            continue
        basic = 0 if target.physical_immunity else row.attacks
        spells = 0 if target.magic_immunity else row.spells * .5
        damage = max(0.0, battle.damage_rule.calculate_damage(row.power, defense))
        value += min(target.max_health, damage * (basic + spells)) * row.exposure
    return value


def recovery_capacity(battle: Battle, unit: Unit, healing: Callable[[str], bool]) -> float:
    """Bounded recovery proxy; never invokes healing skills or turn hooks."""
    components = list(unit.iter_components())
    passive = sum(max(0.0, float(getattr(component, 'ai_recovery_per_turn', 0))) for component in components)
    if any(component.name in {'自然回血', '自然回复', '原地回复'} for component in components):
        passive = max(passive, .25)
    skills = [skill for skill in ready_skills(battle, unit, horizon=1)
              if healing(skill.code) or skill.ai_future_heal
              or getattr(skill, 'ai_heuristic_heal_amount', 0) > 0]
    mana_budget = unit.current_mana + (1.0 if any(component.name in {'自然回魔', '自然回复', '原地回复'}
                                                for component in components) else 0.0)
    skills = [skill for skill in skills if skill.mana_cost <= mana_budget]
    missing = max(0.0, unit.max_health - unit.current_hp)
    # A full-health healer can still need recovery after taking damage during
    # this control window. Keep that speculative value small and bounded.
    potential = max(missing, min(.125, unit.max_health * .1))
    active = sum(potential if skill.ai_future_heal else
                 max(0.0, float(getattr(skill, 'ai_heuristic_heal_amount', .25))) for skill in skills)
    return min(potential, passive + active)


def resource_sample(battle: Battle) -> dict:
    return {unit.unit_id:(unit, unit.current_hp, unit.current_mana, unit.total_shields(), unit.alive)
            for unit in battle.all_units()}


def resource_value(actor: Unit, before: dict) -> float:
    total = 0.0
    for unit, hp, mana, shields, alive in before.values():
        mana_loss = mana - unit.current_mana if math.isfinite(mana) and math.isfinite(unit.current_mana) else 0.0
        value = (hp - unit.current_hp) * 100.0 + mana_loss * 18.0
        value += max(0, shields - unit.total_shields()) * 20.0
        if alive and not unit.alive:
            value += 90.0
        total += value if unit.player_id != actor.player_id else -value * (1.3 if value > 0 else 1.0)
    return total


def position_proxy(battle: Battle, unit: Unit, damaging: Callable[[str], bool]) -> float:
    """Local reach/spacing value, without search or future damage probes."""
    if not unit.alive or unit.banished or unit.position is None:
        return 0.0
    opponents = present_enemies(battle, unit)
    if not opponents:
        return 0.0
    reach = unit.targeting_range()
    movement = 0 if unit.cannot_move or unit.cannot_normal_move else unit.remaining_normal_move_distance(battle)
    offense, progress, danger = 0.0, -48.0, 0.0
    attack_weight = 0 if unit.cannot_attack else (1.0 if unit.attacks_used < unit.attack_actions_per_turn() else .4)
    capabilities = min(2, sum(skill.target_mode not in {'self', 'none'}
        for skill in ready_skills(battle, unit))) * 12.0
    for enemy in opponents:
        distance = battle.distance_between_units(unit, enemy)
        progress = max(progress, -min(12, max(0, distance - reach - movement)) * 4.0)
        if battle.unit_can_be_selected(enemy, actor=unit)[0] and distance <= reach + movement:
            if battle.unit_target_in_range_and_line(unit, enemy, reach + movement):
                window = 1.0 if distance <= reach else .7
                damage = 0 if enemy.physical_immunity else min(enemy.current_hp,
                    max(0.0, battle.damage_rule.calculate_damage(unit.stat('attack'), enemy.stat('defense'))))
                basic = battle.attack_target_allowed(unit,enemy)[0] if distance <= reach else not unit.cannot_attack
                offense = max(offense, ((damage * 80.0 * attack_weight if basic else 0.0) + capabilities) * window)
        enemy_reach = enemy.targeting_range()
        enemy_move = 0 if enemy.cannot_move or enemy.cannot_normal_move else enemy.normal_move_distance()
        if distance > enemy_reach + enemy_move:
            continue
        basic = not enemy.cannot_attack and all(component.can_attack_target(battle,enemy,unit)[0]
                                                for component in enemy.iter_components())
        if not basic and not any(damage_capability(skill, damaging) for skill in ready_skills(battle, enemy)):
            continue
        if not battle.unit_target_in_range_and_line(enemy,unit,enemy_reach+enemy_move):
            continue
        exposure = 1.0 if distance <= enemy_reach and battle.unit_target_in_range_and_line(enemy, unit, enemy_reach) else .25
        raw = max(0.0, battle.damage_rule.calculate_damage(enemy.stat('attack'), unit.stat('defense')))
        danger += min(unit.current_hp, raw) * exposure
    urgency = 1.5 if unit.current_hp <= unit.max_health * .3 else 1.0
    return offense + progress - min(unit.max_health, danger) * 85.0 * urgency - (90.0 if danger >= unit.current_hp and danger > 0 else 0.0)


def displacement_score(context, skill) -> float:
    """One original effect plus target position features, chosen by its owner."""
    battle, actor = context.battle, context.actor
    with context.probe_rollback():
        try:
            target = battle.effect_recipient(battle.get_unit(str(context.payload['target_unit_id'])))
            before = resource_sample(battle)
            position = target.position
            old_value = position_proxy(battle, target, context.is_damaging_skill)
            cost = skill.mana_cost_for_payload(battle, actor, context.payload)
            queued = battle.build_queued_action(context.payload)
            battle.resolving_action = queued
            skill.execute(battle, actor, queued.payload)
        except (ActionError, KeyError, ValueError, TypeError):
            return -1000.0
        score = resource_value(actor, before) - cost * 12.0 - 8.0
        if target.alive and target.position != position:
            delta = position_proxy(battle, target, context.is_damaging_skill) - old_value
            score += delta if target.player_id == actor.player_id else -delta
        return score if score > 0 else -1000.0


def displacement_prefilter(battle, actor, payload, *, deals_damage=False) -> float:
    """Geometry/HP shortlist only; full original effects score the survivors."""
    target = battle.units.get(str(payload.get('target_unit_id') or ''))
    if target is None or target.position is None or payload.get('x') is None or payload.get('y') is None:
        return -1000.0
    target = battle.effect_recipient(target)
    destination = Position(int(payload['x']),int(payload['y']))
    opponents = present_enemies(battle,target)
    if not opponents:
        return -1000.0
    reach = target.targeting_range()
    def geometry(position):
        distance = min(position.distance_to(enemy.position) for enemy in opponents)
        progress = -min(12,max(0,distance-reach)) * 4.0
        def immediate(enemy):
            dx,dy=abs(position.x-enemy.position.x),abs(position.y-enemy.position.y)
            return position.distance_to(enemy.position)<=enemy.targeting_range() and (dx==0 or dy==0 or dx==dy)
        pressure = sum(1.0 if immediate(enemy) else .2
                       for enemy in opponents if not enemy.cannot_attack)
        return progress - pressure * (80.0 if target.current_hp <= target.max_health*.3 else 24.0)
    delta = geometry(destination) - geometry(target.position)
    score = delta if target.player_id==actor.player_id else -delta
    if deals_damage:
        if target.player_id!=actor.player_id and target.magic_immunity:
            return -1000.0
        damage = min(target.current_hp,max(0.0,battle.damage_rule.calculate_damage(actor.stat('attack'),target.stat('defense'))))
        score += damage * (100.0 if target.player_id!=actor.player_id else -130.0)
        if damage>=target.current_hp and damage>0:
            score += 90.0 if target.player_id!=actor.player_id else -120.0
    return score
