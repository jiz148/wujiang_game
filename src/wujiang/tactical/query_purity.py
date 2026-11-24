"""Prove readonly query hooks without caching their values or live containers.

Rollback may recreate a component list. That changes a value-cache key, but it
does not make an unchanged, scalar-only modifier impure. Check current objects
against reusable type/code plans instead of rebuilding whole-battle StatViews.
"""
from abc import ABCMeta
from types import FunctionType, GetSetDescriptorType, ModuleType
import weakref
import os

from wujiang.tactical.direct_queries import _raw, _MISSING
from wujiang.tactical.prediction import _session

_QUERY_HOOKS = ('modify_normal_move_distance', 'modify_targeting_range', 'modify_attack_actions_per_turn',
    'modify_normal_move_actions_per_turn', 'basic_attack_payload_metadata', 'basic_attack_preview',
    'basic_attack_area_cells', 'basic_attack_origins', 'basic_attack_area_affects_allies',
    'can_attack_target', 'can_attack_target_with_payload', 'can_use_basic_attack',
    'ignores_direct_unit_target_line', 'reveals_stealth_to', 'grants_magic_immunity_to',
    'grants_physical_immunity_to', 'blocks_direct_effects', 'blocks_basic_attack_non_damage_effects',
    'allied_basic_heal_amount', 'allows_block_counter', 'grants_block_counter', 'grants_counter')
_INSTANCE_HOOKS = ('provided_components', 'modify_stat', 'modify_received_stat_change', 'projected_trait_for', *_QUERY_HOOKS)


def _dependencies_match(dependencies):
    from wujiang.tactical.component_providers import EmptyComponentBranch
    if type(dependencies) is not tuple:
        return False
    for entry in dependencies:
        if type(entry) is not tuple or len(entry)!=3:
            return False
        owner,name,proof=entry
        if type(name) is not str or type(proof) is not EmptyComponentBranch:
            return False
        if type(owner) is ModuleType:
            function=vars(owner).get(name)
        elif type(owner) in (type,ABCMeta) and type(owner).__getattribute__ is type.__getattribute__:
            function=_raw(owner,name)
        else:
            return False
        if not proof.matches(function):
            return False
    return True


def readonly_query_methods(*names, dependencies=(), position_independent=()):
    """Object-owned declarations for reviewed readonly position-query hooks."""
    def declare(kind):
        from wujiang.tactical.component_providers import EmptyComponentBranch
        proofs = dict(getattr(kind, '_readonly_query_methods', {}))
        for name in names:
            function = getattr(kind, name)
            if name not in (*_QUERY_HOOKS,'modify_stat','blocks_skill_use') or type(function) is not FunctionType or function.__closure__:
                raise TypeError('A reviewed position-query method is required')
            proofs[name] = EmptyComponentBranch(name, function)
        kind._readonly_query_methods = proofs
        independent=dict(getattr(kind,'_position_independent_queries',{}))
        for name in position_independent:
            if name not in proofs:
                raise TypeError('Position independence needs a readonly query declaration')
            independent[name]=proofs[name]
        kind._position_independent_queries=independent
        bindings=list(getattr(kind,'_readonly_query_dependencies',()))
        for owner,name in dependencies:
            function=vars(owner).get(name) if type(owner) is ModuleType else _raw(owner,name)
            if type(function) is not FunctionType or function.__closure__:
                raise TypeError('A plain reviewed query dependency is required')
            bindings.append((owner,name,EmptyComponentBranch(name,function)))
        kind._readonly_query_dependencies=tuple(bindings)
        return kind
    return declare


def readonly_query_properties(*names):
    """Certify reviewed getters, without evaluating them during qualification."""
    def declare(kind):
        from wujiang.tactical.component_providers import EmptyComponentBranch
        proofs=dict(getattr(kind,'_readonly_query_properties',{}))
        for name in names:
            descriptor=_raw(kind,name)
            if (type(descriptor) is not property or descriptor.fset is not None or descriptor.fdel is not None
                    or type(descriptor.fget) is not FunctionType or descriptor.fget.__closure__):
                raise TypeError('A reviewed readonly getter is required')
            proofs[name]=(descriptor,EmptyComponentBranch(name,descriptor.fget))
        kind._readonly_query_properties=proofs
        return kind
    return declare


class UnsupportedQuery(Exception):
    pass


class ReadonlyQueries:
    def __init__(self, kernel, core):
        self.kernel, self.core = kernel, core
        self.plans = {}
        self.current = {}

    def plan(self, kind, unit=False):
        key = kind, unit
        if key in self.current:
            return self.current[key]
        saved = self.plans.get(key)
        if (saved is not None and self.kernel.type_versions_match((kind,), saved[0])
                and self.kernel.function_codes_match(saved[1])
                and _dependencies_match(saved[2].get('dependencies',()))
                and all(proof.matches(function) for proof, function in saved[2].get('proofs', ()))):
            self.current[key] = saved[2]
            return saved[2]
        core = self.core
        if (type(kind) not in (type, ABCMeta) or type(kind).__getattribute__ is not type.__getattribute__
                or kind.__getattribute__ is not object.__getattribute__
                or _raw(kind, '__getattr__') is not _MISSING
                or type(_raw(kind, '__dict__')) is not GetSetDescriptorType):
            raise UnsupportedQuery()
        dependencies=getattr(kind,'_readonly_query_dependencies',())
        if not _dependencies_match(dependencies):
            raise UnsupportedQuery()
        codes, result = {}, {'proofs': [], 'dependencies':dependencies}
        def fields(names):
            for name in names:
                if hasattr(_raw(kind, name), '__get__') and type(_raw(kind, name)) is not FunctionType:
                    raise UnsupportedQuery()
        if unit:
            from wujiang.tactical.stat_queries import _LEDGER_FIELDS
            if kind.__setattr__ is not core.Unit.__setattr__ or kind.__delattr__ is not object.__delattr__:
                raise UnsupportedQuery()
            if any(isinstance(value, property) and _raw(kind, name) is not getattr(core.Unit, name, None)
                   for owner in kind.__mro__ for name, value in vars(owner).items()):
                raise UnsupportedQuery()
            names = ('stat', '_stat_without_query_cache', 'iter_components', 'projected_traits',
                     'innate_traits_suppressed', 'is_bp_benched', 'total_shields',
                     'normal_move_distance', 'targeting_range', 'attack_actions_per_turn','footprint_cells_at')
            for name in names:
                function = _raw(kind, name)
                if function is not getattr(core.Unit, name):
                    raise UnsupportedQuery()
                codes[function] = function.__code__
            fields((*names, 'base_stats', 'skills', 'traits', 'statuses', '_triggered_skill_definitions',
                    'unit_id','hero_code','is_army_soldier','footprint_offsets',
                    'stat_minimums', 'is_clone', 'is_summon', 'banished', 'alive', '_battle_ref', 'position', *_LEDGER_FIELDS))
        else:
            from wujiang.tactical.component_providers import EmptyComponentBranch
            property_proofs=getattr(kind,'_readonly_query_properties',{})
            for owner in kind.__mro__:
                for name, value in vars(owner).items():
                    if isinstance(value, property):
                        if value is not _raw(core.Skill, name) or _raw(kind, name) is not value:
                            declared=property_proofs.get(name) if type(property_proofs) is dict else None
                            if (type(declared) is not tuple or len(declared)!=2 or declared[0] is not value
                                    or _raw(kind,name) is not value or type(declared[1]) is not EmptyComponentBranch
                                    or not declared[1].matches(value.fget)):
                                raise UnsupportedQuery()
                            result['proofs'].append((declared[1],value.fget))
                        codes[value.fget] = value.fget.__code__
            names = ('provided_components', 'modify_stat', 'modify_received_stat_change', 'projected_trait_for')
            fields((*names, 'owner', 'suppresses_innate_traits', 'suppresses_projected_traits'))
            for name in names:
                function = _raw(kind, name)
                if type(function) is not FunctionType:
                    raise UnsupportedQuery()
                codes[function] = function.__code__
                if name in ('modify_received_stat_change', 'projected_trait_for') and function is not getattr(core.BattleComponent, name):
                    raise UnsupportedQuery()
            function = _raw(kind, 'modify_stat')
            if function is not core.BattleComponent.modify_stat:
                from wujiang.tactical.stat_queries import StatDependencies
                proof = vars(function).get('_stat_dependencies') or vars(function).get('_readonly_stat_dependencies')
                if type(proof) is StatDependencies and proof.matches(function):
                    fields(proof.fields)
                    result['stat'] = proof
                else:
                    declared=getattr(kind,'_readonly_query_methods',{}).get('modify_stat')
                    if type(declared) is not EmptyComponentBranch or not declared.matches(function):
                        raise UnsupportedQuery()
                    result['proofs'].append((declared,function))
            function = _raw(kind, 'provided_components')
            if function is not core.BattleComponent.provided_components:
                from wujiang.tactical.component_providers import EmptyComponentBranch
                fixed = vars(function).get('_readonly_component_fields')
                empty = vars(function).get('_empty_component_branch')
                if type(fixed) is tuple and fixed and all(type(p) is EmptyComponentBranch and p.matches(function) for p in fixed):
                    fields(p.field for p in fixed)
                    result['children'] = tuple(p.field for p in fixed)
                    result['optional_children'] = vars(function).get('_readonly_optional_children') is True
                    result['proofs'].extend((proof, function) for proof in fixed)
                elif type(empty) is EmptyComponentBranch and empty.matches(function):
                    fields((empty.field,))
                    result['empty'] = empty.field
                    result['proofs'].append((empty, function))
                else:
                    raise UnsupportedQuery()
            from wujiang.tactical.component_providers import EmptyComponentBranch
            declarations = getattr(kind, '_readonly_query_methods', {})
            for name in _QUERY_HOOKS:
                function = _raw(kind, name)
                if type(function) is not FunctionType:
                    raise UnsupportedQuery()
                codes[function] = function.__code__
                if function is getattr(core.BattleComponent, name):
                    continue
                proof = declarations.get(name) if type(declarations) is dict else None
                if type(function) is not FunctionType or type(proof) is not EmptyComponentBranch or not proof.matches(function):
                    raise UnsupportedQuery()
                codes[function] = function.__code__
                result['proofs'].append((proof, function))
        getattr(kind, 'stat' if unit else 'modify_stat')
        versions = self.kernel.type_versions((kind,))
        if versions is None:
            raise UnsupportedQuery()
        if len(self.plans) < 256:
            self.plans[key] = versions, tuple(codes.items()), result
        self.current[key] = result
        return result

    def component(self, part, unit):
        core = self.core
        if not isinstance(part, core.BattleComponent):
            raise UnsupportedQuery()
        plan = self.plan(type(part))
        if (os.environ.get('WUJIANG_AI_NATIVE_QUERY_FIELDS', '1') != '0'
                and hasattr(self.kernel, 'readonly_component_state')):
            proof = plan.get('stat')
            result = self.kernel.readonly_component_state(part, unit,
                proof.fields if proof is not None else (), proof.owner_fields if proof is not None else (),
                plan.get('children', ()), plan.get('empty'), bool(plan.get('optional_children')),
                _INSTANCE_HOOKS, _MISSING, core.Position)
            if result is None:
                raise UnsupportedQuery()
            return result
        return self._component_original(part, unit, plan)

    def _component_original(self, part, unit, plan):
        core = self.core
        data = vars(part)
        if (any(name in data for name in ('provided_components', 'modify_stat', 'modify_received_stat_change', 'projected_trait_for'))
                or any(name in data for name in _QUERY_HOOKS)
                or data.get('owner') is not unit):
            raise UnsupportedQuery()
        for name in ('suppresses_innate_traits', 'suppresses_projected_traits'):
            if type(getattr(part, name, False)) not in (bool, int, float, str, type(None)):
                raise UnsupportedQuery()
        proof = plan.get('stat')
        if proof is not None:
            for owner, names in ((part, proof.fields), (unit, proof.owner_fields)):
                for name in names:
                    if hasattr(_raw(type(owner), name), '__get__'):
                        raise UnsupportedQuery()
                    value = getattr(owner, name)
                    if type(value) not in (bool, int, float, str, type(None)) and not (name == 'owner' and value is unit):
                        raise UnsupportedQuery()
        if 'empty' in plan and data.get(plan['empty'], _MISSING) is not None:
            raise UnsupportedQuery()
        from wujiang.tactical.settlement_reuse import _plain_data
        children = plan.get('children', ())
        if any(not _plain_data(value, core) for name, value in data.items() if name != 'owner' and name not in children):
            raise UnsupportedQuery()
        values = tuple(data.get(name, _MISSING) for name in children)
        if not plan.get('optional_children') and any(value is None for value in values):
            raise UnsupportedQuery()
        return values

    def check(self, units):
        core = self.core
        from wujiang.tactical.stat_queries import _STATS, _plain_ledger_fields, original_stat_bindings
        self.current = {}
        if len(units) > 128 or not original_stat_bindings(core):
            return False
        self.plan(type(units[0]), unit=True)
        reference = vars(units[0]).get('_battle_ref')
        if type(reference) is not weakref.ReferenceType:
            return False
        battle = reference()
        if (type(battle) is not core.Battle or 'all_units' in vars(battle)
                or getattr(battle, 'special_mode_codes', ())):
            return False
        from wujiang.tactical.direct_queries import _chain_trait_suppression, _suppression_mode
        if (_suppression_mode(core.Unit.innate_traits_suppressed.__code__) is None
                or _chain_trait_suppression(core, battle, units[0]) is None):
            return False
        for effect in battle.field_effects:
            if type(effect).__getattribute__ is not object.__getattribute__ or _raw(type(effect), '__getattr__') is not _MISSING:
                return False
            if ('modify_unit_stat' in vars(effect) or _raw(type(effect), 'modify_unit_stat') is not core.BattleFieldEffect.modify_unit_stat):
                return False
            if any(name in vars(effect) or _raw(type(effect), name) is not getattr(core.BattleFieldEffect, name)
                   for name in ('basic_attack_payload_metadata', 'adjust_unit_targeting_range')):
                return False
        # Reviewed modifiers may count destroyed bodies. Validate their plain
        # flags too; this does not cache their stats or discard death history.
        if type(battle.destroyed_units) is not list:
            return False
        for unit in battle.destroyed_units:
            self.plan(type(unit),unit=True)
            if (type(unit.unit_id) is not str or type(getattr(unit,'hero_code','')) is not str
                    or any(type(getattr(unit,name,False)) not in (bool,int,float)
                           for name in ('alive','is_clone','is_summon','is_army_soldier'))):
                return False
        for unit in units:
            self.plan(type(unit), unit=True)
            data = vars(unit)
            reference = data.get('_battle_ref')
            if type(reference) is not weakref.ReferenceType or reference() is not battle:
                return False
            if any(type(getattr(unit, name)) not in (bool, int, float) for name in ('is_clone', 'is_summon', 'banished', 'alive')):
                return False
            if type(unit.position) not in (core.Position, type(None)):
                return False
            if (any(name in data for name in ('stat', '_stat_without_query_cache', 'iter_components', 'projected_traits',
                    'innate_traits_suppressed', 'is_bp_benched', 'total_shields',
                    'normal_move_distance','targeting_range','attack_actions_per_turn','footprint_cells_at'))
                    or unit.is_clone or type(unit.base_stats) is not core.Stats
                    or any(type(getattr(unit.base_stats, name)) not in (bool, int, float) for name in _STATS)
                    or type(unit.stat_minimums) is not dict
                    or any(type(k) is not str or type(v) not in (bool, int, float) for k,v in unit.stat_minimums.items())):
                return False
            offsets=data.get('footprint_offsets')
            if (type(offsets) is not list or any(type(pair) is not tuple or len(pair)!=2
                    or any(type(value) is not int for value in pair) for pair in offsets)
                    or type(unit.unit_id) is not str or type(getattr(unit,'hero_code','')) is not str
                    or type(getattr(unit,'is_army_soldier',False)) not in (bool,int,float)):
                return False
            groups = [unit.skills, unit.traits, unit.statuses]
            if any(type(group) is not list for group in groups):
                return False
            definitions = data.get('_triggered_skill_definitions', {})
            if type(definitions) is not dict:
                return False
            parts = [*unit.skills, *unit.traits, *unit.statuses, *definitions.values()]
            for part in parts:
                children = self.component(part, unit)
                for child in children:
                    if child is not None:
                        # iter_components yields each direct child without
                        # recursively invoking its own provider.
                        self.component(child, unit)
        return _plain_ledger_fields(units)


def position_queries_readonly(units):
    session = _session.get()
    state = session.get('stat_views') if session is not None else None
    if not state or not units or state.get('readonly_queries_disabled'):
        return False
    proof = state.get('readonly_queries')
    if proof is None:
        from wujiang.tactical.engine import core
        proof = state['readonly_queries'] = ReadonlyQueries(state['kernel'], core)
    try:
        valid = proof.check(units)
    except (UnsupportedQuery, AttributeError, TypeError):
        valid = False
    if not valid:
        # Eligibility may later improve, but the original scorer remains
        # correct. Avoid paying for a failed proof on every remaining payload.
        state['readonly_queries_disabled'] = True
    return valid
