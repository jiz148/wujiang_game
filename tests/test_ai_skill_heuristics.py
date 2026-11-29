"""Bounded behavior checks for authorized skill-value simplification."""
from contextlib import ExitStack
import math
import os
from pathlib import Path
import pickle
import random
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from wujiang.tactical import prediction
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.common import StealthSkill
from wujiang.tactical.heroes.asura import AsuraSkillDamageImmunityTrait
from wujiang.tactical.heroes.mechanics.mountain_god import MountainGodCounterStatus, UnlimitedManaTemporaryStatus
from wujiang.tactical.heroes.mechanics.nian import NianNoHealStatus
from wujiang.tactical.heroes.mechanics.vain_shadow import VainGiantShadowStatus
from wujiang.tactical.heroes.mechanics.rainbow_mirror import FriendlyMirrorStatus
from wujiang.tactical.heroes.mechanics.winged_leopard import WingedLeopardMoveResetTrait
from wujiang.tactical.heroes.mechanics.winged_leopard import EagleEyeStatus
from wujiang.tactical.rooms import ai, ai_acceleration


class Capability(core.Skill):
    def execute(self, battle, actor, payload):
        raise AssertionError('A capability estimate must not execute future skills')


class RejectStatuses(core.Trait):
    def accepts_status(self, status):
        return False


class HeuristicBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(mock.patch.dict(os.environ, {
            'WUJIANG_AI_EXPECTATION_METHOD':'direct', 'WUJIANG_AI_DYNAMIC_COMPONENTS':'1',
            'WUJIANG_AI_PROJECTION_QUERIES':'1'}))
        self.stack.enter_context(prediction.prediction_rules(True))

    def fixture(self, code):
        self.battle=core.Battle(width=14,height=14)
        self.battle.chess_rng=random.Random(184)
        self.actor=create_hero(code,1)
        self.actor.traits=[trait for trait in self.actor.traits if isinstance(trait,WingedLeopardMoveResetTrait)]
        self.enemy=create_hero('bard',2)
        self.enemy.skills.clear();self.enemy.traits.clear()
        for unit in (self.actor,self.enemy):
            unit.max_health=unit.current_hp=10
            unit.base_stats.attack=3;unit.base_stats.defense=1
            unit.base_stats.attack_range=4;unit.base_stats.mana=8
            unit.current_mana=8
        self.battle.add_unit(self.actor,core.Position(2,2))
        self.battle.add_unit(self.enemy,core.Position(5,2))
        self.battle.configure_turn_order([self.actor.unit_id,self.enemy.unit_id])
        self.battle.start_battle()
        self.profile=ai.difficulty_profile('standard')
        pickle.dumps(self.battle)

    def capability(self, unit, code, *, timing='active', mana_cost=0):
        skill=Capability(code,code,'',timing=timing,mana_cost=mana_cost).bind(unit)
        unit.skills.append(skill)
        return skill

    def payload(self, code, target=None):
        skill=self.actor.get_skill(code)
        result={'type':'skill','unit_id':self.actor.unit_id,'skill_code':code}
        if target is not None:result['target_unit_id']=target.unit_id
        if code=='nian_jade_flash':
            cells=next(cells for cells in skill.patterns(self.battle,self.actor)
                       if self.enemy in self.battle.effect_units_at_cells(cells))
            result['cells']=[p.to_dict() for p in cells]
        return result

    def state(self):
        return pickle.dumps(self.battle),random.getstate(),ai_acceleration._id_state()

    def score(self, code, target=None, payload=None):
        payload=payload or self.payload(code,target)
        action={'kind':'skill','code':code,'timing':self.actor.get_skill(code).timing}
        before=self.state()
        with ai_acceleration.decision_memo_scope(),ai.ai_enemy_view(self.battle,1):
            score=ai.score_skill_payload(self.battle,self.actor,action,payload,self.profile,instant_only=False)
        self.assertEqual(self.state(),before)
        self.assertTrue(math.isfinite(score))
        return score

    def test_immune_target_has_no_fake_skill_damage_or_hit_bonus(self):
        self.fixture('elite_soldier')
        self.enemy.traits.append(AsuraSkillDamageImmunityTrait().bind(self.enemy))
        skill = self.actor.get_skill('machine_gun')
        cells = next(pattern for pattern in skill.patterns(self.battle, self.actor)
                     if self.enemy.position in pattern)
        payload = {'type': 'skill', 'unit_id': self.actor.unit_id,
                   'skill_code': skill.code, 'cells': [cell.to_dict() for cell in cells]}
        impact = ai.probe_skill_damage_impact(
            self.battle, self.actor, skill, payload, self.enemy,
            self.actor.stat('attack'), cells=cells, ignore_shield=False,
            half_ignore_shield=False)
        self.assertEqual(impact.damage, 0)
        self.assertFalse(impact.changed_target)
        self.assertEqual(ai.skill_damage_score(
            self.battle, self.actor, skill, payload, self.profile), 0)

    def test_vain_blocks_basic_attacker_but_does_not_buff_enemy_caster(self):
        self.fixture('excel_r326')
        self.assertGreater(self.score('vain_giant_shadow',self.enemy),0)
        self.capability(self.enemy,'missile');self.capability(self.enemy,'machine_gun')
        self.assertLess(self.score('vain_giant_shadow',self.enemy),0)

    def test_vain_does_not_treat_healing_as_attack_scaled_damage(self):
        self.fixture('excel_r326')
        basic=self.score('vain_giant_shadow',self.enemy)
        self.capability(self.enemy,'heal')
        self.assertEqual(self.score('vain_giant_shadow',self.enemy),basic)

    def test_vain_recognizes_new_object_owned_damage_and_fixed_damage(self):
        self.fixture('excel_r326')
        from wujiang.tactical.heroes.black_flame_dragon import BlackFlameBombSkill, TotalExterminationSkill
        self.enemy.skills=[BlackFlameBombSkill().bind(self.enemy),TotalExterminationSkill().bind(self.enemy)]
        self.assertLess(self.score('vain_giant_shadow',self.enemy),0)
        for skill in self.enemy.skills:skill.ai_heuristic_attack_scale=0
        self.assertGreater(self.score('vain_giant_shadow',self.enemy),0)

    def test_vain_can_help_an_allied_caster_and_penalizes_allied_basic_lock(self):
        self.fixture('excel_r326')
        ally=create_hero('bard',1);ally.skills.clear();ally.traits.clear()
        self.battle.add_unit(ally,core.Position(5,5))
        self.assertLess(self.score('vain_giant_shadow',ally),0)
        self.capability(ally,'missile');self.capability(ally,'machine_gun')
        self.assertGreater(self.score('vain_giant_shadow',ally),0)

    def test_vain_immunity_and_marginal_refresh(self):
        self.fixture('excel_r326')
        base=self.score('vain_giant_shadow',self.enemy)
        self.enemy.magic_immunity=True
        self.assertLess(self.score('vain_giant_shadow',self.enemy),0)
        self.enemy.magic_immunity=False
        status=VainGiantShadowStatus();self.enemy.add_status(status)
        self.assertLess(self.score('vain_giant_shadow',self.enemy),0)
        status.duration=2
        self.assertGreater(self.score('vain_giant_shadow',self.enemy),0)
        self.assertLess(self.score('vain_giant_shadow',self.enemy),base)

    def test_vain_piercing_shield_and_infinite_resource_do_not_corrupt_state(self):
        self.fixture('excel_r326')
        self.enemy.temporary_shields=1
        self.enemy.current_mana=math.inf
        self.assertGreater(self.score('vain_giant_shadow',self.enemy),0)
        self.assertEqual(self.enemy.temporary_shields,1)

    def test_jade_values_healing_capacity_without_executing_heals(self):
        self.fixture('excel_r059')
        self.enemy.current_hp=5
        self.assertLess(self.score('nian_jade_flash'),0)
        self.capability(self.enemy,'heal')
        self.assertGreater(self.score('nian_jade_flash'),0)

    def test_jade_recognizes_new_object_owned_team_healing(self):
        self.fixture('excel_r059');self.enemy.current_hp=5
        from wujiang.tactical.heroes.flame_emissary import TeamHealSkill
        self.enemy.skills=[TeamHealSkill().bind(self.enemy)]
        self.assertGreater(self.score('nian_jade_flash'),0)

    def test_jade_does_not_count_unaffordable_recovery_without_regeneration(self):
        self.fixture('excel_r059');self.enemy.current_hp=5;self.enemy.current_mana=0
        self.capability(self.enemy,'heal',mana_cost=2)
        self.assertLess(self.score('nian_jade_flash'),0)
        self.enemy.current_mana=2
        self.assertGreater(self.score('nian_jade_flash'),0)

    def test_roar_values_damage_and_actual_new_protection_without_future_search(self):
        self.fixture('excel_r059')
        base=self.score('nian_roar',self.enemy)
        self.assertGreater(base,0)
        ally=create_hero('bard',1);ally.traits.clear();ally.skills.clear()
        self.battle.add_unit(ally,core.Position(5,3))
        protected=self.score('nian_roar',self.enemy)
        self.assertGreater(protected,base)
        from wujiang.tactical.heroes.mechanics.nian import NianRoarStatus
        self.enemy.add_status(NianRoarStatus(self.actor.unit_id,self.actor.name))
        self.assertLess(self.score('nian_roar',self.enemy),protected)

    def test_roar_respects_immunity_and_preserves_source_restriction(self):
        self.fixture('excel_r059');self.enemy.magic_immunity=True
        self.assertLess(self.score('nian_roar',self.enemy),0)
        from wujiang.tactical.heroes.mechanics.nian import NianRoarStatus
        status=NianRoarStatus(self.actor.unit_id,self.actor.name).bind(self.enemy)
        other=create_hero('bard',1)
        for target,cancelled in ((self.actor,False),(other,True)):
            ctx=core.DamageContext(source=self.enemy,target=target,attack_power=2,is_skill=True,action_name='roar')
            status.on_before_damage(self.battle,ctx)
            self.assertEqual(ctx.cancelled,cancelled)

    def rescue_ally(self):
        ally=create_hero('bard',1);ally.skills.clear();ally.traits.clear()
        ally.max_health=10;ally.current_hp=.5
        ally.base_stats.attack=2;ally.base_stats.defense=1;ally.base_stats.attack_range=4
        self.battle.add_unit(ally,core.Position(5,3))
        return ally

    def test_rainbow_values_real_rescue_and_rejects_paid_noop_or_moved_ally(self):
        self.fixture('excel_r127');ally=self.rescue_ally()
        payload=self.payload('rainbow_mirror',ally)|{'x':1,'y':1}
        self.assertGreater(self.score('rainbow_mirror',payload=payload),0)
        ally.position=core.Position(1,1)
        self.assertLess(self.score('rainbow_mirror',payload=payload),0)
        ally.position=core.Position(5,3);ally.moved_this_turn=True
        self.assertLess(self.score('rainbow_mirror',payload=payload),0)

    def test_displacement_shortlist_keeps_profitable_target_after_first_64(self):
        self.fixture('excel_r127')
        for i in range(12):
            ally=create_hero('bard',1);ally.skills.clear();ally.traits.clear()
            self.battle.add_unit(ally,core.Position(8+i%4,6+i//4))
        rescued=self.rescue_ally()
        action=next(a for a in self.battle.action_snapshot_for(self.actor)['actions'] if a.get('code')=='rainbow_mirror')
        generated=ai.skill_payloads_for_action(self.battle,self.actor,action)
        self.assertGreater(len(generated),64)
        self.assertGreaterEqual(min(i for i,p in enumerate(generated) if p.get('target_unit_id')==rescued.unit_id),64)
        from wujiang.tactical.heroes.mechanics.rainbow_mirror import RainbowMirrorSkill
        before=self.state()
        original=RainbowMirrorSkill.execute
        with mock.patch.object(RainbowMirrorSkill,'execute',autospec=True,side_effect=original) as execute:
            with ai_acceleration.decision_memo_scope(),ai.ai_enemy_view(self.battle,1):
                rows=ai.build_skill_candidates(self.battle,self.actor,action,self.profile,instant_only=False)
                self.assertLessEqual(execute.call_count,24)
                self.assertTrue(any(r.payload.get('target_unit_id')==rescued.unit_id and r.score>0 for r in rows),
                    (rescued.unit_id,[(r.payload.get('target_unit_id'),r.score) for r in rows]))
        self.assertEqual(self.state(),before)

    def test_fantasy_values_enemy_hit_and_rejects_immunity_illegal_path_and_ally_death(self):
        self.fixture('excel_r127')
        payload=self.payload('fantasy_move',self.enemy)|{'x':9,'y':2}
        self.assertGreater(self.score('fantasy_move',payload=payload),0)
        self.enemy.magic_immunity=True
        self.assertLess(self.score('fantasy_move',payload=payload),0)
        self.enemy.magic_immunity=False
        self.assertLess(self.score('fantasy_move',payload=payload|{'x':6}),0)
        ally=self.rescue_ally();ally.current_hp=.25
        self.assertLess(self.score('fantasy_move',payload=self.payload('fantasy_move',ally)|{'x':9,'y':3}),0)

    def test_neighboring_scores_do_not_reenter_global_position_or_risk_search(self):
        forbidden=AssertionError('Global position/future threat replay')
        for hero,code in (('excel_r059','nian_roar'),('excel_r127','rainbow_mirror'),('excel_r127','fantasy_move')):
            with self.subTest(skill=code),ExitStack() as stack:
                self.fixture(hero)
                if code=='rainbow_mirror':
                    ally=self.rescue_ally();payload=self.payload(code,ally)|{'x':1,'y':1}
                elif code=='fantasy_move':payload=self.payload(code,self.enemy)|{'x':9,'y':2}
                else:payload=self.payload(code,self.enemy)
                for name in ('r13_effect_score','reviewed_r17_effect_score','r19_incoming_position_risk'):
                    stack.enter_context(mock.patch.object(ai,name,side_effect=forbidden))
                self.score(code,payload=payload)

    def test_jade_natural_recovery_and_full_health_speculation_are_bounded(self):
        self.fixture('excel_r059')
        self.enemy.traits=[core.Trait('自然回血','').bind(self.enemy)]
        self.enemy.current_hp=5
        injured=self.score('nian_jade_flash')
        self.assertGreater(injured,0)
        self.enemy.current_hp=self.enemy.max_health
        self.assertLess(self.score('nian_jade_flash'),injured)

    def test_jade_rejects_existing_lock_and_immunity(self):
        self.fixture('excel_r059')
        self.enemy.current_hp=5;self.capability(self.enemy,'heal')
        self.enemy.magic_immunity=True
        self.assertLess(self.score('nian_jade_flash'),0)
        self.enemy.magic_immunity=False
        self.enemy.add_status(NianNoHealStatus(self.battle.turn_number-1))
        self.assertLess(self.score('nian_jade_flash'),0)

    def test_jade_penalizes_friendly_healer(self):
        self.fixture('excel_r059')
        self.enemy.current_hp=5;self.capability(self.enemy,'heal')
        base=self.score('nian_jade_flash')
        cells=self.actor.get_skill('nian_jade_flash').chosen_cells(self.battle,self.actor,self.payload('nian_jade_flash'))
        cell=next(p for p in cells if not self.battle.units_at(p))
        ally=create_hero('bard',1);ally.skills.clear();ally.traits.clear()
        ally.current_hp=max(.25,ally.max_health/2)
        self.battle.add_unit(ally,cell);self.capability(ally,'heal')
        self.assertLess(self.score('nian_jade_flash'),base)

    def test_mirror_needs_reachable_high_attack_offense(self):
        self.fixture('excel_r127')
        self.assertGreater(self.score('friendly_mirror'),0)
        self.enemy.base_stats.attack=2
        self.assertLess(self.score('friendly_mirror'),0)
        self.enemy.base_stats.attack=3;self.enemy.cannot_attack=True
        self.assertLess(self.score('friendly_mirror'),0)
        self.capability(self.enemy,'heal')
        self.assertLess(self.score('friendly_mirror'),0)

    def test_mirror_recognizes_uncatalogued_and_fixed_damage_capabilities(self):
        self.fixture('excel_r127');self.enemy.cannot_attack=True
        skill=self.capability(self.enemy,'new_fixed_damage')
        skill.ai_heuristic_attack_scale=0
        skill.ai_heuristic_damage=True
        self.assertGreater(self.score('friendly_mirror'),0)

    def test_mirror_ignores_distant_immobile_high_attack_enemy(self):
        self.fixture('excel_r127')
        self.enemy.position=core.Position(13,13)
        self.enemy.cannot_move=True
        self.assertLess(self.score('friendly_mirror'),0)

    def test_mirror_does_not_value_currently_sealed_offense(self):
        self.fixture('excel_r127')
        self.capability(self.enemy,'missile')
        self.enemy.add_status(EagleEyeStatus())
        self.assertLess(self.score('friendly_mirror'),0)

    def test_mirror_ignores_high_attack_enemy_sealed_behind_walls(self):
        self.fixture('excel_r127')
        self.enemy.position=core.Position(10,2)
        self.enemy.base_stats.attack_range=1
        self.battle.blocked_cells.update((x,y) for x in (9,11) for y in (1,2,3))
        self.battle.blocked_cells.update((10,y) for y in (1,3))
        self.assertLess(self.score('friendly_mirror'),0)

    def test_mirror_repeated_or_rejected_status_has_no_value(self):
        self.fixture('excel_r127')
        self.actor.add_status(FriendlyMirrorStatus())
        self.assertLess(self.score('friendly_mirror'),0)
        self.actor.statuses.clear()
        self.actor.traits=[RejectStatuses('reject','').bind(self.actor)]
        self.assertLess(self.score('friendly_mirror'),0)

    def test_mirror_actual_threshold_and_field_exception_are_unchanged(self):
        self.fixture('excel_r127')
        status=FriendlyMirrorStatus().bind(self.actor)
        for power,field,cancelled in ((2,False,False),(3,False,True),(9,True,False)):
            ctx=core.DamageContext(source=self.enemy,target=self.actor,attack_power=99,
                is_skill=True,action_name='threshold',from_field_effect=field,declared_source_attack=power)
            status.on_before_damage(self.battle,ctx)
            self.assertEqual(ctx.cancelled,cancelled)

    def test_muro_uses_actual_resource_need_and_rejects_repeat(self):
        self.fixture('excel_r035')
        self.actor.current_mana=0
        self.assertGreater(self.score('mountain_god_muro'),0)
        self.actor.base_stats.mana=100;self.actor.current_mana=100
        self.assertLess(self.score('mountain_god_muro'),0)
        self.actor.add_status(UnlimitedManaTemporaryStatus())
        self.assertLess(self.score('mountain_god_muro'),0)

    def test_muro_does_not_spend_ultimate_without_nearby_opposition(self):
        self.fixture('excel_r035');self.actor.current_mana=0
        self.enemy.position=core.Position(13,13)
        self.actor.cannot_move=True
        self.assertLess(self.score('mountain_god_muro'),0)

    def test_muro_honors_status_rejection(self):
        self.fixture('excel_r035');self.actor.current_mana=0
        self.actor.traits=[RejectStatuses('reject','').bind(self.actor)]
        self.assertLess(self.score('mountain_god_muro'),0)

    def test_escape_prioritizes_real_emergency_healing(self):
        self.fixture('excel_r035');self.actor.current_hp=2
        self.assertGreater(self.score('mountain_escape'),0)
        self.actor.current_hp=10;self.enemy.base_stats.attack=1
        self.assertLess(self.score('mountain_escape'),0)

    def test_awaken_requires_counters_and_useful_spent_ultimate(self):
        self.fixture('excel_r035');self.actor.current_hp=2;self.actor.current_mana=0
        self.assertLess(self.score('mountain_awakening'),0)
        for _ in range(8):self.actor.add_status(MountainGodCounterStatus())
        self.assertLess(self.score('mountain_awakening'),0)
        self.actor.get_skill('mountain_escape').uses_this_battle=1
        self.assertGreater(self.score('mountain_awakening'),0)

    def test_insight_requires_a_relevant_reaction_and_action_window(self):
        self.fixture('excel_r028')
        self.assertLess(self.score('kings_insight'),0)
        skill=self.capability(self.enemy,'dodge',timing='instant')
        self.assertLess(self.score('kings_insight'),0)
        skill.timing='passive'
        self.assertGreater(self.score('kings_insight'),0)
        self.actor.skills=[self.actor.get_skill('kings_insight')]
        self.actor.attacks_used=self.actor.attack_actions_per_turn()
        self.assertLess(self.score('kings_insight'),0)

    def test_insight_cooldown_cost_and_existing_weather(self):
        self.fixture('excel_r028')
        skill=self.capability(self.enemy,'dodge',timing='passive',mana_cost=1)
        skill.cooldown_remaining=1
        self.assertLess(self.score('kings_insight'),0)
        skill.cooldown_remaining=0;self.enemy.current_mana=0
        self.assertLess(self.score('kings_insight'),0)
        self.enemy.current_mana=5
        self.assertGreater(self.score('kings_insight'),0)
        from wujiang.tactical.heroes.mechanics.inner_dimension import KingsInsightField
        self.battle.add_field_effect(KingsInsightField(1))
        self.assertLess(self.score('kings_insight'),0)

    def test_insight_unrelated_infinite_mana_does_not_hide_capped_recovery(self):
        self.fixture('excel_r028');self.actor.current_mana=0
        self.capability(self.enemy,'dodge',timing='passive')
        base=self.score('kings_insight')
        ally=create_hero('bard',1);ally.traits.clear();ally.skills.clear();ally.current_mana=math.inf
        self.battle.add_unit(ally,core.Position(10,10))
        self.assertEqual(self.score('kings_insight'),base)

    def test_insight_penalizes_friendly_non_exempt_reaction(self):
        self.fixture('excel_r028')
        self.capability(self.enemy,'dodge',timing='passive')
        base=self.score('kings_insight')
        ally=create_hero('bard',1);ally.traits.clear();ally.skills.clear()
        self.battle.add_unit(ally,core.Position(5,3));self.capability(ally,'dodge',timing='passive')
        self.assertLess(self.score('kings_insight'),base)

    def test_hidden_enemy_is_absent_from_new_heuristics(self):
        for code,skill_code in (('excel_r028','kings_insight'),('excel_r127','friendly_mirror')):
            with self.subTest(code=code):
                self.fixture(code);self.capability(self.enemy,'dodge',timing='passive')
                StealthSkill().apply_to_self(self.battle,self.enemy)
                self.assertLess(self.score(skill_code),0)

    def test_leap_values_reset_after_ordinary_move_is_spent(self):
        self.fixture('excel_r264')
        self.actor.base_stats.attack_range=1;self.enemy.base_stats.attack_range=1
        self.enemy.position=core.Position(10,2)
        self.actor.normal_move_actions_used=self.actor.normal_move_actions_per_turn()
        self.actor.normal_move_steps_used=self.actor.normal_move_distance();self.actor.move_used=True
        payload=self.payload('fly_leap')|{'x':5,'y':2}
        self.assertGreater(self.score('fly_leap',payload=payload),0)

    def test_leap_rejects_no_opportunity_and_illegal_landing(self):
        self.fixture('excel_r264')
        self.enemy.banished=True
        self.assertLess(self.score('fly_leap',payload=self.payload('fly_leap')|{'x':5,'y':2}),0)
        self.assertLess(self.score('fly_leap',payload=self.payload('fly_leap')|{'x':7,'y':2}),0)

    def test_jade_candidate_ranking_does_not_repeat_impact_replay(self):
        self.fixture('excel_r059');self.enemy.current_hp=5;self.capability(self.enemy,'heal')
        action=next(row for row in self.battle.action_snapshot_for(self.actor)['actions']
                    if row.get('code')=='nian_jade_flash')
        before=self.state()
        with mock.patch.object(ai,'skill_payload_has_effective_enemy_impact',
                               side_effect=AssertionError('duplicate impact replay')):
            with ai_acceleration.decision_memo_scope(),ai.ai_enemy_view(self.battle,1):
                rows=ai.build_skill_candidates(self.battle,self.actor,action,self.profile,instant_only=False)
        self.assertTrue(rows);self.assertTrue(all(row.score>0 for row in rows))
        self.assertEqual(self.state(),before)

    def test_real_candidate_routes_keep_profitable_legal_actions(self):
        plans=(('excel_r326','vain_giant_shadow'),('excel_r059','nian_jade_flash'),
               ('excel_r127','friendly_mirror'),('excel_r035','mountain_god_muro'),
               ('excel_r035','mountain_escape'),('excel_r035','mountain_awakening'),
               ('excel_r028','kings_insight'),('excel_r264','fly_leap'))
        for hero,code in plans:
            with self.subTest(skill=code):
                self.fixture(hero)
                if code=='nian_jade_flash':self.enemy.current_hp=5;self.capability(self.enemy,'heal')
                if code=='kings_insight':self.capability(self.enemy,'dodge',timing='passive')
                if code.startswith('mountain_'):
                    self.actor.current_mana=0;self.actor.current_hp=2
                    if code=='mountain_awakening':
                        for _ in range(8):self.actor.add_status(MountainGodCounterStatus())
                        self.actor.get_skill('mountain_escape').uses_this_battle=1
                if code=='fly_leap':
                    self.actor.base_stats.attack_range=1;self.enemy.base_stats.attack_range=1
                    self.enemy.position=core.Position(10,2)
                    self.actor.normal_move_actions_used=self.actor.normal_move_actions_per_turn()
                    self.actor.move_used=True
                action=next(row for row in self.battle.action_snapshot_for(self.actor)['actions'] if row.get('code')==code)
                before=self.state()
                with ai_acceleration.decision_memo_scope(),ai.ai_enemy_view(self.battle,1):
                    rows=ai.build_skill_candidates(self.battle,self.actor,action,self.profile,instant_only=False)
                    self.assertTrue(any(row.score>0 for row in rows),code)
                    self.assertTrue(all(ai.payload_is_legal(self.battle,row.payload) for row in rows))
                self.assertEqual(self.state(),before)

    def test_new_scores_do_not_call_old_nested_searches(self):
        plans=(('excel_r326','vain_giant_shadow'),('excel_r059','nian_jade_flash'),
               ('excel_r127','friendly_mirror'),('excel_r035','mountain_god_muro'),
               ('excel_r035','mountain_escape'),('excel_r035','mountain_awakening'),
               ('excel_r028','kings_insight'),('excel_r264','fly_leap'))
        forbidden=AssertionError('Nested future action search')
        for hero,code in plans:
            with self.subTest(skill=code),ExitStack() as stack:
                self.fixture(hero);self.actor.current_mana=0;self.actor.current_hp=2
                self.capability(self.enemy,'heal');self.capability(self.enemy,'dodge',timing='passive')
                if code=='mountain_awakening':
                    for _ in range(8):self.actor.add_status(MountainGodCounterStatus())
                    self.actor.get_skill('mountain_escape').uses_this_battle=1
                for name in ('r21_unit_action_opportunities','r13_recovery_value','r12_costly_window',
                             'r19_incoming_position_risk','r19_attack_window_value','r21_attack_value'):
                    stack.enter_context(mock.patch.object(ai,name,side_effect=forbidden))
                stack.enter_context(mock.patch.object(core.Battle,'available_reaction_options',side_effect=forbidden))
                payload=self.payload(code,self.enemy if code=='vain_giant_shadow' else None)
                if code=='fly_leap':payload|={'x':2,'y':5}
                self.score(code,payload=payload)


if __name__=='__main__':
    unittest.main()
