"""R206 exact thirty-unit taunt and simultaneous counter opportunities."""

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


class CounterBoxerChoices(MirrorCommonAudit):
    def board(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        for index in range(30 - len(pieces)):
            board.add_unit(create_hero('bard', 1), Position(1 + index % 13, 12 + index // 13))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])
        self.assertEqual(len(board.all_units()), 30)
        return board

    @staticmethod
    def choose(board):
        action, _ = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
        return action

    @staticmethod
    def strike(owner, target):
        return dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def reaction(owner, code):
        return dict(type='chain_react', unit_id=owner.unit_id, action_code=code)

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def standard_combines_block_and_counter_when_either_plain_response_dies(self):
        boxer, foe, reserve = (create_hero(code, side) for code, side in
                               (('excel_r206', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(boxer, 5, 5), (foe, 6, 5), (reserve, 11, 5)], (foe, boxer, reserve))
        boxer.current_hp, boxer.current_mana = 0.125, 0
        foe.current_hp = foe.max_health = 6
        foe.current_mana, foe.base_stats.attack, foe.base_stats.defense = 0, 4, 4
        reserve.current_mana = 0
        incoming = self.strike(foe, boxer)
        board.perform_action(incoming)
        self.assertEqual((board.pending_chain.queued_action.speed, board.pending_chain.current_unit_id()),
                         (1, boxer.unit_id))
        core_options = {option.action_code: option for option in board.pending_chain.options_by_unit[boxer.unit_id]}
        self.assertTrue({'block', 'counter', 'boxer_block_counter'} <= core_options.keys())
        self.assertEqual(core_options['boxer_block_counter'].chain_speed, 2)
        self.save_board(board, boxer, '0.125血。单格挡仍损0.25，单反击回血0.25但会损0.5，合并才能活。')

        negatives = {}
        for code in ('block', 'counter', 'skip'):
            control = self.restore()
            if code == 'skip':
                self.settle(control)
            else:
                self.play(control, self.reaction(boxer, code))
            self.assertNotIn(boxer.unit_id, control.units)
            actual_foe_hp = control.get_unit(foe.unit_id).current_hp
            self.assertEqual(actual_foe_hp, 5.75 if code == 'counter' else 6)
            negatives[code] = dict(boxer_destroyed=True, attacker_hp=actual_foe_hp)

        combo = self.reaction(boxer, 'boxer_block_counter')

        def finish(world, action):
            source, attacker = world.get_unit(boxer.unit_id), world.get_unit(foe.unit_id)
            self.assertEqual((action.get('type'), action.get('action_code'), action.get('unit_id')),
                             ('chain_react', 'boxer_block_counter', source.unit_id))
            wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((source.current_hp, source.current_mana, source.stat('defense'), source.attacks_used,
                              attacker.current_hp, attacker.attacks_used), (0.125, 0, 4, 0, 5.75, 1))
            self.assertIsNone(source.get_status('同时格挡反击'))
            return dict(boxer_hp=source.current_hp, attacker_hp=attacker.current_hp, no_persistent_block=True,
                        original_attack_still_settled=True), elapsed

        expected, _ = finish(board, combo)
        trial = self.restore()
        controlled = trial.get_unit(boxer.unit_id)
        options = trial.reaction_snapshot_for(controlled)['actions']
        picked = ai.choose_chain_reaction(trial, controlled, options, 'standard')
        self.evidence(incoming=incoming, manual=combo, manual_result=expected, negatives=negatives, standard=picked)
        self.assertIsNotNone(picked)
        actual, elapsed = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(incoming=incoming, manual=combo, manual_result=expected, negatives=negatives,
                      standard=picked, standard_result=actual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=picked, samples_wall_cpu_ms=[elapsed],
                    verified_components=['boxer_block_counter', 'AttackLifeStealTrait'],
                    selection='两项单做均死，实际合并反击吸血并减伤后存活'))

    def standard_ring_taunt_pierces_two_shields_and_creates_a_real_enemy_counter_window(self):
        boxer = create_hero('excel_r206', 1)
        protected, first, second = (create_hero('bard', side) for side in (1, 2, 2))
        board = self.board([(boxer, 5, 5), (first, 6, 5), (second, 5, 6), (protected, 7, 5)],
                           (boxer, first, second, protected))
        boxer.current_hp, boxer.max_health, boxer.current_mana, boxer.cannot_move = 2, 4, 0, True
        protected.current_hp = 0.25
        protected.current_mana = 0
        for foe in (first, second):
            foe.current_hp = foe.max_health = 3
            foe.current_mana, foe.shields, foe.cannot_move = 0, 1, True
            foe.base_stats.attack = foe.base_stats.defense = 4
        hand = self.skill(boxer, 'ring_taunt')
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [first.unit_id, second.unit_id])
        self.save_board(board, boxer, '真实破魔命中两名敌人并迫使其中一名首攻拳手，保护范围外的残血友军。')

        no_taunt = self.restore()
        foe, friend = no_taunt.get_unit(first.unit_id), no_taunt.get_unit(protected.unit_id)
        self.advance(no_taunt, foe)
        bad_for_friend = self.choose(no_taunt)
        self.assertEqual((bad_for_friend.get('type'), bad_for_friend.get('target_unit_id')), ('attack', friend.unit_id))
        self.play(no_taunt, bad_for_friend)
        self.assertNotIn(friend.unit_id, no_taunt.units)

        def finish(world, action):
            source, foe, other, friend = (world.get_unit(unit.unit_id) for unit in (boxer, first, second, protected))
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                             ('skill', 'ring_taunt', source.unit_id))
            self.play(world, action)
            self.assertEqual((source.current_hp, source.current_mana, source.attacks_used,
                              foe.current_hp, foe.total_shields(), other.current_hp, other.total_shields()),
                             (2, 0, 0, 3, 0, 3, 0))
            self.assertFalse(source.get_skill('ring_taunt').can_use(world, source, hand)[0])
            status = foe.get_status('擂台嘲讽')
            self.assertIsNotNone(status)
            self.assertFalse(status.forces_attack_target(world))
            self.assertFalse(friend.has_status('擂台嘲讽'))
            world.perform_action({'type': 'end_turn'})
            window = world.pending_chain
            self.assertIsNotNone(window)
            self.assertEqual((window.queued_action.action_type, window.queued_action.actor_id), ('attack', foe.unit_id))
            self.assertCountEqual(window.queued_action.target_unit_ids, [source.unit_id])
            self.assertEqual(window.current_unit_id(), source.unit_id)
            self.assertFalse(status.forces_attack_target(world))
            self.play(world, self.reaction(source, 'boxer_block_counter'))
            self.assertEqual((foe.attacks_used, foe.current_hp, source.current_hp, friend.current_hp),
                             (1, 2.75, 2, 0.25))
            self.assertIsNone(source.get_status('同时格挡反击'))
            return dict(both_initial_shields_broken=True, enemy_target=source.unit_id,
                        ally_saved=True, forced_attack_consumed=True, counter_triggered=True)

        expected = finish(board, hand)
        trial = self.restore()
        picked = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, enemy_uncontrolled_attack=bad_for_friend, standard=picked)
        actual = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, enemy_uncontrolled_attack=bad_for_friend,
                      standard=picked, standard_result=actual)

    def standard_holds_ring_that_would_taunt_two_allies_and_uses_both_lifestealing_punches(self):
        boxer = create_hero('excel_r206', 1)
        allies = [create_hero('bard', 1) for _ in range(2)]
        victim, witness = [create_hero('bard', 2) for _ in range(2)]
        pieces = [(boxer, 5, 5), (allies[0], 5, 6), (allies[1], 4, 5), (victim, 6, 5), (witness, 6, 4)]
        board = self.board(pieces, (boxer, victim, witness, *allies))
        boxer.current_hp, boxer.max_health, boxer.current_mana, boxer.cannot_move = 1, 2, 0, True
        for unit in (*allies, victim):
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.25, 0, 4
        witness.current_hp = witness.max_health = 6
        witness.current_mana, witness.base_stats.defense = 0, 4
        self.assertEqual(boxer.attack_actions_per_turn(), 2)
        ring, hand = self.skill(boxer, 'ring_taunt'), self.strike(boxer, victim)
        self.save_board(board, boxer, '擂台嘲讽会令两名残血友军也受到嘲讽。普通两拳可分别击破敌军、命中敌方并吸血。')

        bad = self.restore()
        self.play(bad, ring)
        self.assertTrue(all(bad.get_unit(u.unit_id).has_status('擂台嘲讽') for u in (*allies, victim, witness)))
        self.assertEqual([bad.get_unit(u.unit_id).current_hp for u in (*allies, victim, witness, boxer)], [0.25] * 3 + [6, 1])

        def standard_attack(world):
            reports = []
            with prediction_observer(reports.append):
                action = self.choose(world)
            choices = [row['actions'] for report in reports for row in report['candidates']
                       if row['actor'] == boxer.unit_id]
            return action, choices[-1] if choices else []

        first_scores = []

        def finish(world, action, *, use_standard=False):
            source, other = world.get_unit(boxer.unit_id), world.get_unit(witness.unit_id)
            first_id = action.get('target_unit_id')
            self.assertEqual(action.get('type'), 'attack')
            self.assertIn(first_id, {victim.unit_id, witness.unit_id})
            self.play(world, action)
            self.assertEqual((source.current_hp, source.attacks_used), (1.25, 1))
            remaining = other if first_id == victim.unit_id else world.get_unit(victim.unit_id)
            if use_standard:
                second, scores = standard_attack(world)
                self.evidence(manual=hand, dangerous_ring=ring, friendly_taunts=2, standard=[action, second],
                              standard_candidates=[first_scores, scores])
            else:
                second = self.strike(source, remaining)
            self.assertEqual((second.get('type'), second.get('target_unit_id')), ('attack', remaining.unit_id))
            wall, cpu = perf_counter(), process_time()
            self.play(world, second)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((source.current_hp, source.attacks_used, other.current_hp), (1.5, 2, 5.75))
            with self.assertRaises(core.ActionError):
                world.perform_action(second)
            self.assertTrue(all(world.get_unit(ally.unit_id).current_hp == 0.25 for ally in allies))
            self.assertEqual(source.get_skill('ring_taunt').uses_this_turn, 0)
            self.advance(world, source)
            self.assertEqual((source.attacks_used, source.attack_actions_per_turn()), (0, 2))
            result = dict(allies_saved=True, enemy_defeated=victim.unit_id, two_actual_heals=0.5, quota_renewed=True)
            return result, second, elapsed

        expected, hand_second, _ = finish(board, hand)
        trial = self.restore()
        picked, first_scores = standard_attack(trial)
        self.evidence(manual=hand, manual_result=expected, dangerous_ring=ring, friendly_taunts=2, standard=picked)
        actual, next_pick, elapsed = finish(trial, picked, use_standard=True)
        self.assertEqual(actual, expected)
        self.evidence(manual=[hand, hand_second], manual_result=expected, dangerous_ring=ring, friendly_taunts=2,
                      standard=[picked, next_pick], standard_result=actual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    choice=next_pick, samples_wall_cpu_ms=[elapsed],
                    verified_components=['AttackCountTrait', 'AttackLifeStealTrait'],
                    selection='正式第二次普攻消耗第二份普攻次数，并由实际伤害回血1/4'))
