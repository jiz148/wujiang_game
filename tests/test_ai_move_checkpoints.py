"""Bounded equivalence boundaries for ordered moves and owned checkpoints."""
from contextlib import ExitStack
import os
from pathlib import Path
import pickle
import random
import sys
import unittest
from unittest import mock

sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'src'),str(Path(__file__).resolve().parent)]
import test_ai_performance as fixtures
from wujiang.tactical import prediction
from wujiang.tactical.component_providers import readonly_component_fields
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai,ai_acceleration
from wujiang.tactical.rooms.synergy_effects import SynergyStatus


class HiddenChild(core.Skill):
    def __init__(self):
        super().__init__('hidden','hidden','')
        self.child=core.StatusEffect('runtime child','')

    def runtime_children(self):
        return (self.child,)

    def execute(self,battle,actor,payload):
        pass


class PlainSkill(core.Skill):
    def execute(self,battle,actor,payload):
        pass


class UnknownProvider(core.StatusEffect):
    calls=0

    def provided_components(self):
        type(self).calls+=1
        return ()


class CountingState(core.StatusEffect):
    calls=0

    def __getstate__(self):
        type(self).calls+=1
        return dict(vars(self))


class PropertyChildStatus(core.StatusEffect):
    @property
    def child(self):
        raise AssertionError('discovery must not invoke a child descriptor')

    @readonly_component_fields('child')
    def provided_components(self):
        return (self.child,)


class PropertyProviderStatus(core.StatusEffect):
    @property
    def provided_components(self):
        raise AssertionError('discovery must not invoke a provider descriptor')


class StoredCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.DirectAIPerformanceTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.require_native()
        self.battle,self.actor=self.fixture.battle,self.fixture.actor
        self.status=SynergyStatus('role','剑士',2)
        self.actor.add_status(self.status)
        pickle.dumps(self.battle)

    def test_owned_child_restores_identity_rng_ids_and_reuses_full_checkpoint(self):
        from wujiang.tactical.rooms.ai_acceleration import _id_state
        child=self.status.pierce
        before=pickle.dumps(self.battle),random.getstate(),_id_state()
        events=[]
        with prediction.prediction_observer(events.append),ai.ai_enemy_view(self.battle,1):
            for _ in range(3):
                with ai.ai_probe_rollback(self.battle):
                    child.uses_this_turn+=1
                    self.actor.current_hp=.1
                    random.random()
                self.assertEqual(child.uses_this_turn,0)
                self.assertIs(self.status.pierce,child)
        self.assertEqual((pickle.dumps(self.battle),random.getstate(),_id_state()),before)
        self.assertGreaterEqual(events[0]['statistics'].get('direct_checkpoint_reuses',0),2)
        self.assertEqual(events[0]['statistics'].get('direct_checkpoint_fallbacks',0),0)

    def test_nested_distinct_states_restore_outer_then_original_state(self):
        before=pickle.dumps(self.battle)
        with ai.ai_enemy_view(self.battle,1):
            with ai.ai_probe_rollback(self.battle):
                self.status.pierce.uses_this_turn=2
                with ai.ai_probe_rollback(self.battle):
                    self.status.pierce.uses_this_turn=8
                    self.actor.current_hp=.2
                self.assertEqual(self.status.pierce.uses_this_turn,2)
            self.assertEqual(self.status.pierce.uses_this_turn,0)
        self.assertEqual(pickle.dumps(self.battle),before)

    def test_changed_child_and_new_status_are_captured_in_fresh_state(self):
        with ai.ai_enemy_view(self.battle,1):
            with ai.ai_probe_rollback(self.battle):
                pass
            child=PlainSkill('newchild','newchild','').bind(self.actor)
            self.status.pierce=child
            self.actor.add_status(core.StatusEffect('new',''))
            before=pickle.dumps(self.battle)
            with ai.ai_probe_rollback(self.battle):
                child.uses_this_turn=9
                self.actor.statuses.pop()
            self.assertEqual(pickle.dumps(self.battle),before)

    def test_unknown_runtime_children_declines_and_uses_original_restore(self):
        child=HiddenChild().bind(self.actor)
        self.status.pierce=child
        events=[]
        with prediction.prediction_observer(events.append),ai.ai_enemy_view(self.battle,1):
            with ai.ai_probe_rollback(self.battle):
                child.child.description='changed'
            self.assertEqual(child.child.description,'')
        self.assertGreater(events[0]['statistics'].get('direct_checkpoint_fallbacks',0),0)

    def test_provider_code_mutation_rejects_a_previously_retained_checkpoint(self):
        function=SynergyStatus.provided_components
        original=function.__code__
        events=[]
        with prediction.prediction_observer(events.append),ai.ai_enemy_view(self.battle,1):
            with ai.ai_probe_rollback(self.battle):
                pass
            before=prediction._session.get()['statistics'].get('direct_checkpoint_fallbacks',0)
            try:
                function.__code__=(lambda self: ()).__code__
                with ai.ai_probe_rollback(self.battle):
                    self.actor.current_hp=.2
                self.assertGreater(prediction._session.get()['statistics'].get('direct_checkpoint_fallbacks',0),before)
            finally:
                function.__code__=original

    def test_unknown_provider_is_not_executed_by_qualification(self):
        from wujiang.platform.ai_prediction_native import load_kernel
        from wujiang.tactical.owned_checkpoint import stored_runtime_proof
        with ai.ai_enemy_view(self.battle,1):
            self.actor.statuses.append(UnknownProvider('unknown','').bind(self.actor))
            UnknownProvider.calls=0
            self.assertIsNone(stored_runtime_proof(self.battle,load_kernel(),core))
            self.assertEqual(UnknownProvider.calls,0)

    def test_disabled_stored_child_path_preserves_original_behavior(self):
        events=[]
        with mock.patch.dict(os.environ,{'WUJIANG_AI_STORED_CHILD_CHECKPOINTS':'0'}),prediction.prediction_observer(events.append),ai.ai_enemy_view(self.battle,1):
            with ai.ai_probe_rollback(self.battle):
                self.status.pierce.uses_this_turn=7
            self.assertEqual(self.status.pierce.uses_this_turn,0)
        self.assertGreater(events[0]['statistics'].get('direct_checkpoint_fallbacks',0),0)

    def test_missing_native_still_uses_original_restore(self):
        with mock.patch('wujiang.platform.ai_prediction_native.load_kernel',return_value=None),ai.ai_enemy_view(self.battle,1):
            with ai.ai_probe_rollback(self.battle):
                self.status.pierce.uses_this_turn=8
            self.assertEqual(self.status.pierce.uses_this_turn,0)

    def test_unsupported_owned_graph_does_not_disable_existing_native_path(self):
        events=[]
        with prediction.prediction_observer(events.append),ai.ai_enemy_view(self.battle,1):
            self.status.foreign=object()
            with ai.ai_probe_rollback(self.battle):
                self.actor.current_hp=.1
            self.assertFalse(prediction._session.get().get('direct_checkpoint_unsupported',False))
            del self.status.foreign
            self.status.pierce=None
            for _ in range(2):
                with ai.ai_probe_rollback(self.battle):
                    self.actor.current_hp=.2
        self.assertGreater(events[0]['statistics'].get('direct_checkpoint_reuses',0),0)

    def test_unrelated_property_does_not_block_owned_graph_or_get_read(self):
        from wujiang.tactical.heroes.mechanics.hell_rebirth import HellRebirthTrait
        status=HellRebirthTrait('excel_r238').bind(self.actor)
        self.actor.statuses.append(status)
        before=pickle.dumps(self.battle),random.getstate(),ai_acceleration._id_state()
        events=[]
        getter=property(lambda self: (_ for _ in ()).throw(AssertionError('getter read')))
        with mock.patch.object(HellRebirthTrait,'rebirth_enemy_anchors_only',getter),prediction.prediction_observer(events.append),ai.ai_enemy_view(self.battle,1):
            with ai.ai_probe_rollback(self.battle):
                pass
            # The initial admission miss uses original rollback, which may
            # recreate component instances. Retain references after that path.
            status=next(p for p in self.actor.statuses if isinstance(p,HellRebirthTrait))
            synergy=next(p for p in self.actor.statuses if isinstance(p,SynergyStatus))
            for _ in range(3):
                with ai.ai_probe_rollback(self.battle):
                    status.duration=2
                    synergy.pierce.uses_this_turn=4
                    random.random()
        self.assertEqual((pickle.dumps(self.battle),random.getstate(),ai_acceleration._id_state()),before)
        self.assertGreaterEqual(events[0]['statistics'].get('direct_checkpoint_reuses',0),2)
        self.assertEqual(events[0]['statistics'].get('storage_property_admission_misses',0),1)

    def test_property_on_discovered_child_is_rejected_without_getter(self):
        from wujiang.platform.ai_prediction_native import load_kernel
        from wujiang.tactical.owned_checkpoint import StoredRuntimeProof,UnsupportedChildren
        proof=StoredRuntimeProof(load_kernel(),core)
        with self.assertRaises(UnsupportedChildren):
            proof.plan(PropertyChildStatus,False)

    def test_property_replacing_provider_is_rejected_without_getter(self):
        from wujiang.platform.ai_prediction_native import load_kernel
        from wujiang.tactical.owned_checkpoint import StoredRuntimeProof,UnsupportedChildren
        proof=StoredRuntimeProof(load_kernel(),core)
        with self.assertRaises(UnsupportedChildren):
            proof.plan(PropertyProviderStatus,False)

    def test_property_replacing_stored_child_invalidates_retained_checkpoint(self):
        from wujiang.tactical.owned_checkpoint import stored_runtime_proof
        from wujiang.platform.ai_prediction_native import load_kernel
        events=[]
        with prediction.prediction_observer(events.append),ai.ai_enemy_view(self.battle,1):
            with ai.ai_probe_rollback(self.battle):
                pass
            replacement=property(lambda self: (_ for _ in ()).throw(AssertionError('getter read')))
            with mock.patch.object(SynergyStatus,'pierce',replacement,create=True):
                self.assertIsNone(stored_runtime_proof(self.battle,load_kernel(),core))

    def test_unrelated_property_does_not_approve_custom_state_protocol(self):
        from wujiang.tactical.heroes.mechanics.hell_rebirth import HellRebirthTrait
        status=HellRebirthTrait('excel_r238').bind(self.actor)
        self.actor.statuses.append(status)
        with ai.ai_enemy_view(self.battle,1):
            # Prime only the admission hint. A custom state protocol must still
            # be rejected when the complete capture is attempted next.
            from wujiang.tactical.owned_checkpoint import stored_runtime_proof
            from wujiang.platform.ai_prediction_native import load_kernel
            stored_runtime_proof(self.battle,load_kernel(),core)
            with mock.patch.object(HellRebirthTrait,'__getstate__',lambda self: dict(vars(self)),create=True):
                with ai.ai_probe_rollback(self.battle):
                    self.actor.current_hp=.2
                self.assertTrue(prediction._session.get().get('stored_runtime_children_unsupported'))

    def test_new_storage_certificate_only_updates_reviewed_proof_functions(self):
        import hashlib,json
        from wujiang.tactical.owned_checkpoint import StoredRuntimeProof,_storage_kind,stored_runtime_proof
        from wujiang.tactical.direct_checkpoint import DirectSnapshot,direct_checkpoint
        from wujiang.tactical import settlement_reuse
        from wujiang.tactical.prediction_inline import code_hash
        folder=Path(settlement_reuse.__file__).parent
        old=json.loads((folder/'settlement_contracts_20261121.json').read_text(encoding='utf-8'))
        raw=(folder/'settlement_contracts_20261121_storage_budget.json').read_bytes()
        current=json.loads(raw)
        reviewed=(StoredRuntimeProof.plan,StoredRuntimeProof.check,stored_runtime_proof,
                  _storage_kind,DirectSnapshot.__init__,direct_checkpoint.__wrapped__)
        keys={f.__module__+':'+f.__qualname__:code_hash(f.__code__) for f in reviewed}
        # This file remains the immutable storage-proof version even when a
        # later independently reviewed query certificate becomes active.
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'c47d5fce8ac47e878b2576e7941293bc572b49bcc76e5de900850147485da539')
        active=settlement_reuse._contracts()
        self.assertIsNotNone(active)
        self.assertEqual({key for key in old['codes'].keys()|current['codes'].keys()
                          if old['codes'].get(key)!=current['codes'].get(key)},set(keys))
        for key,value in keys.items():
            if key not in {
                'wujiang.tactical.owned_checkpoint:StoredRuntimeProof.plan',
                'wujiang.tactical.owned_checkpoint:StoredRuntimeProof.check',
                'wujiang.tactical.owned_checkpoint:stored_runtime_proof',
            }:
                self.assertIn(value,current['codes'][key])
                self.assertEqual(active[key],current['codes'][key])
        # A later reviewed runtime-child certificate replaces only four live
        # owners. It must not rewrite the immutable historical certificate or
        # silently approve the unrelated changed engine/score code.
        previous=json.loads((folder/'settlement_contracts_20261121_queries_chain2.json').read_text(encoding='utf-8'))
        runtime=(StoredRuntimeProof.__init__,StoredRuntimeProof.plan,StoredRuntimeProof.check,stored_runtime_proof)
        updated={f.__module__+':'+f.__qualname__:code_hash(f.__code__) for f in runtime}
        self.assertEqual({key for key in previous['codes'].keys()|active.keys()
                          if previous['codes'].get(key)!=active.get(key)},set(updated))
        for key,value in updated.items():
            self.assertEqual(active[key],[value])

    def test_low_reuse_property_extension_stops_but_original_native_remains(self):
        from wujiang.tactical.heroes.mechanics.hell_rebirth import HellRebirthTrait
        self.actor.statuses.append(HellRebirthTrait('excel_r238').bind(self.actor))
        before=pickle.dumps(self.battle),random.getstate(),ai_acceleration._id_state()
        events=[]
        with prediction.prediction_observer(events.append),ai.ai_enemy_view(self.battle,1):
            for i in range(9):
                self.actor.current_hp=.4+i*.01
                expected=self.actor.current_hp
                with ai.ai_probe_rollback(self.battle):
                    self.actor.current_hp=.1
                self.assertEqual(self.actor.current_hp,expected)
            session=prediction._session.get()
            self.assertTrue(session['storage_property_budget']['disabled'])
            self.assertLessEqual(session['storage_property_budget']['captures'],2)
            # Removing providers permits the old native path even though the
            # unprofitable extension stays disabled for this decision.
            self.actor.statuses=[p for p in self.actor.statuses if not isinstance(p,(HellRebirthTrait,SynergyStatus))]
            previous=session['statistics'].get('direct_checkpoint_reuses',0)
            for _ in range(3):
                with ai.ai_probe_rollback(self.battle):
                    self.actor.current_hp=.1
            self.assertGreater(session['statistics'].get('direct_checkpoint_reuses',0),previous)
        self.assertEqual((pickle.dumps(self.battle),random.getstate(),ai_acceleration._id_state()),before)


class OrderedMoveTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(prediction.prediction_rules(True))
        self.stack.enter_context(mock.patch.dict(os.environ,{'WUJIANG_AI_EXPECTATION_METHOD':'direct'}))
        self.battle=core.Battle(width=10,height=10)
        self.battle.chess_rng=random.Random(825)
        self.actor=create_hero('bard',1)
        self.actor.skills.clear();self.actor.traits.clear()
        self.battle.add_unit(self.actor,core.Position(2,2))
        for i in range(11):
            unit=create_hero('bard',1 if i%2 else 2)
            unit.skills.clear();unit.traits.clear()
            self.battle.add_unit(unit,core.Position(5+i%4,5+i//4))
        self.action={'type':'move','unit_id':self.actor.unit_id,'preview':{'cells':[
            {'x':2,'y':1},{'x':3,'y':2},{'x':1,'y':2},{'x':2,'y':3},{'x':2,'y':1}]}}
        self.battle.configure_turn_order([unit.unit_id for unit in self.battle.all_units()])
        self.battle.start_battle()
        pickle.dumps(self.battle)

    def run_moves(self,flag,check_state=True):
        before=pickle.dumps(self.battle),random.getstate(),ai_acceleration._id_state()
        with mock.patch.dict(os.environ,{'WUJIANG_AI_MOVE_CANDIDATE_BATCHES':flag}),ai_acceleration.decision_memo_scope(),ai.ai_enemy_view(self.battle,1):
            rows=ai._AI_MOVECANDIDATEBUILDER.build_move_candidates(self.battle,self.actor,self.action,ai.difficulty_profile('standard'))
            values=[(row.payload,float(row.score).hex(),row.summary) for row in rows]
            stats=dict(ai_acceleration._memo.get().statistics)
        if check_state:
            self.assertEqual((pickle.dumps(self.battle),random.getstate(),ai_acceleration._id_state()),before)
        return values,stats

    def test_candidates_order_duplicates_scores_and_state_are_identical(self):
        original,old=self.run_moves('0');actual,new=self.run_moves('1')
        self.assertEqual(actual,original)
        self.assertGreater(len(actual),3)
        self.assertLess(new['snapshots'],old['snapshots'])
        self.assertLessEqual(new['snapshots'],2)

    def test_replaced_scorer_keeps_its_original_cache_and_callback_order(self):
        calls=[]
        def custom(battle,actor,destination,role,profile):
            calls.append((destination.x,destination.y))
            return float(len(calls))
        with mock.patch.object(ai,'score_move_destination',ai_acceleration.cached_move_score(custom)):
            calls.clear();original,_=self.run_moves('0');expected_calls=list(calls)
            calls.clear();actual,stats=self.run_moves('1')
        self.assertEqual(actual,original);self.assertEqual(calls,expected_calls)
        self.assertNotIn('move_candidate_batch_pure',stats)

    def test_exceptions_reset_the_batch_scope(self):
        with mock.patch.object(ai,'payload_is_legal',side_effect=RuntimeError('expected')):
            with self.assertRaisesRegex(RuntimeError,'expected'):
                self.run_moves('1')
        self.assertFalse(ai_acceleration._move_batch_active.get())

    def test_custom_state_hook_is_not_invoked_by_added_boundary(self):
        self.actor.add_status(CountingState('state hook',''))
        CountingState.calls=0;original,_=self.run_moves('0');expected_calls=CountingState.calls
        CountingState.calls=0;actual,stats=self.run_moves('1')
        self.assertEqual(actual,original)
        self.assertEqual(CountingState.calls,expected_calls)
        self.assertNotIn('move_candidate_batch_pure',stats)

    def test_legacy_keeps_original_per_cell_path(self):
        from wujiang.platform.id_sequence import isolated_ids
        with prediction.prediction_rules(False):
            with isolated_ids():
                original,old=self.run_moves('0',check_state=False)
                old_ids=ai_acceleration._id_state()
            with isolated_ids():
                actual,new=self.run_moves('1',check_state=False)
                new_ids=ai_acceleration._id_state()
        self.assertEqual(actual,original)
        self.assertEqual(new['snapshots'],old['snapshots'])
        self.assertEqual(new_ids,old_ids)


if __name__=='__main__':unittest.main()
