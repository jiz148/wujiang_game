"""Steel Drill Rat strategies on formal thirty-unit boards."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SpeedAndDamageWitness(core.Trait):
    def __init__(self):
        super().__init__('受体速度与伤后触发见证')
        self.received = []

    def modify_stat(self, stat_name, value):
        return value + 3 if stat_name == 'speed' else value

    def on_after_damage(self, battle, ctx):
        if ctx.target is self.owner and ctx.actual_damage > 0:
            self.received.append(ctx.actual_damage)


class DrillStrategyAudit(MirrorCommonAudit):
    def recipient_trait_resumes_after_real_chain(self):
        rat, target, helper = (create_hero(code, side) for code, side in
                               (('excel_r043', 1), ('elite_soldier', 2), ('element_hunter', 2)))
        board = self.make_board([(rat, 4, 5), (target, 5, 5), (helper, 7, 5)], (rat, target, helper))
        self.assertEqual((rat.level, rat.attribute, rat.race, rat.role), (4, '土', '兽人', '勇者'))
        self.assertEqual([rat.stat(name) for name in ('attack', 'defense', 'speed', 'attack_range', 'mana')],
                         [3, 3, 4, 1, 4])
        self.assertEqual(set(rat.skill_map()), {'protection', 'fly_leap', 'pierce', 'drill_underground'})
        self.assertEqual([type(trait).__name__ for trait in rat.traits], ['RatChainTrait'])
        rat.cannot_move, rat.current_mana = True, 0
        target.max_health = target.current_hp = 5
        target.base_stats.defense, target.current_mana, helper.current_mana = 0, 0, 1
        target_speed, helper_speed = target.stat('speed'), helper.stat('speed')
        target.traits.append(SpeedAndDamageWitness().bind(target))
        helper.traits.append(SpeedAndDamageWitness().bind(helper))
        self.assertEqual((target.stat('speed'), helper.stat('speed')), (target_speed + 3, helper_speed + 3))
        manual = dict(type='attack', unit_id=rat.unit_id, target_unit_id=target.unit_id)
        self.save_board(board, rat, '近敌自身有速度见证，范内队友可实际支付光墙。钢钻甲只能普攻或交班')

        def declare(world, action, *, expected_suppression=True):
            world.perform_action(action)
            victim, warder = (world.get_unit(unit.unit_id) for unit in (target, helper))
            self.assertIsNotNone(world.pending_chain)
            self.assertEqual(world.pending_chain.current_unit_id(), warder.unit_id)
            self.assertEqual(victim.innate_traits_suppressed(), expected_suppression)
            self.assertFalse(warder.innate_traits_suppressed())
            self.assertEqual((victim.stat('speed'), warder.stat('speed')),
                             (target_speed if expected_suppression else target_speed + 3, helper_speed + 3))
            return victim, warder

        victim, warder = declare(board, manual)
        ward_action = dict(type='chain_react', unit_id=warder.unit_id, action_code='light_wall',
                           target_unit_ids=[victim.unit_id])
        self.play(board, ward_action)
        self.assertEqual((victim.current_hp, warder.current_mana, warder.get_skill('light_wall').uses_this_battle),
                         (5, 0, 1))
        self.assertFalse(victim.innate_traits_suppressed())

        ordinary = self.restore()
        ordinary.get_unit(rat.unit_id).traits.clear()
        declare(ordinary, manual, expected_suppression=False)
        self.settle(ordinary)

        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        self.assertEqual({field: chosen.get(field) for field in manual}, manual)
        actual = len(standard.all_units())
        start_wall, start_cpu = perf_counter(), process_time()
        victim, _ = declare(standard, chosen)
        self.settle(standard)
        elapsed = ((perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000)
        self.assertFalse(victim.innate_traits_suppressed())
        self.assertEqual(victim.stat('speed'), target_speed + 3)
        witness = next(trait for trait in victim.traits if isinstance(trait, SpeedAndDamageWitness))
        self.assertGreater(witness.received[0], 0)
        self.assertAlmostEqual(witness.received[0], 5 - victim.current_hp, places=4)
        atomic_json(Path('outcome.json'), dict(manual=manual, manual_ally_reaction=ward_action,
                    manually_protected_hp=5, standard=chosen, standard_hp=victim.current_hp,
                    after_damage=witness.received, before_chain_speed=target_speed + 3,
                    during_chain_speed=target_speed, after_chain_speed=victim.stat('speed')))
        atomic_json(Path('trigger.json'), dict(verified_components=['RatChainTrait'], requested_units=30,
                    actual_units=actual, seed=self.audit_spec['seed'], action=chosen,
                    samples_wall_cpu_ms=[elapsed], selection='钢钻甲正式普攻，受体仅连锁期失去自身特性，伤后触发恢复'))

    def burrow_saves_a_pinned_rat_from_a_real_attack(self):
        rat, threat = (create_hero(code, side) for code, side in (('excel_r043', 1), ('bard', 2)))
        threat.base_stats.attack, threat.base_stats.attack_range = 8, 9
        board = self.make_board([(rat, 4, 5), (threat, 7, 5)], (rat, threat))
        rat.cannot_move, rat.current_hp, rat.current_mana = True, 0.25, 2
        rat.get_skill('fly_leap').uses_this_turn = 1
        self.assertFalse(board.action_snapshot_for(rat)['can_move'])
        self.assertFalse(rat.get_skill('fly_leap').can_use(board, rat)[0])
        self.assertNotIn(threat.unit_id, board.basic_attack_target_ids_for_payload(rat))
        manual = self.skill(rat, 'drill_underground')
        attack = dict(type='attack', unit_id=threat.unit_id, target_unit_id=rat.unit_id)
        self.save_board(board, rat, '钢钻甲定身且已使用本轮飞跃。九格远程重攻可覆盖轮末落点，真实钻地可保命')

        def opposing_attack(world):
            source = world.get_unit(rat.unit_id)
            world.perform_action(dict(type='end_turn', unit_id=rat.unit_id))
            if world.pending_damage_choice is not None:
                self.assertIn('9,5', world.pending_damage_choice['options'])
                world.perform_action(dict(type='damage_choice', unit_id=rat.unit_id, target_unit_id='9,5'))
                self.assertEqual(source.position, core.Position(9, 5))
            self.assertEqual(world.current_turn_unit().unit_id, threat.unit_id)
            self.play(world, attack)
            return (source.alive, source.current_hp)

        skipped = self.restore()
        self.assertEqual(opposing_attack(skipped), (False, 0))
        self.play(board, manual)
        self.assertEqual((rat.current_mana, rat.get_skill('drill_underground').uses_this_battle), (1, 1))
        self.assertEqual(opposing_attack(board), (True, 0.25))

        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=chosen, skipped_destroyed=True))
        self.assertEqual(chosen.get('skill_code'), 'drill_underground')
        self.play(standard, chosen)
        survivor = standard.get_unit(rat.unit_id)
        self.assertTrue(survivor.physical_immunity and survivor.magic_immunity)
        self.assertEqual(opposing_attack(standard), (True, 0.25))
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=chosen, skipped_destroyed=True,
                    standard_result=dict(hp=survivor.current_hp, mana=survivor.current_mana,
                                         position=survivor.position.to_dict())))
