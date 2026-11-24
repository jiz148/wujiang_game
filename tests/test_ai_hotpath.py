"""Small equivalence boundaries for qualified queries and contact baselines."""
from pathlib import Path
from contextlib import contextmanager
import math
import os
import pickle
import random
import sys
import unittest
from unittest import mock

sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'src'),str(Path(__file__).resolve().parent)]
import test_ai_stat_queries as fixtures
from wujiang.tactical import prediction
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.ai_heuristics import attack_window_predicate,has_attack_window
from wujiang.tactical.heroes.mechanics.hell_rebirth import HellRebirthTrait
from wujiang.tactical.heroes.mechanics.red_lotus import RedLotusDestroyedHeroesTrait
from wujiang.tactical.heroes.mechanics.winged_leopard import WingedLeopardLeapSkill
from wujiang.tactical.query_purity import position_queries_readonly,readonly_query_methods
from wujiang.tactical.rooms import ai,ai_acceleration
from wujiang.tactical.rooms.equipment_effects import EquipmentStatus
from wujiang.tactical.rooms.synergy_effects import SynergyStatus,SynergyTurretLine
from wujiang.tactical.stat_queries import stat_dependencies


@readonly_query_methods('basic_attack_origins')
class RemoteOrigin(core.Trait):
    def basic_attack_origins(self,battle,actor,payload=None):
        return [actor.position.offset(3,0)]


class PositionRange(core.StatusEffect):
    @stat_dependencies('owner',owner_fields=('position',),query_only=True)
    def modify_stat(self,name,value):
        return value+(2 if self.owner.position.x>=4 else 0) if name=='attack_range' else value


class RangeField(core.BattleFieldEffect):
    def __init__(self):
        super().__init__('position range')
    def adjust_unit_targeting_range(self,battle,unit,value):
        return value+2 if unit.position.x>=4 else value


@contextmanager
def changed_code(function,code):
    original=function.__code__
    try:
        function.__code__=code
        yield
    finally:
        function.__code__=original


class HotpathOptimizationTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.DirectStatQueryTests();self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.battle,self.actor,self.enemy=self.fixture.battle,self.fixture.actor,self.fixture.enemy
        self.leap=WingedLeopardLeapSkill().bind(self.actor)
        self.actor.skills.append(self.leap)
        self.fixture.stack.enter_context(mock.patch.dict(os.environ,{
            'WUJIANG_AI_CONTACT_BASELINE_REUSE':'1','WUJIANG_AI_ATTACK_WINDOW_PREFILTER':'1'}))

    def ready(self):
        self.actor.stat('attack')

    def contact(self):
        return self.leap.ai_contact_value(self.battle,self.actor,ai,allow_leap=False)

    def original_contact(self):
        with mock.patch.dict(os.environ,{'WUJIANG_AI_CONTACT_BASELINE_REUSE':'0'}):
            return self.contact()

    def stats(self):
        return prediction._session.get()['statistics']

    def test_actual_hell_getter_is_certified_without_evaluating_it(self):
        self.enemy.traits.append(HellRebirthTrait('excel_r238').bind(self.enemy))
        with ai.ai_enemy_view(self.battle,1):
            self.ready()
            self.assertTrue(position_queries_readonly(self.battle.all_units()))

    def test_changed_certified_getter_code_rejects_cached_type_proof(self):
        self.enemy.traits.append(HellRebirthTrait('excel_r238').bind(self.enemy))
        getter=HellRebirthTrait.rebirth_enemy_anchors_only.fget
        with ai.ai_enemy_view(self.battle,1):
            self.ready();self.assertTrue(position_queries_readonly(self.battle.all_units()))
            with changed_code(getter,(lambda self: False).__code__):
                self.assertFalse(position_queries_readonly(self.battle.all_units()))

    def test_replaced_world_count_dependency_is_rejected_without_calling_it(self):
        self.enemy.traits.append(RedLotusDestroyedHeroesTrait().bind(self.enemy))
        calls=[]
        with ai.ai_enemy_view(self.battle,1):
            self.ready();self.assertTrue(position_queries_readonly(self.battle.all_units()))
            def changed(battle):
                calls.append(1);return 0
            with mock.patch.object(core.Battle,'destroyed_hero_count',changed):
                self.assertFalse(position_queries_readonly(self.battle.all_units()))
            self.assertFalse(calls)

    def test_changed_world_count_code_rejects_cached_dependency(self):
        self.enemy.traits.append(RedLotusDestroyedHeroesTrait().bind(self.enemy))
        function=core.Battle.destroyed_hero_count
        with ai.ai_enemy_view(self.battle,1):
            self.ready();self.assertTrue(position_queries_readonly(self.battle.all_units()))
            with changed_code(function,(lambda self: 0).__code__):
                self.assertFalse(position_queries_readonly(self.battle.all_units()))

    def test_plain_turret_summon_can_use_readonly_query_path(self):
        self.enemy.is_summon=True
        self.enemy.traits.append(SynergyTurretLine().bind(self.enemy))
        with ai.ai_enemy_view(self.battle,1):
            self.ready();self.assertTrue(position_queries_readonly(self.battle.all_units()))

    def test_destroyed_body_unknown_descriptor_is_not_evaluated(self):
        calls=[]
        class Historical(core.Unit):
            def build_skills(self):
                return []
            def build_traits(self):
                return []
            @property
            def alive(self):
                calls.append(1);return False
        with ai.ai_enemy_view(self.battle,1):
            self.ready()
            body=object.__new__(Historical)
            self.battle.destroyed_units.append(body)
            self.assertFalse(position_queries_readonly(self.battle.all_units()))
            self.assertFalse(calls)
            self.battle.destroyed_units.remove(body)

    def test_instance_range_override_is_not_certified(self):
        with ai.ai_enemy_view(self.battle,1):
            self.ready();self.actor.targeting_range=lambda: 3
            self.assertFalse(position_queries_readonly(self.battle.all_units()))

    def test_custom_unit_setter_does_not_qualify_without_executing_it(self):
        calls=[]
        class Setter(type(self.actor)):
            def __setattr__(self,name,value):
                calls.append(name)
                super().__setattr__(name,value)
        with ai.ai_enemy_view(self.battle,1):
            self.ready()
            other=object.__new__(Setter)
            object.__setattr__(other,'__dict__',dict(vars(self.actor)))
            self.battle.units[self.actor.unit_id]=other
            self.assertFalse(position_queries_readonly(self.battle.all_units()))
            self.assertFalse(calls)

    def test_contact_reuses_exact_scalar_without_state_rng_or_id_change(self):
        before=pickle.dumps(self.battle),random.getstate(),ai_acceleration._id_state()
        events=[]
        with prediction.prediction_observer(events.append),ai.ai_enemy_view(self.battle,1):
            first=self.contact();second=self.contact()
            self.assertEqual(first,second);self.assertEqual(second,self.original_contact())
            self.assertGreater(self.stats().get('contact_baseline_hits',0),0)
        self.assertEqual((pickle.dumps(self.battle),random.getstate(),ai_acceleration._id_state()),before)

    def test_hp_and_shield_change_does_not_reuse_old_baseline(self):
        with ai.ai_enemy_view(self.battle,1):
            self.contact();self.contact()
            hits=self.stats().get('contact_baseline_hits',0)
            self.enemy.current_hp=.2;self.enemy.shields=1
            value=self.contact()
            self.assertEqual(self.stats().get('contact_baseline_hits',0),hits)
            self.assertEqual(value,self.original_contact())

    def test_position_change_uses_original_value(self):
        with ai.ai_enemy_view(self.battle,1):
            self.contact();self.contact()
            self.actor.position=core.Position(8,8)
            self.assertEqual(self.contact(),self.original_contact())

    def test_unknown_core_legality_replacement_bypasses_cache(self):
        with ai.ai_enemy_view(self.battle,1):
            self.contact();self.contact()
            hits=self.stats().get('contact_baseline_hits',0)
            with mock.patch.object(core.Battle,'attack_target_allowed',lambda *a,**k:(False,'')):
                self.assertEqual(self.contact(),self.original_contact())
            self.assertEqual(self.stats().get('contact_baseline_hits',0),hits)

    def test_changed_helper_code_does_not_reuse_approved_value(self):
        from wujiang.tactical.heroes import ai_heuristics
        function=ai_heuristics.has_attack_window
        with ai.ai_enemy_view(self.battle,1):
            self.contact();self.contact()
            hits=self.stats().get('contact_baseline_hits',0)
            with changed_code(function,(lambda battle,source,target,origins:False).__code__):
                self.assertEqual(self.contact(),self.original_contact())
            self.assertEqual(self.stats().get('contact_baseline_hits',0),hits)

    def test_unknown_field_query_override_is_not_cached(self):
        self.battle.field_effects.append(RangeField())
        with ai.ai_enemy_view(self.battle,1):
            self.assertEqual(self.contact(),self.original_contact())
            self.assertEqual(self.contact(),self.original_contact())
            self.assertEqual(self.stats().get('contact_baseline_hits',0),0)

    def test_random_state_invalidates_but_allocator_does_not_affect_contact(self):
        rng=random.getstate()
        try:
            with ai.ai_enemy_view(self.battle,1):
                self.contact();self.contact()
                hits=self.stats().get('contact_baseline_hits',0)
                random.random()
                self.assertEqual(self.contact(),self.original_contact())
                self.assertEqual(self.stats().get('contact_baseline_hits',0),hits)
                core.StatusEffect('external id allocation','')
                ids=ai_acceleration._id_state()
                self.assertEqual(self.contact(),self.original_contact())
                self.assertGreater(self.stats().get('contact_baseline_hits',0),hits)
                self.assertEqual(ai_acceleration._id_state(),ids)
        finally:
            random.setstate(rng)

    def test_changed_core_defaults_invalidate_scalar_without_code_change(self):
        function=core.Battle.attack_target_allowed
        original=function.__kwdefaults__
        with ai.ai_enemy_view(self.battle,1):
            self.contact();self.contact()
            hits=self.stats().get('contact_baseline_hits',0)
            try:
                function.__kwdefaults__={**original,'ignore_stealth':True}
                self.assertEqual(self.contact(),self.original_contact())
                self.assertEqual(self.stats().get('contact_baseline_hits',0),hits)
            finally:
                function.__kwdefaults__=original

    def test_limited_battle_use_skill_keeps_original_contact_queries(self):
        self.leap.max_uses_per_battle=1
        with ai.ai_enemy_view(self.battle,1):
            self.contact();self.contact()
            self.assertEqual(self.stats().get('contact_baseline_hits',0),0)

    def test_missing_native_and_disabled_option_keep_original_value(self):
        with mock.patch('wujiang.platform.ai_prediction_native.load_kernel',return_value=None),ai.ai_enemy_view(self.battle,1):
            self.assertEqual(self.contact(),self.original_contact())
            self.assertEqual(self.stats().get('contact_baseline_hits',0),0)

    def test_legacy_does_not_enable_new_baseline_cache(self):
        with prediction.prediction_rules(False),ai.ai_enemy_view(self.battle,1):
            self.assertEqual(self.contact(),self.original_contact())

    def test_cache_retention_is_bounded_across_distinct_hp_states(self):
        with ai.ai_enemy_view(self.battle,1):
            for i in range(70):
                self.enemy.current_hp=.1+i*.005
                self.assertTrue(math.isfinite(self.contact()))
            self.assertLessEqual(prediction._session.get()['contact_baselines']['count'],64)

    def check_windows(self,origins):
        predicate=attack_window_predicate(self.battle,self.actor,origins)
        for target in (self.enemy,):
            self.assertEqual(predicate(target),has_attack_window(self.battle,self.actor,target,origins))

    def test_range_prefilter_matches_original_with_equipment_and_synergy(self):
        self.actor.base_stats.attack_range=1
        self.actor.add_status(EquipmentStatus('以太魔眼','',''))
        self.actor.add_status(SynergyStatus('role','剑士',2))
        origins=[core.Position(x,y) for y in range(8) for x in range(8)]
        with ai.ai_enemy_view(self.battle,1):
            self.ready();self.check_windows(origins)
            self.assertGreater(self.stats().get('attack_window_origins_eliminated',0),0)

    def test_multi_cell_target_retains_edge_hits(self):
        self.enemy.set_footprint_offsets([(0,0),(1,0),(0,1),(1,1)])
        origins=[core.Position(x,y) for y in range(7) for x in range(7)]
        with ai.ai_enemy_view(self.battle,1):
            self.ready();self.check_windows(origins)

    def test_large_actor_keeps_original_origin_checks(self):
        self.actor.set_footprint_offsets([(0,0),(1,0)])
        with ai.ai_enemy_view(self.battle,1):
            self.ready();self.check_windows([core.Position(1,2),core.Position(2,2)])
            self.assertEqual(self.stats().get('attack_window_origins_eliminated',0),0)

    def test_custom_attack_origins_keep_remote_attack_window(self):
        self.actor.traits.append(RemoteOrigin('remote','').bind(self.actor))
        with ai.ai_enemy_view(self.battle,1):
            self.ready();self.check_windows([core.Position(0,2),core.Position(2,2)])
            self.assertEqual(self.stats().get('attack_window_origins_eliminated',0),0)

    def test_position_dependent_range_and_field_keep_original_checks(self):
        self.actor.add_status(PositionRange('position range',''))
        self.battle.field_effects.append(RangeField())
        with ai.ai_enemy_view(self.battle,1):
            self.ready();self.check_windows([core.Position(0,2),core.Position(4,2),core.Position(6,2)])
            self.assertEqual(self.stats().get('attack_window_origins_eliminated',0),0)

    def test_stat_position_declaration_requires_boolean(self):
        with self.assertRaises(TypeError):
            stat_dependencies(position_independent='yes')


if __name__=='__main__':
    unittest.main()
