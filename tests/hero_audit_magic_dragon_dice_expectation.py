"""R205 six-face expectation where two forced legal cells overlap on one threat."""

import random

from hero_audit_magic_dragon_choices import DragonPlush, DragonPlushAura, MagicDragonChoices, Position, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_types import difficulty_profile


class MagicDragonDiceExpectation(MagicDragonChoices):
    def standard_plush_score_uses_all_six_terminal_placement_outcomes_with_diminishing_overlap(self):
        owner, enemy = create_hero('excel_r205', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (enemy, 9, 5)], (owner, enemy))
        owner.current_mana = enemy.current_mana = 0
        favorable = {(6, 4), (6, 6)}
        board.blocked_cells.update((x, y) for x in range(4, 7) for y in range(4, 7)
                                   if (x, y) not in favorable | {(5, 5)})
        code = 'dragon_plush'
        self.assertEqual(set(owner.get_skill(code).legal_cells(board, owner)),
                         {Position(x, y) for x, y in favorable})
        self.save_board(board, owner, '恰两处合法落点均覆盖同一敌军。真实六面骰逐分支结算再核对声明前期望。')

        def branch(face):
            world = self.restore()
            source, threat = world.get_unit(owner.unit_id), world.get_unit(enemy.unit_id)
            skill = source.get_skill(code)
            die_seed = next(seed for seed in range(64) if random.Random(seed).randint(1, 6) == face)
            random.seed(die_seed)
            log_start = len(world.logs)
            action = self.skill(source, code)
            world.perform_action(action)
            scores, placements = [], []
            for index in range(min(face, 2)):
                prompt = world.pending_damage_choice
                self.assertIsNotNone(prompt)
                options = set(prompt['options'])
                self.assertEqual(options, {'6,4', '6,6'} - set(placements))
                command = ai.choose_damage_choice_action(world)
                chosen = command.get('target_unit_id')
                self.assertIn(chosen, options)
                placements.append(chosen)
                marginal = skill.ai_optional_choice_score(world, source, prompt, chosen)
                if index == 0:
                    self.assertAlmostEqual(marginal, 27.0)
                scores.append(marginal)
                world.perform_action(command)
            self.assertIsNone(world.pending_damage_choice)
            self.settle(world)
            live = [unit for unit in world.all_units() if isinstance(unit, DragonPlush)]
            covers = [field for field in world.field_effects if isinstance(field, DragonPlushAura)
                      and field.covers(world, threat)]
            self.assertEqual((len(live), len(covers), source.current_mana), (min(face, 2), min(face, 2), 0))
            self.assertTrue(all(unit.summoner_id == source.unit_id and unit.stat('attack') == 0 for unit in live))
            logs = world.logs[log_start:]
            self.assertEqual(sum(f'DRPLUSH掷出 {face}' in line for line in logs), 1)
            if face > 2:
                self.assertTrue(any(f'只召出了2/{face}只DRPLUSH' in line for line in logs))
            return dict(face=face, seed=die_seed, placements=placements, marginal_scores=scores,
                        terminal_utility=sum(scores), actual_covering_plush=len(covers))

        branches = [branch(face) for face in range(1, 7)]
        expected = sum(result['terminal_utility'] for result in branches) / len(branches)
        scored = self.restore()
        actor = scored.get_unit(owner.unit_id)
        skill = actor.get_skill(code)
        action_hint = next(item for item in scored.action_snapshot_for(actor)['actions'] if item['code'] == code)
        hand = self.skill(actor, code)
        raw_values, full_candidate_values = [], []
        for secret_seed in (41, 77):
            random.seed(secret_seed)
            before = random.getstate(), core._id_counter.peek(), base._unit_counter.peek()
            raw_values.append(skill.ai_payload_value(scored, actor, hand))
            scored_candidates = ai.build_skill_candidates(scored, actor, action_hint,
                                                          difficulty_profile('standard'), instant_only=False)
            self.assertEqual(len(scored_candidates), 1)
            full_candidate_values.append(scored_candidates[0].score)
            self.assertEqual((random.getstate(), core._id_counter.peek(), base._unit_counter.peek()), before)
        self.assertEqual((len(scored.all_units()), actor.current_mana, skill.uses_this_turn), (30, 0, 0))
        self.assertIsNone(scored.pending_damage_choice)
        self.evidence(branches=branches, branch_derived_expectation=expected, opening_skill_scores=raw_values,
                      opening_standard_candidate_scores=full_candidate_values, rng_and_ids_unchanged=True)
        self.assertAlmostEqual(expected, (27.0 + 5 * (27.0 + 14.6)) / 6)
        for value in raw_values + full_candidate_values:
            self.assertAlmostEqual(value, expected)
