"""Reuse a reviewed scalar only under the same complete probe checkpoint.

Owners supply the query and its additional dependencies. No position-only
keys, approximate scores, extra effects, or persistent battle plans live here.
"""
from types import FunctionType, ModuleType
import math
import os
import random
import weakref

from wujiang.tactical.component_providers import EmptyComponentBranch
from wujiang.tactical.direct_queries import _raw
from wujiang.tactical.engine import core
from wujiang.tactical.prediction import _session, direct_scoring, note
from wujiang.tactical.query_purity import ReadonlyQueries, UnsupportedQuery, _dependencies_match


# Bind before any query can run. A replaced base method, changed code/defaults
# or getter must not be blessed merely because the battle graph is unchanged.
_CORE_BINDINGS=[]
_CORE_CODES=[]
_CORE_PROOFS=[]
for _kind in (core.Battle,core.Unit,core.Skill,core.BattleComponent,core.BattleFieldEffect,core.SummaryDamageRule):
    for _name in dir(_kind):
        _value=_raw(_kind,_name)
        if type(_value) is FunctionType:
            _CORE_BINDINGS.append((_kind,_name,_value,EmptyComponentBranch(_name,_value)))
            _CORE_CODES.append((_value,_value.__code__))
            _CORE_PROOFS.append((_CORE_BINDINGS[-1][3],_value))
        elif type(_value) is property:
            _CORE_BINDINGS.append((_kind,_name,_value,None))
            _CORE_CODES.extend((f,f.__code__) for f in (_value.fget,_value.fset,_value.fdel) if f is not None)
            _CORE_PROOFS.extend((EmptyComponentBranch(_name,f),f) for f in (_value.fget,_value.fset,_value.fdel) if f is not None)
        elif type(_value) in (staticmethod,classmethod):
            _CORE_BINDINGS.append((_kind,_name,_value,None))
            _CORE_CODES.append((_value.__func__,_value.__func__.__code__))
            _CORE_PROOFS.append((EmptyComponentBranch(_name,_value.__func__),_value.__func__))
_CORE_BINDINGS=tuple(_CORE_BINDINGS)
_CORE_CODES=tuple(_CORE_CODES)
_CORE_PROOFS=tuple(_CORE_PROOFS)
_CORE_KINDS=(core.Battle,core.Unit,core.Skill,core.BattleComponent,core.BattleFieldEffect,core.SummaryDamageRule)
_CORE_NAMES=('Battle','Unit','Skill','BattleComponent','BattleFieldEffect','SummaryDamageRule')


def bindings_match(bindings):
    for owner,name,original,proof in bindings:
        current=vars(owner).get(name) if type(owner) is ModuleType else _raw(owner,name)
        if current is not original or proof is not None and not proof.matches(current):
            return False
    return True


class ScalarQueryProof:
    def __init__(self,checker,bindings):
        self.kernel=checker.kernel
        self.id_independent=False
        for kind in _CORE_KINDS:
            getattr(kind,'__getattribute__')
        self.versions=self.kernel.type_versions(_CORE_KINDS)
        if self.versions is None:
            raise UnsupportedQuery()
        self.bindings=tuple(bindings)
        codes,proofs,dependencies=[],[],[]
        for key,plan in checker.current.items():
            cached=checker.plans.get(key)
            if cached is None or cached[2] is not plan:
                raise UnsupportedQuery()
            codes.extend(cached[1]);proofs.extend(plan.get('proofs',()))
            dependencies.extend(plan.get('dependencies',()))
        self.codes=tuple(dict.fromkeys((*_CORE_CODES,*codes)))
        self.proofs=tuple(proofs)
        self.dependencies=tuple(dependencies)

    def matches(self):
        return (all(vars(core).get(name) is kind for name,kind in zip(_CORE_NAMES,_CORE_KINDS))
            and self.kernel.type_versions_match(_CORE_KINDS,self.versions) and bindings_match(self.bindings)
            and self.kernel.function_codes_match(self.codes)
            and all(proof.matches(function) for proof,function in self.proofs)
            and all(proof.matches(function) for proof,function in _CORE_PROOFS)
            and _dependencies_match(self.dependencies))


def readonly_scalar_proof(battle,bindings):
    from wujiang.platform.ai_prediction_native import load_kernel
    kernel=load_kernel()
    if kernel is None or not bindings_match(_CORE_BINDINGS) or not bindings_match(bindings):
        return None
    checker=ReadonlyQueries(kernel,core)
    try:
        if not checker.check(battle.all_units()):
            return None
        # Geometry/selection may query fields in addition to stat modifiers.
        # Unknown field query overrides remain on the original execution path.
        query_names=[name for name in dir(core.BattleFieldEffect)
                     if name.startswith(('can_','blocks_','adjust_','modify_','reveals_','grants_'))
                     and type(_raw(core.BattleFieldEffect,name)) is FunctionType]
        for effect in battle.field_effects:
            if any(name in vars(effect) or _raw(type(effect),name) is not _raw(core.BattleFieldEffect,name)
                   for name in query_names):
                return None
        return ScalarQueryProof(checker,bindings)
    except (UnsupportedQuery,AttributeError,TypeError,ValueError):
        return None


def checkpoint_scalar(battle,key,compute,qualify):
    session=_session.get() if direct_scoring() else None
    if session is None or os.environ.get('WUJIANG_AI_CONTACT_BASELINE_REUSE','1')=='0':
        return compute()
    from wujiang.tactical.direct_checkpoint import DirectSnapshot
    from wujiang.tactical.rooms.ai_acceleration import _id_state
    state=session.setdefault('contact_baselines',{'values':weakref.WeakKeyDictionary(),'count':0,'disabled':set()})
    if key in state['disabled']:
        return compute()
    for snapshot,values in list(state['values'].items()):
        if key in values and snapshot.battle is battle and snapshot.same():
            value,proof,saved_ids,saved_rng=values[key]
            qualified=proof.matches()
            if qualified and (proof.id_independent or _id_state()==saved_ids) and random.getstate()==saved_rng:
                note('contact_baseline_hits')
                return value
            if not qualified:
                state['disabled'].add(key)
                note('contact_baseline_changed_query')
                return compute()
    ids,rng=_id_state(),random.getstate()
    value=compute()
    snapshot=session.get('last_direct_checkpoint')
    if (state['count']>=64 or ids is None or type(snapshot) is not DirectSnapshot
            or snapshot.battle is not battle or type(value) not in (float,int) or not math.isfinite(value)
            or _id_state()!=ids or random.getstate()!=rng or not snapshot.same()):
        return value
    proof=qualify()
    if proof is None or not proof.matches() or not snapshot.same():
        state['disabled'].add(key)
        note('contact_baseline_unreviewed_query')
        return value
    state['values'].setdefault(snapshot,{})[key]=(value,proof,ids,rng)
    state['count']+=1
    note('contact_baseline_captures')
    return value
