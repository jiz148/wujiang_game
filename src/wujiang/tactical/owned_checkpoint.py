"""Prove that declared stored children introduce no hidden runtime objects.

This does not cache components or scores and never invokes a provider. The
complete checkpoint still captures and validates every reachable child field.
"""
from abc import ABCMeta
from types import FunctionType, GetSetDescriptorType

from wujiang.tactical.component_providers import EmptyComponentBranch, StoredRuntimeChildren
from wujiang.tactical.direct_queries import _raw, _MISSING
from wujiang.tactical.prediction import _session, note


class UnsupportedChildren(Exception):
    pass


class DeferredRuntimeChildren(Exception):
    """Keep the original path until a new stored-child case repeats enough."""


def _storage_kind(kind, core):
    """Discovery reads plain storage, not arbitrary properties of its owner.

    A property unrelated to discovery does not make the entire saved graph
    unsafe. Provider methods/child fields are checked separately below, and
    DirectSnapshot still validates serialization and captures every object.
    This deliberately does not certify query purity or cache property values.
    """
    if (type(kind) not in (type, ABCMeta)
            or type(kind).__getattribute__ is not type.__getattribute__
            or kind.__getattribute__ is not object.__getattribute__
            or _raw(kind, '__getattr__') is not _MISSING
            or kind.__setattr__ not in (object.__setattr__, core.Unit.__setattr__)
            or kind.__delattr__ is not object.__delattr__
            or kind.__eq__ is not object.__eq__ or kind.__hash__ is not object.__hash__):
        return False
    for owner in kind.__mro__:
        for name, value in vars(owner).items():
            if not name.startswith('__') and type(value) not in (FunctionType, staticmethod, classmethod, property):
                if any('__get__' in vars(cls) for cls in type(value).__mro__):
                    return False
    return type(_raw(kind, '__dict__')) is GetSetDescriptorType


class StoredRuntimeProof:
    def __init__(self, kernel, core, *, defer_runtime=False):
        self.kernel, self.core = kernel, core
        self.plans = {}
        self.runtime_ready = not defer_runtime

    def plan(self, kind, unit):
        key = kind, unit
        saved = self.plans.get(key)
        if saved is not None and self.kernel.type_versions_match((kind,), saved[0]) and self.kernel.function_codes_match(saved[1]):
            if all(proof.matches(function) for proof,function in saved[2].get('proofs', ())):
                return saved[1], saved[2]
        core = self.core
        if not _storage_kind(kind, core):
            raise UnsupportedChildren()
        names = ('iter_components','projected_traits','innate_traits_suppressed') if unit else (
            'provided_components','projected_trait_for','runtime_children')
        codes, result = [], {'names':names,'proofs':[], 'storage_property':any(
            type(value) is property and value is not vars(core.Unit).get(name)
            and value is not vars(core.Skill).get(name)
            for owner in kind.__mro__ for name,value in vars(owner).items())}
        for name in names:
            function = _raw(kind,name)
            original = getattr(core.Unit if unit else core.BattleComponent,name)
            if type(function) is not FunctionType:
                raise UnsupportedChildren()
            codes.append((function,function.__code__))
            if function is original:
                continue
            if not unit and name == 'runtime_children':
                runtime = vars(function).get('_readonly_runtime_children')
                if (type(runtime) is not StoredRuntimeChildren or not runtime.matches(function)
                        or hasattr(_raw(kind, runtime.field), '__get__')):
                    raise UnsupportedChildren()
                if not self.runtime_ready:
                    self.runtime_ready = True
                    raise DeferredRuntimeChildren()
                result['runtime'] = runtime
                result['proofs'].append((runtime, function))
                continue
            if unit or name != 'provided_components':
                raise UnsupportedChildren()
            fixed = vars(function).get('_readonly_component_fields')
            empty = vars(function).get('_empty_component_branch')
            if type(fixed) is tuple and fixed and all(type(p) is EmptyComponentBranch and p.matches(function) for p in fixed):
                fields = tuple(p.field for p in fixed)
                result.update(fields=fields,optional=vars(function).get('_readonly_optional_children') is True)
                result['proofs'].extend((proof,function) for proof in fixed)
            elif type(empty) is EmptyComponentBranch and empty.matches(function):
                fields = (empty.field,)
                result['empty'] = empty.field
                result['proofs'].append((empty,function))
            else:
                raise UnsupportedChildren()
            if any(hasattr(_raw(kind,field),'__get__') for field in fields):
                raise UnsupportedChildren()
        getattr(kind,names[0])
        versions = self.kernel.type_versions((kind,))
        if versions is None:
            raise UnsupportedChildren()
        if len(self.plans)<256:
            self.plans[key] = versions,tuple(codes),result
        return tuple(codes),result

    def check(self,battle):
        core = self.core
        self.uses_properties=False
        if type(battle.units) is not dict or type(battle.destroyed_units) is not list:
            raise UnsupportedChildren()
        codes,proofs,seen = {},[],set()
        for unit in [*battle.units.values(),*battle.destroyed_units]:
            current,plan = self.plan(type(unit),True)
            codes.update(current)
            data = vars(unit)
            if any(name in data for name in plan['names']):
                raise UnsupportedChildren()
            queue=[]
            for name in ('skills','traits','statuses'):
                group=data.get(name)
                if type(group) is not list:
                    raise UnsupportedChildren()
                queue.extend(group)
            definitions=data.get('_triggered_skill_definitions',{})
            if type(definitions) is not dict:
                raise UnsupportedChildren()
            queue.extend(definitions.values())
            while queue:
                part=queue.pop()
                if id(part) in seen:
                    continue
                seen.add(id(part))
                if not isinstance(part,core.BattleComponent):
                    raise UnsupportedChildren()
                current,plan=self.plan(type(part),False)
                # Preserve the existing capture/hit budget for both kinds of
                # speculative stored-child extension (historical field name).
                if plan['storage_property'] or plan.get('runtime') is not None:
                    self.uses_properties=True
                codes.update(current);proofs.extend(plan['proofs'])
                data=vars(part)
                if any(name in data for name in plan['names']):
                    raise UnsupportedChildren()
                if 'empty' in plan and data.get(plan['empty'],_MISSING) is not None:
                    raise UnsupportedChildren()
                for field in plan.get('fields',()):
                    child=data.get(field,_MISSING)
                    if child is None and plan['optional']:
                        continue
                    if not isinstance(child,core.BattleComponent):
                        raise UnsupportedChildren()
                    queue.append(child)
                runtime = plan.get('runtime')
                if runtime is not None:
                    children = data.get(runtime.field, _MISSING)
                    if runtime.shape == 'values' and type(children) is dict:
                        queue.extend(children.values())
                    elif runtime.shape == 'sequence' and type(children) in (tuple, list):
                        queue.extend(children)
                    elif runtime.shape == 'single' and isinstance(children, core.BattleComponent):
                        queue.append(children)
                    else:
                        raise UnsupportedChildren()
        return tuple(codes.items()),tuple(dict.fromkeys(proofs))


def stored_runtime_proof(battle,kernel,core):
    session=_session.get()
    if session.get('stored_runtime_children_unsupported'):
        return None
    delay = session.get('stored_runtime_children_delay', 0)
    if delay:
        session['stored_runtime_children_delay'] = delay - 1
        note('stored_runtime_children_admission_misses')
        return None
    budget=session.get('storage_property_budget',{})
    if budget.get('disabled'):
        # A property had already made the old stored-child guard decline for
        # the rest of this decision. Resume that path; the original native
        # discovery/capture is still attempted by direct_checkpoint first.
        return None
    proof=session.get('stored_runtime_children_proof')
    if proof is None:
        proof=session['stored_runtime_children_proof']=StoredRuntimeProof(kernel,core,defer_runtime=True)
    try:
        evidence=proof.check(battle)
        if evidence is not None and proof.uses_properties:
            # This is only an admission hint: a collision can at most choose
            # a complete capture. It never identifies equal states or values.
            # Distinct move/threat positions should first use original rollback
            # rather than paying to capture a graph which may never recur.
            budget=session.setdefault('storage_property_budget',{})
            positions=[]
            for unit in battle.units.values():
                position=vars(unit).get('position')
                if position is not None and type(position) is not core.Position:
                    return None
                positions.append((id(unit),position))
            key=tuple(positions)
            seen=budget.setdefault('positions',set())
            if key not in seen:
                if len(seen)<128:
                    seen.add(key)
                note('storage_property_admission_misses')
                return None
        return evidence
    except DeferredRuntimeChildren:
        # A complete graph capture is dearer than a handful of old rollbacks.
        # This is an admission hint only, never a state or score cache key.
        session['stored_runtime_children_delay'] = 15
        note('stored_runtime_children_admission_misses')
        return None
    except (UnsupportedChildren,AttributeError,TypeError):
        session['stored_runtime_children_unsupported']=True
        return None
