"""Skip complete no-op notification passes in direct scoring only.

Live/legacy callbacks are untouched. Every current component is checked; the
cache retains class proofs, never battle results or a stale component list.
"""
import os
from types import MemberDescriptorType

from wujiang.tactical.prediction import _session, note

_MISSING = object()
_SCALARS = (bool, int, float, str, bytes, type(None))
_NAMES = ("iter_components", "projected_traits", "innate_traits_suppressed", "_battle_ref",
          "banished", "alive", "is_clone", "is_summon", "skills", "traits", "statuses",
          "_triggered_skill_definitions", "provided_components", "projected_trait_for",
          "suppresses_innate_traits", "timing")


_SUPPRESSION_CODES = {}


def _suppression_mode(code):
    previous = _SUPPRESSION_CODES.get(code, _MISSING)
    if previous is not _MISSING:
        return previous
    from wujiang.tactical.prediction_inline import code_hash
    value = {'25365816c69cdf1c5b2e4d5fd69a1ea6d58398ad32e90368bdd4e03f47855e42': False,
            'af4a2da3a52117b444a87bd7427381e672d7370468ed8113f19d6aaec73e81bc': True,
            'cf941086700263132677189bb35635d4e33600295b1ca3e4257dfd4dc64c0e3d': True}.get(code_hash(code))
    if len(_SUPPRESSION_CODES) < 4:
        _SUPPRESSION_CODES[code] = value
    return value


def _chain_trait_suppression(core, battle, unit):
    """Read only the reviewed chain suppression shape; unknown inputs decline."""
    if not _suppression_mode(core.Unit.innate_traits_suppressed.__code__):
        return False
    data = vars(battle)
    action = data.get('_opening_reaction_action')
    if action is None:
        action = data.get('_reaction_trait_suppression_action')
    if action is None:
        chain = data.get('pending_chain')
        if chain is not None:
            if (type(chain) is not core.ReactionWindow
                    or core.ReactionWindow.__getattribute__ is not object.__getattribute__
                    or _raw(core.ReactionWindow, '__getattr__') is not _MISSING
                    or type(_raw(core.ReactionWindow, 'queued_action')) is not MemberDescriptorType):
                return None
            action = chain.queued_action
    if action is None:
        return False
    kind = core.QueuedAction
    if (type(action) is not kind or kind.__getattribute__ is not object.__getattribute__
            or _raw(kind, '__getattr__') is not _MISSING or _raw(kind, '__bool__') is not _MISSING
            or any(type(_raw(kind, name)) is not MemberDescriptorType for name in ('payload', 'target_unit_ids'))
            or hasattr(_raw(type(unit), 'unit_id'), '__get__')):
        return None
    payload, targets = action.payload, action.target_unit_ids
    if type(payload) is not dict or type(targets) not in (list, tuple):
        return None
    flag = payload.get('suppress_target_traits_during_chain')
    unit_id = vars(unit).get('unit_id')
    if (type(flag) not in (bool, int, float, str, bytes, type(None)) or type(unit_id) is not str
            or any(type(value) is not str for value in targets)):
        return None
    return bool(flag and unit_id in targets)


def _raw(kind, name):
    for owner in kind.__mro__:
        if name in vars(owner):
            return vars(owner)[name]
    return _MISSING


def _class_plan(kind, hook, unit, kernel, cache, core):
    key = kind, hook, unit
    previous = cache.get(key)
    if previous is not None:
        versions, codes, result = previous
        if kernel.type_versions_match((kind,), versions) and kernel.function_codes_match(codes):
            return result
    contract = core._DIRECT_COMPONENT_DISCOVERY
    expected = (contract[:3] if unit else (contract[4],) if hook == 'projection' else (contract[3], contract[4], contract[8]) if hook == "runtime_children" else contract[3:5] if hook == "components" else
                (contract[3], contract[4], contract[5 if hook == "sync_linked_state" else 6]))
    if unit:
        expected = (*expected, core._DIRECT_STEP_COST_BINDINGS[2][2])
    names = (("iter_components", "projected_traits", "innate_traits_suppressed", "is_bp_benched") if unit else
             ('projected_trait_for',) if hook == 'projection' else
             ("provided_components", "projected_trait_for"))
    if not unit and hook not in ('components', 'projection'):
        names += (hook,)
    if not unit and hook in core._DIRECT_NOTIFICATION_HOOKS:
        expected = (contract[3], contract[4], core._DIRECT_NOTIFICATION_HOOKS[hook] or _MISSING)
    if not unit and hook == 'normal_movement_step_cost':
        expected = (contract[3], contract[4], core._DIRECT_STEP_COST_BINDINGS[0][2])
    if (type(kind).__getattribute__ is not type.__getattribute__
            or _raw(kind, "__getattribute__") is not object.__getattribute__
            or _raw(kind, "__getattr__") is not _MISSING):
        return False
    empty_field = None
    children = None
    optional_children = False
    actual = tuple(_raw(kind, name) for name in names)
    for name, method, original in zip(names, actual, expected):
        if method is original:
            continue
        if name != 'provided_components' or os.environ.get('WUJIANG_AI_DYNAMIC_COMPONENTS', '1') == '0':
            return False
        from wujiang.tactical.component_providers import EmptyComponentBranch
        from types import FunctionType
        fixed = vars(method).get('_readonly_component_fields') if type(method) is FunctionType else None
        if (os.environ.get('WUJIANG_AI_FIXED_COMPONENT_DISCOVERY','1') != '0'
                and hook != 'runtime_children' and type(fixed) is tuple and fixed and all(
                type(p) is EmptyComponentBranch and p.matches(method) for p in fixed)):
            children = tuple(p.field for p in fixed)
            optional_children = vars(method).get('_readonly_optional_children') is True
            if any(hasattr(_raw(kind, field), '__get__') for field in children):
                return False
        else:
            proof = vars(method).get('_empty_component_branch') if type(method) is FunctionType else None
            if type(proof) is not EmptyComponentBranch or not proof.matches(method):
                return False
            empty_field = proof.field
            if hasattr(_raw(kind, empty_field), '__get__'):
                return False
    fields = (("skills", "traits", "statuses", "_triggered_skill_definitions", "_battle_ref",
               "banished", "is_summon", "is_clone", "alive", "position") if unit else
              ("suppresses_innate_traits", "timing"))
    if any(hasattr(_raw(kind, name), "__set__") for name in fields):
        return False
    suppression = _raw(kind, "suppresses_innate_traits")
    if not unit and suppression is not _MISSING and type(suppression) not in _SCALARS:
        return False
    # An ordinary class lookup assigns CPython's inherited invalidation tag.
    getattr(kind, names[0])
    versions = kernel.type_versions((kind,))
    if versions is None:
        return False
    from types import FunctionType
    codes = tuple((method, method.__code__) for method in dict.fromkeys((*expected, *actual)) if type(method) is FunctionType)
    result = (suppression, _raw(kind, 'timing'))
    if children is not None:
        result += (None, children, optional_children)
    elif empty_field is not None:
        result += (empty_field,)
    if len(cache) < 1024:
        cache[key] = versions, codes, result
    return result


def _query_context(battle, hook):
    session = _session.get()
    if session is None:
        return None
    from wujiang.tactical.engine import core
    # Native discovery does not model field-owned trait suppression. Recheck
    # every read, since a field can enter after this context was first cached.
    if any(('suppresses_unit_traits' in vars(effect)
            or type(effect).suppresses_unit_traits is not core.BattleFieldEffect.suppresses_unit_traits)
           for effect in battle.field_effects):
        return None
    contexts = session.setdefault("direct_query_contexts", {})
    context = contexts.get(hook, _MISSING)
    if context is _MISSING:
        contexts[hook] = None
        if os.environ.get("WUJIANG_AI_DIRECT_EMPTY_HOOKS", "1") == "0":
            return None
        if (type(battle) is not core.Battle or core.Battle.__getattribute__ is not object.__getattribute__
                or _raw(core.Battle, "__getattr__") is not _MISSING
                or any(hasattr(_raw(core.Battle, name), "__get__") for name in (
                    "units", "special_mode_codes", 'pending_chain', '_opening_reaction_action', '_reaction_trait_suppression_action'))
                or _suppression_mode(core.Unit.innate_traits_suppressed.__code__) is None
                or core.Battle.all_units is not core._DIRECT_COMPONENT_DISCOVERY[7]):
            return None
        from wujiang.platform.ai_prediction_native import load_kernel
        kernel = load_kernel()
        if kernel is None or not hasattr(kernel, "component_snapshot"):
            return None
        versions = kernel.type_versions((core.Battle,))
        if versions is None:
            return None
        cache = session.setdefault("direct_hook_types", {})
        def classify(kind, unit):
            result = _class_plan(kind, hook, unit, kernel, cache, core)
            return cache.get((kind, hook, unit), False) if result is not False else False
        context = core, kernel, classify, ({}, {}), (core.Battle,), versions, core.Skill
        contexts[hook] = context
    if context is None:
        return None
    core, kernel, classify, native_plans, kinds, versions, skill = context
    if (type(battle) is not kinds[0] or core.Battle is not kinds[0] or core.Skill is not skill
            or not kernel.type_versions_match(kinds, versions)
            or not kernel.function_codes_match(core._DIRECT_COMPONENT_CODES)):
        return None
    data = vars(battle)
    if "all_units" in data or type(data.get("units")) is not dict:
        return None
    modes = data.get("special_mode_codes", ())
    if type(modes) not in (tuple, list, set, frozenset) or any(type(value) is not str for value in modes):
        return None
    return core, kernel, classify, modes, native_plans


def empty_hook_pass(battle, hook):
    context = _query_context(battle, hook)
    if context is None:
        return False
    core, kernel, classify, modes, native_plans = context
    if not kernel.empty_component_pass(battle.units, battle, classify, hook,
                                       "real_men" in modes, core.Skill, _NAMES, _MISSING, *native_plans):
        return False
    note("direct_empty_" + hook + "_passes")
    return True


def component_snapshot(battle, unit):
    context = _query_context(battle, "components")
    if context is None:
        return None
    core, kernel, classify, modes, native_plans = context
    if "real_men" in modes or not hasattr(kernel, "component_snapshot"):
        return None
    suppressed = _chain_trait_suppression(core, battle, unit)
    if suppressed is None:
        return None
    result = kernel.component_snapshot(battle.units, battle, unit, classify, "components",
                                       "arena" in modes, core.Skill, _NAMES, _MISSING, *native_plans, suppressed)
    if result is not None:
        note("direct_component_snapshots")
    return result


def default_movement_cost(battle, unit):
    """Prove every live step-cost hook is the original no-op, per step.

    No cached component list or assumption about intervening terrain callbacks.
    Custom providers, projections, field hooks and instance overrides fall back.
    """
    if os.environ.get('WUJIANG_AI_DEFAULT_STEP_COST','1') == '0':
        return False
    session = _session.get()
    if session is None:
        return False
    if any(vars(battle).get(name) is not None for name in (
            'pending_chain', '_opening_reaction_action', '_reaction_trait_suppression_action')):
        return False
    saved = session.setdefault('default_step_proofs', {})
    entries = saved.get(id(unit), ())
    for proof in entries:
        if proof.unit is unit and proof.matches():
            note('default_movement_cost_hits')
            return True
    context = _query_context(battle, 'normal_movement_step_cost')
    if context is None:
        return False
    core, kernel, classify, modes, native_plans = context
    bindings = core._DIRECT_STEP_COST_BINDINGS
    if (any(getattr(owner,name) is not function or function.__code__ is not code
            for owner,name,function,code in bindings)
            or 'real_men' in modes or 'is_bp_benched' in vars(unit)
            or _raw(type(unit),'is_bp_benched') is not bindings[2][2]):
        return False
    fields = vars(battle).get('field_effects')
    if type(fields) is not list:
        return False
    for effect in fields:
        kind = type(effect)
        if (kind.__getattribute__ is not object.__getattribute__ or _raw(kind,'__getattr__') is not _MISSING
                or 'normal_movement_step_cost' in vars(effect)
                or _raw(kind,'normal_movement_step_cost') is not bindings[1][2]):
            return False
    result = kernel.component_snapshot(battle.units, battle, unit, classify, 'normal_movement_step_cost',
        'arena' in modes, core.Skill, _NAMES, _MISSING, *native_plans, False)
    if result is None:
        return False
    # No source projection means discovery depends only on this unit and its
    # stored children. Never infer a world-independent proof for a summon.
    if unit.is_summon or unit.is_clone or unit.banished:
        return False
    try:
        proof = _DefaultStepProof(core, kernel, battle, unit, result, fields, native_plans)
        if proof.matches() and len(saved) < 128:
            saved[id(unit)] = [proof, *entries[:1]]
    except (AttributeError, TypeError, ValueError):
        pass
    note('default_movement_cost_steps')
    return True


class _DefaultStepProof:
    """Validate live discovery state on every edge, without rerunning discovery."""
    def __init__(self, core, kernel, battle, unit, parts, fields, native_plans):
        self.core, self.kernel, self.unit = core, kernel, unit
        self.classes = core.Battle, core.Unit, core.Skill
        objects = list({id(value): value for value in (battle, unit, *parts, *fields)}.values())
        kinds = tuple(dict.fromkeys(type(value) for value in objects))
        for kind in kinds:
            getattr(kind, '__getattribute__')
        self.kinds = kinds
        self.versions = kernel.type_versions(kinds)
        if self.versions is None:
            raise ValueError('Unassigned lookup version')
        codes = dict(core._DIRECT_COMPONENT_CODES)
        codes.update((function, code) for _, _, function, code in core._DIRECT_STEP_COST_BINDINGS)
        for plans in native_plans:
            for kind in kinds:
                row = plans.get(kind)
                if row and row is not False:
                    codes.update(row[1])
        self.codes = tuple(codes.items())
        self.guard = kernel.make_excluding_field_guard([
            (value, vars(value), tuple(vars(value).items()), ()) for value in objects])
        self.containers = []
        for group in (unit.skills, unit.traits, unit.statuses, battle.field_effects):
            if type(group) is not list:
                raise TypeError('Ordinary component lists required')
            self.containers.append((group, tuple(group), None))
        definitions = vars(unit).get('_triggered_skill_definitions')
        if definitions is not None:
            if type(definitions) is not dict:
                raise TypeError('Ordinary definition dictionary required')
            self.containers.append((definitions, tuple(definitions.items()), None))
        modes = vars(battle).get('special_mode_codes')
        if type(modes) is list:
            self.containers.append((modes, tuple(modes), None))
        elif type(modes) is set:
            self.containers.append((modes, tuple(modes), frozenset(id(value) for value in modes)))

    def matches(self):
        from collections import deque
        core, kernel = self.core, self.kernel
        return (self.classes == (core.Battle, core.Unit, core.Skill)
            and kernel.type_versions_match(self.kinds, self.versions)
            and kernel.function_codes_match(self.codes)
            and kernel.field_guard_matches(self.guard, _MISSING)
            and kernel.graph_matches([], [], self.containers, deque))
