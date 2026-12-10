"""R208 formal targeting, attached inactivity and actual native payment timing."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_ed_choices import EdChoices
from hero_audit_ed_native_edges import EdNativeEdges
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class EdRemainingEdges(EdNativeEdges, EdChoices):
    def visible_range_diagonal_and_once_even_when_the_first_attempt_is_shielded(self):
        ed, hidden, far, diagonal, second = (create_hero(code, side) for code, side in (
            ('excel_r208', 1), ('excel_r145', 2), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.arena([(ed, (5, 5)), (hidden, (4, 4)), (far, (7, 5)),
                            (diagonal, (6, 6)), (second, (5, 6))],
                           (hidden, ed, far, diagonal, second))
        hidden.base_stats.mana, hidden.current_mana = 2, 2
        diagonal.current_hp = diagonal.max_health = 8
        self.play(board, self.skill(hidden, 'stealth'))
        self.assertTrue(hidden.is_stealthed())
        self.advance(board, ed)
        diagonal.shields = 1
        self.assertEqual(diagonal.total_shields(), 1)
        possess = ed.get_skill('ed_possess')
        self.assertEqual((ed.targeting_range(), ed.current_mana, possess.mana_cost), (1, 0, 0))
        self.assertCountEqual(possess.preview(board, ed)['target_unit_ids'], [diagonal.unit_id, second.unit_id])

        def action(host):
            return self.skill(ed, possess.code, target_unit_id=host.unit_id)

        for denied in (hidden, far):
            with self.assertRaises(ActionError):
                board.perform_action(action(denied))
        self.assertEqual(possess.uses_this_turn, 0)
        self.play(board, action(diagonal))
        self.assertEqual((possess.uses_this_turn, diagonal.current_hp, diagonal.total_shields(),
                          ed.current_mana, getattr(ed, 'attached_to_unit_id', None)), (1, 8, 0, 0, None))
        with self.assertRaises(ActionError):
            board.perform_action(action(second))
        self.assertEqual(possess.uses_this_turn, 1)
        self.advance(board, ed)
        self.play(board, action(diagonal))
        self.assertEqual((ed.attached_to_unit_id, possess.uses_this_turn, diagonal.current_hp,
                          ed.current_mana), (diagonal.unit_id, 1, 8, 0))
        self.outcome(near_hidden_denied=True, visible_too_far_denied=True, legal_diagonal=diagonal.position.to_dict(),
                     shield_consumed_at_zero_cost=True, blocked_cast_spent_once=True,
                     next_own_turn_can_attach=True, hp_unchanged=8)

    def living_equipment_cannot_move_or_attack_even_on_ed_own_turn(self):
        ed, host, victim = (create_hero(code, side) for code, side in (
            ('excel_r208', 1), ('bard', 2), ('bard', 2)))
        board = self.arena([(ed, (4, 4)), (host, (5, 4)), (victim, (6, 4))], (ed, host, victim))
        host.current_mana = victim.current_mana = 0
        victim.current_hp = victim.max_health = 8
        self.attach(board, ed, host)
        self.advance(board, ed)
        landing = Position(5, 5)
        walk, hit = self.move(ed, landing.x, landing.y), self.strike(ed, victim)
        start = (ed.position, ed.normal_move_actions_used, ed.attacks_used, victim.current_hp)
        for denied in (walk, hit):
            with self.assertRaises(ActionError):
                board.perform_action(denied)
        self.assertEqual((ed.position, ed.normal_move_actions_used, ed.attacks_used, victim.current_hp), start)
        self.play(board, self.skill(ed, 'ed_detach', **landing.to_dict()))
        self.play(board, hit)
        self.assertEqual((ed.position, ed.attacks_used), (landing, 1))
        self.assertLess(victim.current_hp, 8)
        self.outcome(blocked_walk=True, blocked_attack=True, unchanged_before_detach=True,
                     original_controller=ed.player_id, landing=landing.to_dict(), victim_after=victim.current_hp)

    def attached_host_real_paid_cooldown_and_exact_thirty_trigger_timing(self):
        ed, host, reserve = (create_hero(code, side) for code, side in (
            ('excel_r208', 1), ('excel_r232', 2), ('bard', 1)))
        board = self.board([(ed, 4, 5), (host, 5, 5), (reserve, 2, 2)], (ed, host, reserve))
        host.max_health = host.current_hp = 10
        host.base_stats.mana, host.current_mana = 3, 3
        self.attach(board, ed, host)
        self.advance(board, host)
        dance = host.get_skill('dragon_dance')
        self.assertEqual((dance.mana_cost, dance.cooldown_turns), (1, 3))
        choice = self.skill(host, dance.code)
        state_before = (host.current_hp, host.current_mana, self.stat_triple(ed))
        self.assertEqual(state_before, (10, 3, [1, 1, 1]))
        self.assertTrue(dance.can_use(board, host, choice)[0])
        _, candidates = self.standard(board, host)
        self.assertTrue(any(row['payload'].get('skill_code') == dance.code for row in candidates))
        self.assertEqual((host.current_hp, host.current_mana, self.stat_triple(ed)), state_before)
        random.seed(1)
        start_wall, start_cpu = perf_counter(), process_time()
        self.play(board, choice)
        elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        heads = (host.current_hp, host.current_mana, self.stat_triple(ed))
        self.assertEqual(heads, (5, 3, [2, 2, 2]))
        self.assertTrue(host.has_status('龙之舞'))

        def count_coins():
            return sum('掷埃德免魔硬币' in line for line in board.logs)

        def reject_without_coin():
            before = (random.getstate(), board.chess_rng.getstate(), host.current_hp, host.current_mana)
            with self.assertRaises(ActionError):
                board.perform_action(choice)
            self.assertEqual((random.getstate(), board.chess_rng.getstate(), host.current_hp,
                              host.current_mana), before)
            self.assertEqual(count_coins(), 1)

        reject_without_coin()
        for _ in range(2):
            self.advance(board, host)
            reject_without_coin()
        self.advance(board, host)
        self.assertTrue(dance.can_use(board, host, choice)[0])
        self.assertFalse(host.has_status('龙之舞'))
        mana_before_tail = host.current_mana
        random.seed(2)
        self.play(board, choice)
        tail = (host.current_hp, host.current_mana, self.stat_triple(ed))
        self.assertEqual(tail, (5, mana_before_tail - 1, [2, 2, 2]))
        self.assertEqual(count_coins(), 2)
        self.assertTrue(host.has_status('龙之舞'))
        self.outcome(heads=heads, tail=tail, blocked_recasts_before_cooldown=3,
                     both_legal_casts_public=2, native_cooldown_and_actual_buff=True,
                     bound_host_candidate_scoring_did_not_roll=True)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=len(board.all_units()), seed=1, scenario_seed=self.audit_spec['seed'],
            choice=choice, candidate_count=1, samples_wall_cpu_ms=[elapsed], verified_components=['EdHostStatus'],
            selection='实际宿主持有埃德后在本人轮付费发动龙之舞，正面免1魔、现血10→5、埃德攻守速1→2',
        ))
