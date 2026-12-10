"""R212 real release and exact-thirty Standard paid skill decisions."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_ed_choices import EdChoices
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class HondaReleasedAI(EdChoices):
    def release(self, board, owner, *, hp=2):
        owner.current_hp, owner.max_health, owner.current_mana = hp, 4, 0
        self.play(board, self.skill(owner, 'honda_limit_release', x=5, y=5))
        self.assertEqual((board.unit_cells(owner), owner.has_flying, owner.current_mana, owner.max_mana()),
                         ([Position(5, 5)], False, 5, 5))
        self.assertEqual(owner.get_skill('honda_limit_release').uses_this_battle, 1)

    def trigger(self, code, choice, candidates, elapsed, description):
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=30, seed=self.audit_spec['seed'], candidates=candidates,
            choice=choice, samples_wall_cpu_ms=[elapsed], verified_components=[code], selection=description,
        ))

    def standard_full(self, world, owner):
        self.assertFalse(world.fast_ai_simulation)
        self.assertEqual(len(world.all_units()), 30)
        rng = random.getstate(), world.chess_rng.getstate()
        reports = []
        with prediction_observer(reports.append):
            wall, cpu = perf_counter(), process_time()
            choice, selected = ai.choose_turn_bundle_action(world, list(world.current_turn_bundle_units()), 'standard')
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((random.getstate(), world.chess_rng.getstate()), rng)
        self.assertIs(selected, owner)
        candidates = [row['actions'] for report in reports for row in report['candidates']
                      if row['actor'] == owner.unit_id]
        return choice, candidates[-1] if candidates else [], elapsed

    def standard_paid_protection_saves_two_real_ranged_hits_only_after_release(self):
        owner, foe, reserve = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 5, 5), (foe, 9, 5), (reserve, 13, 6)], (owner, foe, reserve))
        self.release(board, owner, hp=0.25)
        foe.base_attack_actions_per_turn = 2
        foe.base_stats.attack, foe.base_stats.attack_range, foe.current_mana = 8, 4, 0
        self.advance(board, foe)
        incoming = self.strike(foe, owner)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertEqual({option.action_code for option in board.pending_chain.options_by_unit[owner.unit_id]},
                         {'protection'})
        hand = dict(type='chain_react', unit_id=owner.unit_id, action_code='protection',
                    target_unit_ids=[owner.unit_id])
        self.save_board(board, owner, '30单位完整标准。真实解除限制后，本多0.25血受4格致命远射；仅新学收费保护可保本轮两击。')
        doomed = self.restore()
        self.settle(doomed)
        self.assertNotIn(owner.unit_id, doomed.units)

        def finish(world, reply):
            actor, enemy = (world.get_unit(unit.unit_id) for unit in (owner, foe))
            self.assertIsNotNone(reply)
            self.assertEqual(reply['action_code'], 'protection')
            self.play(world, reply)
            self.assertEqual((actor.current_hp, actor.current_mana, actor.total_shields()), (0.25, 4, 1))
            self.play(world, self.strike(enemy, actor))
            self.assertEqual((actor.current_hp, actor.current_mana, actor.total_shields()), (0.25, 4, 0))
            return dict(hp=0.25, mana_paid=1, two_actual_hits_survived=True)

        expected = finish(board, hand)
        trial = self.restore()
        actor = trial.get_unit(owner.unit_id)
        self.assertFalse(trial.fast_ai_simulation)
        self.assertEqual(len(trial.all_units()), 30)
        options = trial.reaction_snapshot_for(actor)['actions']
        wall, cpu = perf_counter(), process_time()
        reply = ai.choose_chain_reaction(trial, actor, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(manual=hand, manual_result=expected, standard=reply, skip_dies=True)
        actual = finish(trial, reply)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=reply, standard_result=actual, skip_dies=True)
        self.trigger('protection', reply, len(options), elapsed, '完整标准使用变身所得保护，花1魔生还两次真实远射')

    def victim(self, unit, *, immune=True):
        unit.current_mana, unit.current_hp, unit.max_health = 0, 0.25, 4
        unit.base_stats.defense, unit.physical_immunity = 5, immune

    def finish_area(self, board, owner, opponents, safe, choice, code, points):
        source = board.get_unit(owner.unit_id)
        self.assertIsNotNone(choice)
        self.assertEqual((choice.get('type'), choice.get('unit_id'), choice.get('skill_code')),
                         ('skill', owner.unit_id, code))
        self.assertCountEqual(board.build_queued_action(choice).target_unit_ids,
                              [unit.unit_id for unit in opponents])
        self.play(board, choice)
        self.assertTrue(all(unit.unit_id not in board.units for unit in opponents))
        self.assertTrue(all(board.get_unit(unit.unit_id).current_hp == 0.25 for unit in safe))
        self.assertEqual((source.current_mana, source.attacks_used, source.get_skill(code).uses_this_turn),
                         (points, 0, 1))
        return dict(kills=len(opponents), ally_witnesses_survived=len(safe), mana_remaining=points, spent_attacks=0)

    def standard_large_pierce_kills_old_near_and_third_cell_while_spared_allies_block_breath(self):
        owner = create_hero('excel_r212', 1)
        front, back, reserve = [create_hero('bard', 2) for _ in range(3)]
        upper, lower = [create_hero('bard', 1) for _ in range(2)]
        board = self.board([(owner, 4, 4), (front, 6, 5), (back, 8, 5), (reserve, 14, 7),
                            (upper, 7, 4), (lower, 7, 6)], (owner, front, back, reserve, upper, lower))
        self.release(board, owner)
        owner.cannot_move = True
        for target in (front, back):
            self.victim(target)
        for target in (upper, lower):
            self.victim(target, immune=False)
        hand = self.skill(owner, 'large_pierce', cells=[dict(x=x, y=5) for x in (6, 7, 8)])
        bad = self.skill(owner, 'large_dragon_breath', cells=[dict(x=x, y=y) for x in (6, 7, 8) for y in (4, 5, 6)])
        self.save_board(board, owner, '30单位，实变身后直线三格穿刺同击两名物免敌人。龙吸打到同二敌的合法面积必误伤友军。')

        ordinary = self.restore()
        self.play(ordinary, self.strike(owner, front))
        self.assertEqual(ordinary.get_unit(front.unit_id).current_hp, 0.25)
        collateral = self.restore()
        self.play(collateral, bad)
        self.assertTrue(all(unit.unit_id not in collateral.units for unit in (front, back, upper, lower)))

        result = self.finish_area(board, owner, (front, back), (upper, lower), hand, 'large_pierce', 3.5)
        world = self.restore()
        choice, candidates, elapsed = self.standard_full(world, world.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_result=result, standard=choice, ordered=candidates,
                      breath_control_killed_both_allies=True, basic_physically_immune=True)
        actual = self.finish_area(world, owner, (front, back), (upper, lower), choice, 'large_pierce', 3.5)
        self.assertEqual(actual, result)
        self.evidence(manual=hand, manual_result=result, standard=choice, standard_result=actual,
                      ordered=candidates, breath_control_killed_both_allies=True, basic_physically_immune=True)
        self.trigger('large_pierce', choice, len(candidates), elapsed, '完整标准穿刺（大）实杀近端和第三格，两名友军不受伤')

    def standard_large_dragon_breath_kills_three_off_line_targets_in_real_three_by_three(self):
        owner = create_hero('excel_r212', 1)
        upper, lower, inner, reserve = [create_hero('bard', 2) for _ in range(4)]
        ally = create_hero('bard', 1)
        board = self.board([(owner, 4, 4), (upper, 8, 4), (lower, 8, 6), (inner, 6, 6),
                            (reserve, 14, 8), (ally, 9, 4)], (owner, upper, lower, inner, reserve, ally))
        self.release(board, owner)
        owner.cannot_move = True
        for target in (upper, lower, inner):
            self.victim(target)
        self.victim(ally, immune=False)
        hand = self.skill(owner, 'large_dragon_breath',
                          cells=[dict(x=x, y=y) for x in (6, 7, 8) for y in (4, 5, 6)])
        short = self.skill(owner, 'large_pierce', cells=[dict(x=6, y=6), dict(x=7, y=5), dict(x=8, y=4)])
        self.save_board(board, owner, '30单位，实变身后用3×3龙吸一次实杀三个不共线的物免敌军，方阵外友军生还。')
        foil = self.restore()
        self.play(foil, short)
        self.assertTrue(all(unit.unit_id not in foil.units for unit in (upper, inner)))
        self.assertEqual(foil.get_unit(lower.unit_id).current_hp, 0.25)

        expected = self.finish_area(board, owner, (upper, lower, inner), (ally,), hand, 'large_dragon_breath', 3)
        world = self.restore()
        choice, candidates, elapsed = self.standard_full(world, world.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_result=expected, standard=choice, ordered=candidates, pierce_control_kills=2)
        actual = self.finish_area(world, owner, (upper, lower, inner), (ally,), choice, 'large_dragon_breath', 3)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=choice, standard_result=actual,
                      ordered=candidates, pierce_control_kills=2)
        self.trigger('large_dragon_breath', choice, len(candidates), elapsed, '完整标准龙吸（大）实杀三个不共线的敌军')

    def surviving_rescue_changes_breath_position_score_without_changing_settlement(self):
        from unittest.mock import patch

        from wujiang.tactical.heroes.f_warrior import FLargeDragonBreathSkill

        owner = create_hero('excel_r212', 1)
        left_rescue, right_rescue = (create_hero('excel_r074', 2) for _ in range(2))
        left_hurt, right_hurt = (create_hero('bard', 2) for _ in range(2))
        gina = create_hero('excel_r295', 2)
        board = self.board([(owner, 4, 4), (left_rescue, 3, 5), (right_rescue, 7, 5),
                            (left_hurt, 2, 4), (right_hurt, 8, 6), (gina, 13, 2)],
                           (owner, right_rescue, left_rescue, left_hurt, right_hurt, gina))
        self.release(board, owner)
        owner.cannot_move = owner.cannot_attack = True
        pierce = owner.get_skill('large_pierce')
        pierce.sync_turn_scope(board)
        pierce.uses_this_turn = pierce.max_uses_per_turn
        code = 'large_dragon_breath'
        self.assertTrue(getattr(owner.get_skill(code), 'ai_omit_surviving_displacement_value', False))
        for unit in (left_rescue, right_rescue):
            unit.current_hp = unit.max_health = 0.25
            unit.current_mana = unit.max_mana()
            unit.base_stats.speed, unit.base_stats.attack_range, unit.base_stats.defense = 1, 1, 0
            self.assertEqual(board.distance_between_units(unit, owner),
                             unit.normal_move_distance() + unit.targeting_range())
        left_rescue.base_stats.attack, right_rescue.base_stats.attack = 1, 12
        for unit in (left_hurt, right_hurt):
            unit.current_hp = unit.max_health = 12
            unit.current_mana, unit.base_stats.defense = 0, 4

        commands = {label: self.skill(owner, code, cells=[dict(x=x, y=y) for x in range(start, start + 3)
                                                       for y in range(4, 7)])
                    for label, start in (('left', 2), ('right', 6))}
        pairs = {'left': (left_rescue, left_hurt), 'right': (right_rescue, right_hurt)}
        self.save_board(board, owner, '解限后两个合法3×3造成等量即时损血。吉娜真实救援位移仍存活的受体，右侧存活者离开对本多的反击距离。')

        def play_and_check(world, command, label):
            boss = world.get_unit(owner.unit_id)
            rescued, hurt = (world.get_unit(unit.unit_id) for unit in pairs[label])
            self.assertCountEqual(world.build_queued_action(command).target_unit_ids,
                                  [rescued.unit_id, hurt.unit_id])
            start = rescued.position
            hp = [rescued.current_hp, hurt.current_hp]
            mana = [rescued.current_mana, hurt.current_mana]
            shields = [rescued.total_shields(), hurt.total_shields()]
            self.play(world, command)
            self.assertTrue(rescued.alive)
            self.assertNotEqual(rescued.position, start)
            self.assertGreater(world.distance_between_units(boss, rescued),
                               rescued.normal_move_distance() + rescued.targeting_range())
            self.assertEqual([rescued.current_hp, hurt.current_hp], [hp[0], hp[1] - 1])
            self.assertEqual([rescued.current_mana, hurt.current_mana], mana)
            self.assertEqual([rescued.total_shields(), hurt.total_shields()], shields)
            self.assertEqual((boss.current_mana, boss.get_skill(code).uses_this_turn), (3, 1))
            return dict(from_cell=start.to_dict(), to_cell=rescued.position.to_dict(), target_hp_loss=[0, 1],
                        target_mana=mana, target_shields=shields, caster_mana=3, survival=True)

        def pattern(payload):
            return tuple(sorted((p['x'], p['y']) for p in payload['cells']))

        original_builder = ai.build_skill_candidates
        result = {'manual': {side: play_and_check(self.restore(), action, side)
                             for side, action in commands.items()}, 'actual_units': 30}
        self.evidence(**result)
        for omission in (False, True):
            world = self.restore()
            scored = {}

            def observe(battle, actor, action, profile, *, instant_only):
                offered = original_builder(battle, actor, action, profile, instant_only=instant_only)
                if actor.unit_id == owner.unit_id and action.get('code') == code:
                    scored.update((pattern(entry.payload), entry.score) for entry in offered)
                return offered

            with (patch.object(FLargeDragonBreathSkill, 'ai_omit_surviving_displacement_value', omission),
                  patch.object(ai, 'build_skill_candidates', side_effect=observe)):
                selected, _, elapsed = self.standard_full(world, world.get_unit(owner.unit_id))
            key = 'simplified' if omission else 'full_position'
            result[key] = dict(scores={label: scored.get(pattern(action)) for label, action in commands.items()},
                               selected=selected, candidates=len(scored), diagnostic_wall_cpu_ms=elapsed[0])
            self.assertEqual(selected.get('skill_code'), code)
            self.assertTrue(all(value is not None for value in result[key]['scores'].values()))
            declared = world.build_queued_action(selected).target_unit_ids
            recipients = [world.get_unit(unit_id) for unit_id in declared]
            initial = {unit.unit_id: (unit.current_hp, unit.position) for unit in recipients}
            self.play(world, selected)
            losses = [initial[unit.unit_id][0] - unit.current_hp for unit in recipients]
            moved = [unit.unit_id for unit in recipients if unit.position != initial[unit.unit_id][1]]
            result[key]['settlement'] = dict(targets=declared, actual_hp_losses=losses,
                                             moved_survivors=moved, caster_mana=world.get_unit(owner.unit_id).current_mana)
            self.evidence(**result)
            self.assertTrue(all(unit.alive for unit in recipients))
            self.assertEqual(sum(losses), 1)
            self.assertEqual(result[key]['settlement']['caster_mana'], 3)

        full = result['full_position']['scores']
        simplified = result['simplified']['scores']
        self.assertGreater(full['right'], full['left'])
        self.assertAlmostEqual(simplified['right'], simplified['left'], places=6)
