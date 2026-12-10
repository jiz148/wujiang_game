"""R202 signed tactical choices for the triple strike, protection and resource play."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json

Position = core.Position


class StarRobinChoices(MirrorCommonAudit):
    def board(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.chess_rng = random.Random(seed)
        battle.fast_ai_simulation = False
        battle.record_live_visual_events = False
        for unit, x, y in pieces:
            battle.add_unit(unit, Position(x, y))
        for index in range(30 - len(battle.all_units())):
            battle.add_unit(create_hero('bard', 1), Position(1 + index % 13, 12 + index // 13))
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        self.assertEqual(len(battle.all_units()), 30)
        return battle

    @staticmethod
    def choose(battle):
        result, _ = ai.choose_turn_bundle_action(battle, battle.current_turn_bundle_units(), 'standard')
        return result

    @staticmethod
    def strike(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def square(actor, anchor):
        return dict(type='attack', unit_id=actor.unit_id, cells=[anchor.to_dict()])

    def star(self, actor, anchor):
        return self.skill(actor, 'star_judgement', cells=[anchor.to_dict()])

    @staticmethod
    def guard(actor):
        return dict(type='chain_react', unit_id=actor.unit_id, action_code='protection',
                    target_unit_ids=[actor.unit_id])

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def stars_choose_two_real_triple_kills_without_allied_damage(self):
        owner, shielded, durable, ally, reserve = (create_hero(code, side) for code, side in (
            ('excel_r202', 1), ('bard', 2), ('bard', 2), ('bard', 1), ('bard', 2)))
        board = self.board([(owner, 5, 5), (shielded, 7, 6), (durable, 8, 6), (ally, 7, 4), (reserve, 13, 9)],
                           (owner, shielded, durable, ally, reserve))
        owner.current_mana = 0
        for unit in (shielded, durable, ally, reserve):
            unit.current_mana, unit.base_stats.defense = 0, 2
        shielded.current_hp, shielded.max_health, shielded.shields = 2, 2, 1
        durable.current_hp = durable.max_health = 3
        ally.current_hp = ally.max_health = 6
        defense = owner.stat('defense')
        safe_anchor, harmful_anchor = Position(6, 5), Position(6, 4)
        code = 'star_judgement'
        hand, dangerous = (self.star(owner, cell) for cell in (safe_anchor, harmful_anchor))
        ordinary = self.square(owner, safe_anchor)
        self.assertCountEqual(board.build_queued_action(ordinary).target_unit_ids, [shielded.unit_id, durable.unit_id])
        self.save_board(board, owner, '相同两敌两种3×3都可三段击破，但上方格还会打到友军。普通方阵只结算一次。')

        def settle(world, action):
            source, friendly = world.get_unit(owner.unit_id), world.get_unit(ally.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, code))
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (shielded, durable)))
            self.assertEqual((source.get_skill(code).uses_this_battle, source.attacks_used, source.stat('defense')),
                             (1, 0, defense + 2))
            return dict(defeated=[shielded.unit_id, durable.unit_id], ally_hp=friendly.current_hp,
                        defense=source.stat('defense'), counted_basic_attacks=source.attacks_used)

        expected = settle(board, hand)
        mistaken = settle(self.restore(), dangerous)
        single = self.restore()
        self.play(single, ordinary)
        self.assertEqual((single.get_unit(shielded.unit_id).current_hp, single.get_unit(shielded.unit_id).total_shields(),
                          single.get_unit(durable.unit_id).current_hp), (2, 0, 2))
        trial = self.restore()
        picked = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, harmful=dangerous, harmful_result=mistaken,
                      single=ordinary, standard=picked)
        actual = settle(trial, picked)
        self.assertEqual((expected['ally_hp'], mistaken['ally_hp']), (6, 3))
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, harmful=dangerous, harmful_result=mistaken,
                      single=ordinary, standard=picked, standard_result=actual)

    def protection_saves_the_robin_and_restores_a_real_second_star(self):
        owner, enemy = create_hero('excel_r202', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (enemy, 8, 5)], (owner, enemy))
        enemy.current_hp = enemy.max_health = 4
        enemy.base_stats.defense, enemy.base_stats.attack, enemy.current_mana = 4, 8, 0
        code = 'star_judgement'
        master = self.star(owner, Position(6, 5))
        self.play(board, master)
        self.assertEqual((enemy.current_hp, owner.get_skill(code).uses_this_battle), (3.25, 1))
        self.assertFalse(owner.get_skill(code).can_use(board, owner)[0])
        self.advance(board, enemy)
        owner.current_hp, owner.current_mana = 0.25, 1
        incoming = self.strike(enemy, owner)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertEqual(owner.get_skill('protection').chain_speed, 2)
        self.save_board(board, owner, '已经实际施放过制裁。真实致命普攻连锁中，挡伤可救命并恢复第二次制裁。')

        doomed = self.restore()
        self.settle(doomed)
        self.assertNotIn(owner.unit_id, doomed.units)

        generic = self.restore()
        victim = generic.get_unit(owner.unit_id)
        victim.shields = 1
        self.settle(generic)
        self.assertEqual((victim.current_hp, victim.total_shields(), victim.get_skill(code).uses_this_battle),
                         (0.25, 0, 1))

        hit = self.restore()
        victim = hit.get_unit(owner.unit_id)
        victim.current_hp = victim.max_health = 2
        self.settle(hit)
        self.assertEqual((victim.current_hp, victim.get_skill(code).uses_this_battle), (1, 0))

        def finish(world, action):
            source, attacker = world.get_unit(owner.unit_id), world.get_unit(enemy.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('action_code')),
                             ('chain_react', source.unit_id, 'protection'))
            wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields(),
                              source.get_skill(code).uses_this_battle), (0.25, 0, 1, 0))
            self.advance(world, source)
            self.assertEqual(source.total_shields(), 0)
            self.assertTrue(source.get_skill(code).can_use(world, source, master)[0])
            before_recast = attacker.current_hp
            self.play(world, master)
            self.assertEqual((before_recast - attacker.current_hp, source.get_skill(code).uses_this_battle), (0.75, 1))
            return dict(survived=True, next_star_enemy_hp=attacker.current_hp, shield_expired=True), elapsed

        hand = self.guard(owner)
        expected, _ = finish(board, hand)
        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        options = trial.reaction_snapshot_for(source)['actions']
        picked = ai.choose_chain_reaction(trial, source, options, 'standard')
        self.evidence(incoming=incoming, manual=hand, manual_result=expected, standard=picked,
                      skip_died=True, normal_shield_did_not_reset=True, true_loss_did_reset=True)
        self.assertIsNotNone(picked)
        actual, elapsed = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(incoming=incoming, manual=hand, manual_result=expected, standard=picked,
                      standard_result=actual, skip_died=True, normal_shield_did_not_reset=True, true_loss_did_reset=True)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=picked, samples_wall_cpu_ms=[elapsed],
                    verified_components=['StarJudgementResetTrait'], selection='真实保护抵消致命普攻并重置制裁'))

    def normal_square_prefers_two_actual_lifesteal_hits(self):
        owner, first, second, lone, ally = (create_hero(code, side) for code, side in (
            ('excel_r202', 1), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.board([(owner, 5, 5), (first, 7, 5), (second, 8, 6), (lone, 3, 4), (ally, 6, 5)],
                           (owner, first, second, lone, ally))
        owner.current_mana = 0
        for unit in (first, second, lone, ally):
            unit.current_hp = unit.max_health = 4
            unit.current_mana, unit.base_stats.defense = 0, 4
        near_corner, far_corner = Position(6, 5), Position(3, 3)
        self.play(board, self.star(owner, far_corner))
        self.assertEqual(lone.current_hp, 3.25)
        owner.current_hp = 0.25
        self.assertFalse(owner.get_skill('star_judgement').can_use(board, owner)[0])
        hand, limited = self.square(owner, near_corner), self.square(owner, far_corner)
        self.save_board(board, owner, '制裁已实用。0.25血罗宾的普通方阵可选两名敌军或一名敌军；两次真实伤害回0.5血。')

        def finish(world, action):
            source, helper = world.get_unit(owner.unit_id), world.get_unit(ally.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id')), ('attack', source.unit_id))
            declaration = world.build_queued_action(action)
            start_wall, start_cpu = perf_counter(), process_time()
            self.play(world, action)
            elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
            self.assertEqual((source.attacks_used, helper.current_hp), (1, 4))
            return dict(targets=sorted(declaration.target_unit_ids), self_hp=source.current_hp,
                        enemy_hp=[world.get_unit(unit.unit_id).current_hp for unit in (first, second, lone)]), elapsed

        expected, _ = finish(board, hand)
        foil, _ = finish(self.restore(), limited)
        self.assertEqual((expected['self_hp'], foil['self_hp']), (0.75, 0.5))
        self.assertEqual(expected['enemy_hp'], [3.75, 3.75, 3.25])
        trial = self.restore()
        reports = []
        with prediction_observer(reports.append):
            picked = self.choose(trial)
        row = [item for report in reports for item in report['candidates'] if item['actor'] == owner.unit_id][-1]
        count = sum(option['payload']['type'] == 'attack' for option in row['actions'])
        self.assertGreater(count, 1)
        self.evidence(manual=hand, manual_result=expected, one_target=limited, one_target_result=foil, standard=picked)
        actual, elapsed = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, one_target=limited, one_target_result=foil,
                      standard=picked, standard_result=actual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=count, choice=picked, samples_wall_cpu_ms=[elapsed],
                    verified_components=['StarSquareAttackTrait', 'AttackLifeStealTrait'],
                    selection='正式多受体普攻与分别发生的两次吸血'))

    def large_drain_uses_the_extra_range_and_funds_a_real_defense(self):
        owner, funded, screened, distant = (create_hero(code, side) for code, side in (
            ('excel_r202', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 5, 5), (funded, 1, 5), (screened, 5, 1), (distant, 0, 5)],
                           (owner, funded, screened, distant))
        owner.current_mana, owner.current_hp = 0, 0.25
        funded.current_mana, funded.base_stats.attack, funded.base_stats.attack_range = 2, 8, 4
        screened.current_mana, screened.shields, distant.current_mana = 3, 1, 3
        code = 'large_mana_drain'
        skill = owner.get_skill(code)
        self.assertEqual((owner.targeting_range(), skill.direct_unit_target_range(board, owner)), (3, 4))
        self.assertFalse(board.basic_attack_preview_for_payload(owner)['target_unit_ids'])
        hand, blocked, prohibited = (self.skill(owner, code, target_unit_id=unit.unit_id)
                                     for unit in (funded, screened, distant))
        with self.assertRaises(core.ActionError):
            board.perform_action(prohibited)
        self.save_board(board, owner, '普通范外第四格的持魔敌将即将来袭，另一个第四格目标有盾。吸到的一魔可真实支付保护。')

        def finish(world, action):
            source, foe = world.get_unit(owner.unit_id), world.get_unit(funded.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code'),
                              action.get('target_unit_id')), ('skill', source.unit_id, code, foe.unit_id))
            self.play(world, action)
            self.assertEqual((source.current_mana, foe.current_mana, source.get_skill(code).uses_this_turn), (1, 1, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(blocked)
            self.assertEqual(world.get_unit(screened.unit_id).total_shields(), 1)
            self.advance(world, foe)
            world.perform_action(self.strike(foe, source))
            self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
            self.play(world, self.guard(source))
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 0, 1))
            self.advance(world, source)
            before = foe.current_mana
            self.play(world, hand)
            self.assertEqual((source.current_mana, before - foe.current_mana), (1, 1))
            return dict(target=foe.unit_id, transfer=1, survived=True, used_real_protection=True, reused_next_turn=True)

        expected = finish(board, hand)
        wrong = self.restore()
        self.play(wrong, blocked)
        source, foe = wrong.get_unit(owner.unit_id), wrong.get_unit(funded.unit_id)
        self.assertEqual((source.current_mana, wrong.get_unit(screened.unit_id).current_mana,
                          wrong.get_unit(screened.unit_id).total_shields()), (0, 3, 0))
        self.advance(wrong, foe)
        self.play(wrong, self.strike(foe, source))
        self.assertNotIn(owner.unit_id, wrong.units)
        trial = self.restore()
        picked = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, shielded_failure=blocked, standard=picked)
        actual = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, shielded_failure=blocked,
                      standard=picked, standard_result=actual)
