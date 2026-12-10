"""R214 actual chain-earned Evasion and paid fallback on a signed board."""

import random
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_ed_choices import EdChoices, Position, create_hero
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.yuanosuke_blades import BladeCadence
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class YuanosukeEvasion(EdChoices):
    @staticmethod
    def cadence(actor):
        return next(trait for trait in actor.traits if isinstance(trait, BladeCadence))

    @staticmethod
    def evade(owner, x, y):
        return dict(type='chain_react', unit_id=owner.unit_id, action_code='evasion', x=x, y=y)

    def true_enemy_chains_pay_for_two_next_cycle_evasions_and_leave_the_paid_slot(self):
        actor = create_hero('excel_r214', 1)
        shooter, north, south = [create_hero('bard', 2) for _ in range(3)]
        board = self.board([(actor, 5, 5), (shooter, 9, 5), (north, 6, 4), (south, 6, 6)],
                           (actor, shooter, north, south))
        actor.current_hp = actor.max_health = 8
        actor.current_mana = 0
        for defender in (north, south):
            defender.current_mana = 2
            defender.current_hp = defender.max_health = 8
        shooter.base_stats.attack = 8
        shooter.base_attack_actions_per_turn = 3
        shooter.current_mana = 0
        cadence = self.cadence(actor)
        wall, cpu = perf_counter(), process_time()
        board.perform_action(self.skill(actor, 'rose_cut'))
        guarded = set()
        for _ in range(6):
            chain = board.pending_chain
            if chain is None:
                break
            current = chain.current_unit_id()
            if current not in {north.unit_id, south.unit_id} or current in guarded:
                board.perform_action({'type': 'chain_skip'})
                continue
            self.assertIn('protection', {option.action_code for option in chain.options_by_unit[current]})
            board.perform_action(dict(type='chain_react', unit_id=current, action_code='protection',
                                      target_unit_ids=[current]))
            guarded.add(current)
        self.settle(board)
        trigger_ms = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual(guarded, {north.unit_id, south.unit_id})
        self.assertEqual((cadence.pending_evades, cadence.evades_this_turn, actor.current_mana), (2, 0, 0))
        self.assertEqual((north.current_hp, south.current_hp, north.current_mana, south.current_mana), (8, 8, 1, 1))

        incoming = self.strike(shooter, actor)
        self.advance(board, shooter)
        board.perform_action(incoming)
        self.assertIsNone(board.pending_chain)
        self.assertEqual((actor.current_hp, cadence.pending_evades, cadence.evades_this_turn), (7, 2, 0))
        self.advance(board, actor)
        self.assertEqual((cadence.pending_evades, cadence.evades_this_turn), (0, 2))
        self.advance(board, shooter)
        actor.current_hp = 0.25
        board.blocked_cells.update({(4, 4), (4, 5), (4, 6), (5, 4), (5, 6), (7, 4), (7, 6)})
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(board.pending_chain.queued_action.speed, 1)
        for rejected in ((5, 5), (6, 4), (4, 5), (8, 5)):
            with self.assertRaises(ActionError):
                board.perform_action(self.evade(actor, *rejected))
            self.assertEqual((cadence.evades_this_turn, actor.current_mana, actor.position),
                             (2, 0, Position(5, 5)))
        hand = self.evade(actor, 6, 5)
        self.save_board(board, actor, '真实接受了两个敌方保护，跨下一本人轮后带2次免费的回避，眼前普攻致死且只剩一个避位。')
        doomed = self.restore()
        self.settle(doomed)
        self.assertNotIn(actor.unit_id, doomed.units)

        def finish(world, reaction):
            source, enemy = (world.get_unit(unit.unit_id) for unit in (actor, shooter))
            uses = self.cadence(source)
            evasion = source.get_skill('evasion')
            self.assertEqual((reaction.get('action_code'), reaction.get('x'), reaction.get('y')), ('evasion', 6, 5))
            self.play(world, reaction)
            self.assertEqual((source.current_hp, source.position, source.current_mana,
                              uses.evades_this_turn, evasion.uses_this_turn), (0.25, Position(6, 5), 0, 1, 0))
            world.perform_action(self.strike(enemy, source))
            self.play(world, self.evade(source, 7, 5))
            self.assertEqual((source.current_hp, source.position, source.current_mana,
                              uses.evades_this_turn, evasion.uses_this_turn), (0.25, Position(7, 5), 0, 0, 0))
            self.assertEqual(source.gain_mana(0.5), 0.5)
            world.perform_action(self.strike(enemy, source))
            self.play(world, self.evade(source, 8, 5))
            self.assertEqual((source.current_hp, source.position, source.current_mana, evasion.uses_this_turn),
                             (0.25, Position(8, 5), 0, 1))
            return dict(three_actual_hits_avoided=True, free_uses_consumed=2, paid_half_mana=1, final_hp=0.25)

        expected = finish(board, hand)
        trial = self.restore()
        source = trial.get_unit(actor.unit_id)
        options = trial.reaction_snapshot_for(source)['actions']
        before = random.getstate(), trial.chess_rng.getstate()
        choice = ai.choose_chain_reaction(trial, source, options, 'standard')
        self.assertEqual((random.getstate(), trial.chess_rng.getstate()), before)
        self.evidence(manual=hand, manual_result=expected, standard=choice, skipped_first_dies=True)
        actual = finish(trial, choice)
        self.assertEqual(actual, expected)
        expiry = self.restore()
        spare_actor, spare_shooter = [expiry.get_unit(unit.unit_id) for unit in (actor, shooter)]
        self.play(expiry, hand)
        self.assertEqual(self.cadence(spare_actor).evades_this_turn, 1)
        self.advance(expiry, spare_actor)
        self.assertEqual(self.cadence(spare_actor).evades_this_turn, 0)
        self.advance(expiry, spare_shooter)
        spare_actor.current_hp, spare_actor.current_mana = 8, 0
        expiry.perform_action(incoming)
        self.assertIsNone(expiry.pending_chain)
        self.assertEqual(spare_actor.current_hp, 7)
        self.evidence(manual=hand, manual_result=expected, standard=choice, standard_result=actual,
                      skipped_first_dies=True, prior_enemy_attack_could_not_use_the_credits=True,
                      illegal_landing_leaves_two_credits=True, unused_credit_expires=True)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
            verified_components=['BladeCadence'], choice=choice, samples_wall_cpu_ms=[trigger_ms],
            selection='两次敌方正式保护提供下一个本人轮周期的两次免费回避。',
        ))
