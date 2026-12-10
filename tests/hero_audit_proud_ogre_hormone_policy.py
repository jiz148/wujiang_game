"""R199-AI001 actual board proof for the approved single-new-target Hormone score."""

import json
from pathlib import Path
import random
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_proud_ogre_choices import Position, ProudOgreChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai


class OgreHormonePolicyAudit(ProudOgreChoices):
    def approved_first_new_target_scores_25_after_two_independent_live_pierce_routes(self):
        owner, north, south = (create_hero(code, team) for code, team in
                               (('excel_r199', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 1, 4), (north, 10, 0), (south, 10, 8)],
                           (owner, north, south), filler_side=1)
        board.fast_ai_simulation = False
        owner.current_mana = 5
        for enemy in (north, south):
            enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.125, 0, 1
        self.play(board, self.skill(owner, 'chain_pull', cells=[Position(x, 4).to_dict() for x in range(2, 7)]))
        self.play(board, self.skill(owner, 'fly_leap', x=4, y=4))
        self.assertEqual((owner.position, owner.normal_move_actions_used, owner.normal_move_distance(),
                          owner.current_mana, owner.targeting_range()), (Position(4, 4), 0, 3, 3.5, 1))
        self.assertTrue(all(owner.get_skill(code).uses_this_turn == 1 for code in ('chain_pull', 'fly_leap')))
        self.assertCountEqual([unit.unit_id for unit in board.enemy_units(owner.player_id)],
                              [north.unit_id, south.unit_id])
        base_reach = [owner.position, *board.reachable_positions(owner, max_distance=3, use_movement_cost=True)]
        self.assertTrue(all(cell.distance_to(enemy.position) > 2
                            for cell in base_reach for enemy in (north, south)))

        landings = [(north.unit_id, Position(8, 0)), (south.unit_id, Position(8, 8))]
        rejected = []
        for _, landing in landings:
            with self.assertRaises(core.ActionError) as caught:
                board.perform_action(self.move(owner, landing))
            rejected.append(str(caught.exception))
        self.assertEqual((owner.position, owner.current_mana, owner.normal_move_actions_used),
                         (Position(4, 4), 3.5, 0))
        self.save_board(board, owner, '同盘30人。已实际用过锁链和飞跃，南北两条四格路均需激素，落点各有一个可真实穿刺的敌将。')
        opportunity = json.loads(Path('opportunity.json').read_text(encoding='utf-8'))

        manual_proof = []
        for victim_id, landing in landings:
            trial = self.restore()
            source, victim = trial.get_unit(owner.unit_id), trial.get_unit(victim_id)
            dose = self.skill(source, 'ogre_hormone')
            self.play(trial, dose)
            self.assertEqual((source.current_mana, source.normal_move_distance()), (2, 4))
            walk = self.move(source, landing)
            self.play(trial, walk)
            self.assertEqual((source.position, source.normal_move_actions_used), (landing, 1))
            self.assertEqual(trial.distance_between_units(source, victim), 2)
            self.assertFalse(trial.unit_target_in_range_and_line(source, victim, source.targeting_range()))
            cells = [landing.offset(1, 0).to_dict(), victim.position.to_dict()]
            pierce = self.skill(source, 'pierce', cells=cells)
            queued = trial.build_queued_action(pierce)
            self.assertEqual(queued.target_unit_ids, [victim_id])
            paid = []
            prepay = core.Battle.prepay_skill_resources

            def observe_payment(world, skill, actor, payload):
                before_payment = actor.current_mana
                prepay(world, skill, actor, payload)
                if world is trial and skill.code == 'pierce':
                    paid.append(before_payment - actor.current_mana)

            with patch.object(core.Battle, 'prepay_skill_resources', observe_payment):
                self.play(trial, pierce)
            other_id = next(enemy_id for enemy_id, _ in landings if enemy_id != victim_id)
            self.assertNotIn(victim_id, trial.units)
            self.assertIn(other_id, trial.units)
            self.assertTrue(paid)
            self.assertTrue(all(sample == 1.5 for sample in paid))
            self.assertEqual((source.current_mana, source.get_skill('pierce').uses_this_turn),
                             (source.max_mana(), 1))
            manual_proof.append(dict(dose=dose, walk=walk, pierce=pierce, removed=victim_id,
                                     survivor=other_id, pierce_fee=paid[0], remaining_mana=source.current_mana))

        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        skill = source.get_skill('ogre_hormone')
        command = self.skill(source, 'ogre_hormone')
        entry = trial.skill_action_entry(source, skill)
        self.assertTrue(entry['available'])
        before = (source.position, source.current_mana, source.normal_move_actions_used,
                  source.stat('speed'), skill.uses_this_turn, random.getstate(), trial.chess_rng.getstate())
        boosted_queries = []
        original = type(skill)._offense_from

        def trace(instance, world, actor, destination, *args, **kwargs):
            result = original(instance, world, actor, destination, *args, **kwargs)
            if actor.stat('speed') == 4:
                boosted_queries.append(dict(cell=destination.to_dict(),
                                            receivers=sorted({target for _, targets in result for target in targets})))
            return result

        with patch.object(type(skill), '_offense_from', trace):
            wall_start, cpu_start = perf_counter(), process_time()
            candidates = ai.build_skill_candidates(trial, source, entry, ai.difficulty_profile('standard'),
                                                   instant_only=False)
            wall_ms, cpu_ms = (perf_counter() - wall_start) * 1000, (process_time() - cpu_start) * 1000
        after = (source.position, source.current_mana, source.normal_move_actions_used,
                 source.stat('speed'), skill.uses_this_turn, random.getstate(), trial.chess_rng.getstate())
        observed = [dict(payload=candidate.payload, score=candidate.score) for candidate in candidates]
        self.evidence(input_sha256=opportunity['input_sha256'], requested_units=30,
                      actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
                      original_speed_landing_rejections=rejected, manual=manual_proof,
                      boosted_queries=boosted_queries, standard_skill_candidates=observed,
                      instrumented_diagnostic_wall_cpu_ms=[[wall_ms, cpu_ms]],
                      preview_left_state_and_rng_equal=before == after)
        self.assertEqual(before, after)
        self.assertEqual(observed, [dict(payload=command, score=25.0)])
        observed_new_enemies = {target for query in boosted_queries for target in query['receivers']}
        self.assertEqual(len(observed_new_enemies), 1)
        self.assertTrue(boosted_queries[-1]['receivers'])
