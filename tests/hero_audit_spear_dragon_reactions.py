"""R204 separate signed standard reaction tests for his native Block, Counter and Evasion."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_spear_dragon_choices import Position, SpearDragonChoices, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SpearDragonReactions(SpearDragonChoices):
    def standard_block_reduces_the_real_lethal_ranged_attack(self):
        self.compare_reaction('block', 'BlockCounterTraitBlock')

    def standard_counter_kills_the_real_attacker_before_lethal_settlement(self):
        self.compare_reaction('counter', 'BlockCounterTraitCounter')

    def standard_evasion_escapes_the_real_lethal_attack_that_block_cannot_save(self):
        self.compare_reaction('evasion', 'evasion')

    def native_evasion_rejects_bad_landings_and_the_third_use_of_one_turn(self):
        owner, attacker = create_hero('excel_r204', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (attacker, 9, 5)], (attacker, owner))
        owner.current_hp = owner.max_health = 2
        owner.current_mana, attacker.current_mana = 2, 0
        attacker.base_stats.attack, attacker.base_stats.attack_range = 3, 6
        attacker.base_attack_actions_per_turn = 3
        code = owner.get_skill('evasion')
        self.assertEqual(code.chain_speed, 2)
        for index, x in enumerate((4, 3), start=1):
            strike = self.strike(attacker, owner)
            board.perform_action(strike)
            choice = dict(type='chain_react', unit_id=owner.unit_id, action_code='evasion', x=x, y=5)
            if index == 1:
                for bad_x in (5, 3):
                    with self.assertRaises(core.ActionError):
                        board.perform_action(choice | {'x': bad_x})
                self.assertEqual((owner.current_mana, code.uses_this_turn), (2, 0))
            self.play(board, choice)
            self.assertEqual((owner.position, owner.current_hp, owner.current_mana, code.uses_this_turn),
                             (Position(x, 5), 2, 2 - 0.5 * index, index))
        board.perform_action(self.strike(attacker, owner))
        self.assertNotIn('evasion', {option['action_code'] for option in board.reaction_snapshot_for(owner)['actions']})
        self.settle(board)
        self.assertEqual((owner.current_hp, owner.current_mana, code.uses_this_turn), (1.75, 1, 2))

        edge, attacker, ally = (create_hero(key, side) for key, side in
                                (('excel_r204', 1), ('bard', 2), ('bard', 1)))
        board = self.board([(edge, 0, 0), (attacker, 0, 4), (ally, 1, 1)], (attacker, edge, ally))
        board.blocked_cells.add((1, 0))
        edge.current_mana, attacker.current_mana = 0.5, 0
        attacker.base_stats.attack_range = 4
        health = edge.current_hp
        board.perform_action(self.strike(attacker, edge))
        action = dict(type='chain_react', unit_id=edge.unit_id, action_code='evasion', x=1, y=1)
        with self.assertRaises(core.ActionError):
            board.perform_action(action)
        self.assertEqual((edge.current_hp, edge.current_mana), (health, 0.5))
        self.play(board, action | dict(x=0, y=1))
        self.assertEqual((edge.position, edge.current_hp, edge.current_mana), (Position(0, 1), health, 0))

    def compare_reaction(self, code, component):
        owner, attacker, reserve = (create_hero(key, side) for key, side in
                                   (('excel_r204', 1), ('bard', 2), ('bard', 2)))
        close = code == 'counter'
        board = self.board([(owner, 5, 5), (attacker, 6 if close else 9, 5), (reserve, 13, 5)],
                           (attacker, owner, reserve))
        owner.current_hp, owner.current_mana = 0.25, 0.5 if code == 'evasion' else 0
        attacker.current_mana = reserve.current_mana = 0
        attacker.base_stats.attack, attacker.base_stats.attack_range, attacker.base_stats.defense = (
            3 if code == 'block' else 8, 4, 4)
        attacker.current_hp = 0.25 if close else attacker.max_health
        incoming = self.strike(attacker, owner)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        actual_options = board.reaction_snapshot_for(owner)['actions']
        self.assertIn(code, {option['action_code'] for option in actual_options})
        self.assertEqual(next(option['chain_speed'] for option in actual_options if option['action_code'] == code), 2)
        if not close:
            self.assertNotIn('counter', {option['action_code'] for option in actual_options})

        descriptions = dict(block='范外的真致命攻击。免费格挡把1/4伤害变成1/8。',
                            counter='近身攻击会造成致命伤害。0魔反击先击破1/4残血来源。',
                            evasion='真致命远射，攻8使格挡仍致命；付半魔回避一格可活。')
        self.save_board(board, owner, descriptions[code])
        skip = self.restore()
        self.settle(skip)
        self.assertNotIn(owner.unit_id, skip.units)

        hand = dict(type='chain_react', unit_id=owner.unit_id, action_code=code)
        if code == 'evasion':
            hand.update(x=5, y=6)
        if code != 'block':
            ineffective = self.restore()
            self.play(ineffective, hand | dict(action_code='block'))
            self.assertNotIn(owner.unit_id, ineffective.units)
        else:
            immune_control = self.restore()
            safe = immune_control.get_unit(owner.unit_id)
            safe.physical_immunity = True
            self.play(immune_control, hand)
            self.assertTrue(safe.alive)
            self.assertEqual(safe.current_hp, 0.25)
            self.assertFalse(safe.has_status('格挡'))

        def finish(world, action):
            target = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('action_code'), action.get('unit_id')),
                             ('chain_react', code, target.unit_id))
            wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            duration = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((target.current_hp, target.current_mana, target.attacks_used),
                             (0.125 if code == 'block' else 0.25, 0, 0))
            self.assertFalse(target.has_status('格挡'))
            self.assertEqual(attacker.unit_id not in world.units, close)
            distance = target.position.distance_to(Position(5, 5))
            self.assertEqual(distance, 1 if code == 'evasion' else 0)
            return dict(remaining_hp=target.current_hp, attacker_defeated=close, move_distance=distance,
                        reaction_did_not_consume_attack=True), duration

        expected, _ = finish(board, hand)
        trial = self.restore()
        target = trial.get_unit(owner.unit_id)
        options = trial.reaction_snapshot_for(target)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(trial, target, options, 'standard')
        selection_duration = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(incoming=incoming, manual=hand, manual_result=expected,
                      skip_died=True, block_would_die=code != 'block', standard=chosen)
        self.assertIsNotNone(chosen)
        actual, duration = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(incoming=incoming, manual=hand, manual_result=expected, standard=chosen,
                      standard_result=actual, complete_standard_choice_wall_cpu_ms=selection_duration)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=chosen, samples_wall_cpu_ms=[duration],
                    verified_components=[component], selection=descriptions[code]))
