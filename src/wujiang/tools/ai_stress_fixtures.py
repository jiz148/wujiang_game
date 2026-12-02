"""Synthetic pressure states built from public hero objects and real gear."""
from __future__ import annotations

import math
import hashlib
import random
from types import SimpleNamespace


class FixtureBlocked(Exception):
    """A legal pressure opportunity could not be constructed, not an AI fault."""


def entry_position_allowed(battle, unit, position):
    from wujiang.tactical.heroes.registry import entry_footprint_offsets
    return (battle.can_place_unit(unit, position)
            and all(battle.in_bounds(cell := position.offset(dx, dy))
                    and (cell.x, cell.y) not in battle.blocked_cells
                    and not battle.is_occupied(cell, mover=unit)
                    for dx, dy in entry_footprint_offsets(unit)))


def incoming_reaction_window(battle, actor, *, perform=False):
    """Declare an actually legal incoming action, including when attacks are banned."""
    from wujiang.tactical.engine.core import ActionError
    from wujiang.tactical.rooms import ai
    failures = []
    attempted = 0
    for attacker in battle.current_turn_bundle_units():
        if attacker.player_id == actor.player_id:
            continue
        def declarations():
            try:
                preview = battle.basic_attack_preview_for_payload(attacker, {})
                payloads = ai.attack_payloads_for_action(battle, attacker, {'preview': preview})
                yield from sorted(payloads, key=lambda p: p.get('target_unit_id') != actor.unit_id)
            except ActionError as exc:
                failures.append(str(exc))
            # Only inspect skill previews if no ordinary attack can supply a
            # legal window. Unrelated previews must not delay a valid attack.
            for skill in attacker.action_skills():
                if skill.timing not in ('active', 'instant'):
                    continue
                try:
                    action, reason = isolated_skill_action(battle, attacker, skill)
                    if action.get('available'):
                        yield from ai.skill_payloads_for_action(battle, attacker, action)
                    elif reason:
                        failures.append(reason)
                except ActionError as exc:
                    failures.append(str(exc))
        for payload in declarations():
            attempted += 1
            try:
                queued = battle.build_queued_action(payload)
                # Self-buffs are not a substitute incoming offensive action.
                targets = getattr(queued, 'target_unit_ids', ()) or ()
                if actor.unit_id not in targets and getattr(queued, 'target_unit_id', None) != actor.unit_id:
                    continue
                if perform:
                    try:
                        battle.perform_action(payload)
                    except ActionError as exc:
                        raise FixtureBlocked(f'Formal incoming declaration rejected: {exc}') from exc
                    if battle.pending_chain is None:
                        raise FixtureBlocked('Formal incoming action resolved without an optional reaction window')
                    return battle.pending_chain
                return battle.create_reaction_window(queued)
            except ActionError as exc:
                failures.append(str(exc))
    raise FixtureBlocked(f'No legal incoming declaration in this pressure state; tried {attempted} payloads; '
                         + '; '.join(failures[-3:]))


def location(value):
    kind = type(value)
    methods = {}
    for name in ('preview', 'can_use', 'ai_payload_candidates', 'ai_priority_score',
                 'ai_direct_effect_score', 'ai_effective_enemy_impact', 'execute', 'modify_stat'):
        function = getattr(kind, name, None)
        while hasattr(function, '__wrapped__'):
            function = function.__wrapped__
        if hasattr(function, '__code__'):
            filename = function.__code__.co_filename.replace('\\', '/')
            if '/src/' in filename:
                filename = 'src/' + filename.split('/src/', 1)[1]
            methods[name] = {'file': filename,
                             'line': function.__code__.co_firstlineno}
    return {'class': kind.__module__ + '.' + kind.__qualname__, 'methods': methods}


def skill_inventory(actor):
    return [dict(code=skill.code, name=skill.name, timing=skill.timing, **location(skill))
            for skill in actor.action_skills()]


def catalog():
    from wujiang.tactical.heroes.registry import HERO_REGISTRY, IMPLEMENTED_EXCEL_HERO_CODES
    from wujiang.tactical.heroes.excel_roster_data import EXCEL_HERO_SPECS
    from wujiang.platform.ai_build import build_info
    codes = sorted(c for c in HERO_REGISTRY if not c.startswith('strategy_')
                   and (not c.startswith('excel_') or c in IMPLEMENTED_EXCEL_HERO_CODES))
    specs = {s['code']: {k: s.get(k, '') for k in ('code', 'name', 'race', 'role', 'attribute')}
             for s in EXCEL_HERO_SPECS}
    info = build_info()
    binaries = []
    def walk(value):
        if isinstance(value, dict):
            if value.get('available') and value.get('binary'):
                binaries.append(value['binary'])
            for child in value.values():
                walk(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                walk(child)
    walk(info)
    return dict(status='ok', heroes=codes, hidden=sorted(set(HERO_REGISTRY) - set(codes)),
                specs=specs, build=info, binaries=sorted(set(binaries)))


def build_fixture(spec, progress):
    from wujiang.tactical.engine import core
    from wujiang.tactical.heroes.registry import create_hero, entry_footprint_offsets
    from wujiang.tactical.rooms.equipment import load_equipment_catalog
    from wujiang.tactical.rooms.equipment_effects import EquipmentStatus
    from wujiang.tactical.rooms.synergy import synergy_counts, SynergyField

    seed, scenario = spec['seed'], spec['scenario']
    variant = spec.get('fixture_variant', 0)
    random.seed(seed)
    background_seed = seed if scenario == 'mixed-open' else seed ^ int(hashlib.sha256(
        (spec['hero'] + ':' + scenario).encode()).hexdigest()[:8], 16)
    background_seed ^= variant * 0x9E3779B1
    rng = random.Random(background_seed)
    data = catalog()
    pool = data['heroes']
    if scenario.startswith('electronic'):
        selected = [c for c in pool if '电子' in str(data['specs'].get(c, {}))]
    elif scenario.startswith('hell'):
        selected = [c for c in pool if '地狱' in data['specs'].get(c, {}).get('name', '')]
    else:
        selected = pool
    if not selected:
        selected = pool
    rng.shuffle(selected)
    battle = core.Battle(width=16, height=16)
    battle.fast_ai_simulation = True
    battle.record_live_visual_events = False
    battle.chess_rng = random.Random(seed)
    progress('fixture.constructor', active_hero=spec['hero'], unit_index=0)
    actor = create_hero(spec['hero'], 1)
    planned = [actor]
    for index in range(1, spec['units']):
        code = (spec['hero'] if scenario == 'focus-equipped' and index % 2 == 0
                else 'elite_soldier' if index == 1 else selected[(index - 2) % len(selected)])
        progress('fixture.constructor', active_hero=code, unit_index=index)
        planned.append(create_hero(code, 1 if index % 2 == 0 else 2))
    entries = [entry_footprint_offsets(u) for u in planned]
    area = sum(len(body) for body in entries)
    span = max(max(max(x for x, y in body) - min(x for x, y in body),
                   max(y for x, y in body) - min(y for x, y in body)) + 1 for body in entries)
    side = max(16, math.ceil(math.sqrt(area * 2)), span + 4)
    battle.width = battle.height = side  # before any body/field has entered
    center = core.Position(side // 2, side // 2)
    cells = [core.Position(x, y) for y in range(side) for x in range(side)]
    if scenario == 'mixed-open' or variant % 3 == 1:
        cells.sort(key=lambda p: (p.x % 2 or p.y % 2, p.distance_to(center), p.y, p.x))
    else:
        cells.sort(key=lambda p: (p.distance_to(center), p.y, p.x))
    units = []
    equipment = load_equipment_catalog() if scenario.endswith('equipped') else {}
    gear = [name for name in ('木盾', '重爪', '机械头盔') if name in equipment]
    progress('fixture.units', requested=spec['units'], actor=spec['hero'])
    for index in range(spec['units']):
        unit = planned[index]
        code = unit.hero_code
        position = next((p for p in cells if entry_position_allowed(battle, unit, p)), None)
        if position is None:
            raise ValueError(f'Cannot place unit {index + 1}/{spec["units"]}: {code}; actor footprint {actor.footprint_offsets}')
        progress('fixture.add_unit', active_hero=code, unit_index=index)
        battle.add_unit(unit, position)
        units.append(unit)
        if gear:
            name = gear[(index + seed) % len(gear)]
            item = equipment[name]
            for stat, amount in item['stats'].items():
                if hasattr(unit.base_stats, stat):
                    setattr(unit.base_stats, stat, getattr(unit.base_stats, stat) + float(amount))
                elif stat == 'max_health':
                    unit.max_health += float(amount); unit.current_hp += float(amount)
            unit.add_status(EquipmentStatus(name, item['attributes'], item['effect']))
    if equipment:
        progress('fixture.synergies')
        tags = {u.hero_code: {name: getattr(u, name) for name in ('role', 'race', 'attribute')} for u in units}
        active = {side: [row for row in synergy_counts([SimpleNamespace(code=u.hero_code)
                    for u in units if u.player_id == side], tags) if row['tier']] for side in (1, 2)}
        field = SynergyField(active)
        battle.add_field_effect(field); field.apply_initial(battle)
    progress('fixture.turn_start')
    order = [units[1], actor, *units[2:]] if scenario == 'mixed-reaction' else units
    battle.configure_turn_order([u.unit_id for u in order])
    battle.start_battle()
    if 'history' in scenario:
        progress('fixture.death_history')
        for i in range(4):
            body = create_hero('elite_soldier', 1 if i % 2 == 0 else 2)
            place = next((p for p in cells if battle.can_place_unit(body, p)), None)
            if place is None:
                break
            battle.add_unit(body, place)
            battle.resolve_damage(core.DamageContext(source=None, target=body, attack_power=0,
                raw_damage=9999, is_skill=False, action_name='AI pressure fixture history'))
        for unit in battle.all_units():
            if unit.alive:
                unit.current_hp = max(.1, min(unit.current_hp, unit.max_health * .35))
    # Refill only the normal printed mana cap. Do not forge hero-owned counters,
    # cooldowns, marks, transformation flags or mana-point conditions.
    for unit in battle.all_units():
        cap = unit.max_mana()
        if math.isfinite(cap):
            unit.current_mana = 0 if variant % 3 == 2 else max(0, cap)
    if scenario == 'mixed-reaction':
        progress('fixture.reaction_window')
        battle.pending_chain = incoming_reaction_window(battle, actor, perform=bool(spec.get('clean_sample_only')))
    metadata = dict(actor_id=actor.unit_id, actor_name=actor.name, actor_code=actor.hero_code,
        requested_units=spec['units'], actual_units=len(battle.units), board=[battle.width, battle.height],
        background_seed=background_seed, fixture_variant=variant,
        resource_state='depleted' if variant % 3 == 2 else 'printed mana cap',
        roster=[dict(code=u.hero_code, player=u.player_id, position=u.position.to_dict() if u.position else None)
                for u in units], equipment=gear, series_pool_size=len(selected),
        destroyed_history=len(battle.destroyed_units),
        skills=skill_inventory(actor), traits=[dict(name=t.name, **location(t)) for t in actor.traits],
        limits='Synthetic state; no invented per-hero conditions. Missing legal opportunities are reported.')
    return battle, actor.unit_id, metadata


def isolated_skill_action(battle, actor, skill):
    """Same public entry construction as Battle.action_snapshot_for's skill loop.

    Kept test-only so a slow sibling preview cannot block this skill's audit.
    Formal whole-decision samples always use the unmodified official entry.
    """
    data = skill.to_public_dict(battle)
    if skill.timing == 'active':
        if actor.can_take_turn_actions(battle):
            available, reason = skill.can_use(battle, actor, {})
        else:
            available, reason = False, 'Actor cannot take a turn action'
    elif skill.timing == 'instant':
        available, reason = skill.can_use(battle, actor, {})
    else:
        available, reason = False, 'Not a turn/instant action; preview only'
    data['available'] = available
    data['kind'] = 'skill'
    data['preview'] = battle.filter_preview_targets(actor, skill.preview(battle, actor),
        ignore_stealth=skill.ignores_stealth_for_payload(battle, actor, {}),
        replace_cells=data['target_mode'] in {'ally', 'enemy', 'unit'},
        require_line_targeting=data['target_mode'] in {'ally', 'enemy', 'unit'} and skill.requires_direct_unit_target_line,
        line_target_range=skill.direct_unit_target_range(battle, actor, {}))
    sources = battle.mounted_skill_effect_sources(actor, skill)
    if sources:
        data['effect_source_options'] = [{'unit_id': source.unit_id, 'name': source.name} for source in sources]
    for component in list(actor.iter_components()):
        component.modify_skill_action_entry(battle, actor, skill, data)
    return data, reason
