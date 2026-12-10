"""R206 free basic Block and Counter, distinct from the combination skill."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_counter_boxer_choices import CounterBoxerChoices, create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class CounterBoxerPlainReactions(CounterBoxerChoices):
    def combined_counter_can_defeat_the_attacker_before_the_original_strike(self):
        boxer, foe, reserve = (create_hero(code, side) for code, side in (
            ('excel_r206', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(boxer, 5, 5), (foe, 6, 5), (reserve, 11, 5)], (foe, boxer, reserve))
        boxer.current_hp = foe.current_hp = 0.25
        boxer.current_mana = foe.current_mana = 0
        foe.base_stats.attack, foe.base_stats.defense = 8, 4
        board.perform_action(self.strike(foe, boxer))
        self.assertEqual(board.pending_chain.current_unit_id(), boxer.unit_id)
        self.assertIn('boxer_block_counter', {x.action_code for x in board.pending_chain.options_by_unit[boxer.unit_id]})
        self.play(board, self.reaction(boxer, 'boxer_block_counter'))
        self.assertNotIn(foe.unit_id, board.units)
        self.assertEqual((boxer.current_hp, boxer.attacks_used, boxer.stat('defense')), (0.5, 0, 4))
        self.assertIsNone(boxer.get_status('同时格挡反击'))
        self.evidence(attacker_defeated_before_settlement=True, actual_final_boxer_hp=0.5, no_active_attacks_used=True)

    def standard_block_alone_saves_boxer_from_ranged_lethal_attack(self):
        self.compare_plain_reaction('block', 'block')

    def standard_counter_alone_kills_the_real_silencing_attacker_before_settlement(self):
        self.compare_plain_reaction('counter', 'counter')

    def compare_plain_reaction(self, action_code, component):
        boxer = create_hero('excel_r206', 1)
        counter = action_code == 'counter'
        attacker = create_hero('excel_r199' if counter else 'bard', 2)
        reserve = create_hero('bard', 2)
        board = self.board([(boxer, 5, 5), (attacker, 6 if counter else 9, 5), (reserve, 13, 5)],
                           (attacker, boxer, reserve))
        boxer.current_hp, boxer.max_health, boxer.current_mana = 0.25, 2, 0
        attacker.current_hp = 0.25 if counter else 5
        attacker.max_health = 5
        attacker.current_mana = reserve.current_mana = 0
        attacker.base_stats.attack, attacker.base_stats.defense, attacker.base_stats.attack_range = (
            8 if counter else 3, 4, 4)
        eye = self.skill(attacker, 'ogre_eye', target_unit_id=boxer.unit_id) if counter else None
        if counter:
            self.play(board, eye)
            self.assertTrue(boxer.has_status('食人魔魔眼封技'))
            self.assertEqual(boxer.current_hp, 0.25)
        incoming = self.strike(attacker, boxer)
        board.perform_action(incoming)
        self.assertEqual((board.pending_chain.current_unit_id(), board.pending_chain.queued_action.speed),
                         (boxer.unit_id, 1))
        options = board.reaction_snapshot_for(boxer)['actions']
        codes = {option['action_code']: option for option in options}
        self.assertIn(action_code, codes)
        self.assertEqual(codes[action_code]['chain_speed'], 2)
        self.assertNotIn('boxer_block_counter', codes)
        self.assertNotIn('protection', codes)
        if counter:
            self.assertIn('block', codes)
        else:
            self.assertNotIn('counter', codes)
        description = ('真实魔眼封住组合技能，普攻格挡仍致命，普通反击先击破残血来源并吸血。' if counter
                       else '真实远射超出反击距离，0魔下免费格挡把致命1/4伤害降至1/8。')
        self.save_board(board, boxer, description)

        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(boxer.unit_id, skipped.units)
        if counter:
            wrong = self.restore()
            self.play(wrong, self.reaction(boxer, 'block'))
            self.assertNotIn(boxer.unit_id, wrong.units)

        manual = self.reaction(boxer, action_code)

        def finish(world, action):
            source = world.get_unit(boxer.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('action_code')),
                             ('chain_react', source.unit_id, action_code))
            wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((source.current_hp, source.current_mana, source.stat('defense'),
                              source.attacks_used), (0.5 if counter else 0.125, 0, 4, 0))
            self.assertIsNone(source.get_status('格挡'))
            self.assertIsNone(source.get_status('同时格挡反击'))
            if counter:
                self.assertNotIn(attacker.unit_id, world.units)
            else:
                self.assertEqual(world.get_unit(attacker.unit_id).current_hp, 5)
            return dict(remaining_hp=source.current_hp, attacker_destroyed=counter, free_without_attack_cost=True), sample

        expected, _ = finish(board, manual)
        trial = self.restore()
        source = trial.get_unit(boxer.unit_id)
        options = trial.reaction_snapshot_for(source)['actions']
        picked = ai.choose_chain_reaction(trial, source, options, 'standard')
        self.evidence(eye=eye, incoming=incoming, manual=manual, manual_result=expected, skip_died=True,
                      block_fatal_under_silence=counter, options=[option['action_code'] for option in options],
                      standard=picked)
        self.assertIsNotNone(picked)
        actual, sample = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(eye=eye, incoming=incoming, manual=manual, manual_result=expected, skip_died=True,
                      block_fatal_under_silence=counter, options=[option['action_code'] for option in options],
                      standard=picked, standard_result=actual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=picked, samples_wall_cpu_ms=[sample],
                    verified_components=[component], selection=description))
