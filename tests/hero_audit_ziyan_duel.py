"""R177's imperial duel through declared actions and real turn boundaries."""

import random
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ZiyanDuelAudit(MirrorCommonAudit):
    duel = 'emperor_advance'
    status = '进击的帝王'

    @staticmethod
    def attack(actor, target, **options):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id, **options)

    @staticmethod
    def choice(actor, target_id):
        return dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=target_id)

    def small_board(self, target_code='excel_r031', *, outsider=False):
        source, target = create_hero('excel_r177', 1), create_hero(target_code, 2)
        third = create_hero('elite_soldier', 2) if outsider else None
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=12, height=12)
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        board.add_unit(source, core.Position(5, 5))
        board.add_unit(target, core.Position(8, 5))
        order = [source.unit_id, target.unit_id]
        if third is not None:
            board.add_unit(third, core.Position(7, 4))
            order.insert(1, third.unit_id)
        board.configure_turn_order(order)
        board.start_battle()
        self.play(board, self.skill(source, 'red_lion_change'))
        self.assertEqual(source.role, '剑士')
        return board, source, target, third

    def start_duel(self, board, source, target):
        board.perform_action(self.skill(source, self.duel, x=7, y=5))
        board.perform_action(self.choice(source, target.unit_id))

    def duel_ai_selects_the_winnable_opponent_after_the_landing(self):
        source, weak, dangerous, friend = [create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('excel_r031', 2), ('elite_soldier', 2), ('elite_soldier', 1))]
        board = self.make_board([(source, 5, 5), (weak, 8, 5), (dangerous, 8, 6), (friend, 6, 5)],
                                (source, weak, dangerous))
        cast = self.skill(source, self.duel, x=7, y=5)
        with self.assertRaises(core.ActionError):
            board.perform_action(cast)
        self.play(board, self.skill(source, 'red_lion_change'))
        self.assertEqual(source.role, '剑士')
        board.blocked_cells.update({(7, 4), (7, 7)})
        weak.base_stats.attack, weak.base_stats.defense, weak.current_hp = 1, 1, 0.25
        weak.magic_immunity, weak.current_mana, weak.shields = True, 1, 1
        dangerous.base_stats.attack, dangerous.base_stats.defense = 9, 9
        source.current_mana = 0
        skill = source.get_skill(self.duel)
        for invalid in ((6, 4), (8, 4), (5, 7)):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(source, self.duel, x=invalid[0], y=invalid[1]))
        self.assertEqual((source.position, source.current_mana, skill.uses_this_battle, skill.cooldown_remaining),
                         (core.Position(5, 5), 0, 0, 0))
        preview = skill.preview(board, source)
        self.assertCountEqual(preview['cells'], [dict(x=7, y=5), dict(x=7, y=6)])
        self.assertEqual(preview['target_unit_ids'], [])
        self.save_board(board, source, '已转剑士，恰好两格后有强弱两个受体，低血有盾魔免敌人可被封技并击破')

        def settle(world, action, *, standard):
            actor, enemy, rival, ally = [world.get_unit(unit.unit_id) for unit in (source, weak, dangerous, friend)]
            before = [unit.current_hp for unit in (actor, enemy, rival, ally)]
            world.perform_action(action)
            prompt = world.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_unit_selection', actor.unit_id))
            self.assertCountEqual(prompt['options'], [enemy.unit_id, rival.unit_id])
            with self.assertRaises(core.ActionError):
                world.perform_action(self.choice(actor, 'decline'))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.choice(actor, ally.unit_id))
            choice = ai.choose_damage_choice_action(world) if standard else self.choice(actor, enemy.unit_id)
            self.assertEqual(choice['target_unit_id'], enemy.unit_id)
            world.perform_action(choice)
            self.assertEqual(actor.position, core.Position(action['x'], action['y']))
            self.assertIsNotNone(world.pending_chain)
            queued = world.pending_chain.queued_action
            self.assertEqual((queued.payload['effect_code'], queued.target_unit_ids),
                             ('emperor_advance_hit', [enemy.unit_id]))
            self.assertTrue(queued.payload['ignore_shield'] and queued.payload['ignore_magic_immunity'])
            self.assertTrue(all(not unit.has_status(self.status) for unit in (actor, enemy, rival, ally)))
            self.settle(world)
            self.assertEqual([unit.current_hp for unit in (actor, enemy, rival, ally)], before)
            self.assertEqual((enemy.total_shields(), enemy.magic_immunity, actor.attacks_used), (0, True, 0))
            self.assertEqual((actor.get_status(self.status).opponent_id, enemy.get_status(self.status).opponent_id),
                             (enemy.unit_id, actor.unit_id))
            self.assertFalse(rival.has_status(self.status) or ally.has_status(self.status))
            self.assertEqual((actor.current_mana, actor.get_skill(self.duel).cooldown_remaining), (0, 3))
            return dict(opponent=choice, health=before, shield_after=enemy.total_shields(), mana=actor.current_mana)

        manual = settle(board, cast, standard=False)
        restored = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        record = dict(manual=cast, manual_result=manual, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), self.duel)
        record['standard_result'] = settle(restored, chosen, standard=True)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(record['standard_result'], manual)

    def duel_chain_evasion_leaves_no_pair_and_does_not_break_a_shield(self):
        board, source, enemy, _ = self.small_board('excel_r168')
        enemy.current_mana, enemy.shields, enemy.magic_immunity = 0.5, 1, True
        before = source.current_hp, enemy.current_hp
        self.start_duel(board, source, enemy)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), enemy.unit_id)
        reaction = dict(type='chain_react', unit_id=enemy.unit_id, action_code='evasion', x=9, y=5)
        self.play(board, reaction)
        self.assertEqual((source.position, enemy.position), (core.Position(7, 5), core.Position(9, 5)))
        self.assertEqual((source.current_hp, enemy.current_hp), before)
        self.assertEqual((enemy.total_shields(), enemy.current_mana), (1, 0))
        self.assertFalse(source.has_status(self.status) or enemy.has_status(self.status))
        self.assertEqual(source.get_skill(self.duel).cooldown_remaining, 3)
        atomic_json(Path('outcome.json'), dict(evasion=reaction, health=before, shield=1, paired=False))

    def duel_rejects_an_early_pass_when_the_required_attack_is_legal(self):
        board, source, enemy, _ = self.small_board()
        enemy.max_health = enemy.current_hp = 4
        self.start_duel(board, source, enemy)
        self.settle(board)
        before = enemy.current_hp
        self.assertIn(enemy.unit_id, board.basic_attack_target_ids_for_payload(source))
        self.assertEqual(source.attacks_used, 0)
        with self.assertRaises(core.ActionError):
            board.perform_action({'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), source)
        self.assertEqual((source.attacks_used, enemy.current_hp), (0, before))
        self.play(board, self.attack(source, enemy, choice_code='right'))
        self.assertEqual(source.attacks_used, 1)
        self.assertLess(enemy.current_hp, before)
        self.advance(board, enemy)
        self.assertIs(board.current_turn_unit(), enemy)

    def duel_separates_three_turn_lock_and_four_turn_damage_protection(self):
        board, source, enemy, third = self.small_board(outsider=True)
        for unit in (source, enemy):
            unit.max_health = unit.current_hp = 8
        source.current_mana, enemy.current_mana, third.current_mana = 2, 2, 0
        third.base_stats.attack = 8
        self.start_duel(board, source, enemy)
        self.settle(board)
        destination = self.skill(source, self.duel, x=9, y=5)
        history = []
        for window in range(4):
            self.assertEqual(source.get_status(self.status).lock_turns_left, max(0, 3 - window))
            self.assertEqual(source.get_status(self.status).protection_turns_left, 4 - window)
            self.assertEqual(enemy.get_status(self.status).protection_turns_left, 4 - window)
            self.assertEqual(source.get_skill(self.duel).cooldown_remaining, max(0, 3 - window))
            self.assertEqual(source.get_skill(self.duel).can_use(board, source, destination)[0], window == 3)
            if window == 0:
                for invalid in (dict(type='move', unit_id=source.unit_id, x=6, y=5),
                                self.skill(source, 'banner_march'), self.attack(source, third, choice_code='up')):
                    with self.assertRaises(core.ActionError):
                        board.perform_action(invalid)
            source_hp = source.current_hp
            non_basic = board.resolve_damage(core.DamageContext(source=enemy, target=source, attack_power=8,
                                                               is_skill=True, action_name='对手技能伤对照'))
            self.assertTrue(non_basic.cancelled)
            self.assertEqual(source.current_hp, source_hp)
            enemy_hp = enemy.current_hp
            self.play(board, self.attack(source, enemy, choice_code='right'))
            self.assertLess(enemy.current_hp, enemy_hp)
            self.advance(board, third)
            enemy_hp = enemy.current_hp
            self.play(board, self.attack(third, enemy))
            self.assertEqual(enemy.current_hp, enemy_hp)
            history.append(dict(turn=window + 1, enemy_hp=enemy.current_hp, outside_attack_blocked=True))
            self.advance(board, enemy)
            if window == 0:
                with self.assertRaises(core.ActionError):
                    board.perform_action(dict(type='move', unit_id=enemy.unit_id, x=9, y=5))
                with self.assertRaises(core.ActionError):
                    board.perform_action(self.skill(enemy, 'shensu'))
            source_hp = source.current_hp
            self.play(board, self.attack(enemy, source))
            self.assertLess(source.current_hp, source_hp)
            self.advance(board, source)
        self.assertFalse(source.has_status(self.status) or enemy.has_status(self.status))
        self.assertTrue(board.action_snapshot_for(source)['can_move'])
        self.assertTrue(source.get_skill('banner_march').can_use(board, source)[0])
        self.advance(board, third)
        enemy_hp = enemy.current_hp
        self.play(board, self.attack(third, enemy))
        self.assertLess(enemy.current_hp, enemy_hp)
        atomic_json(Path('outcome.json'), dict(protected_turns=history, after_expiry=[enemy_hp, enemy.current_hp]))

    def duel_only_rewards_a_survivor_when_the_other_is_destroyed_within_three_turns(self):
        outcomes = []
        for late in (False, True):
            board, source, enemy, _ = self.small_board()
            source.max_health = source.current_hp = 8
            enemy.max_health = enemy.current_hp = 8
            self.start_duel(board, source, enemy)
            self.settle(board)
            for _ in range(3 if late else 0):
                self.play(board, self.attack(source, enemy, choice_code='right'))
                self.advance(board, enemy)
                self.play(board, self.attack(enemy, source))
                self.advance(board, source)
            self.play(board, self.attack(source, enemy, choice_code='right'))
            self.advance(board, enemy)
            source.current_hp = 0.125
            enemy.current_hp, enemy.current_mana = 0.25, 0
            before_attack = enemy.base_stats.attack
            self.play(board, self.attack(enemy, source))
            self.assertNotIn(source.unit_id, board.units)
            self.assertFalse(enemy.has_status(self.status))
            actual = (enemy.base_stats.attack, enemy.current_mana, enemy.current_hp)
            self.assertEqual(actual, (before_attack, 0, 0.25) if late else (before_attack + 1, 1, 0.75))
            outcomes.append(dict(late=late, survivor=enemy.unit_id, attack=actual[0], mana=actual[1], hp=actual[2]))

        board, source, enemy, _ = self.small_board(outsider=True)
        source.current_hp, source.current_mana, enemy.current_hp = 0.25, 0, 0.125
        before_attack = source.base_stats.attack
        self.start_duel(board, source, enemy)
        self.settle(board)
        self.play(board, self.attack(source, enemy, choice_code='right'))
        self.assertNotIn(enemy.unit_id, board.units)
        self.assertFalse(source.has_status(self.status))
        self.assertEqual((source.base_stats.attack, source.current_mana), (before_attack + 1, 1))
        self.assertGreaterEqual(source.current_hp, 0.75)
        self.assertTrue(board.action_snapshot_for(source)['can_move'])
        self.assertFalse(source.get_skill(self.duel).can_use(board, source)[0])
        outcomes.append(dict(late=False, survivor=source.unit_id, attack=source.base_stats.attack,
                             mana=source.current_mana, hp=source.current_hp))
        atomic_json(Path('outcome.json'), dict(settled_defeats=outcomes))

    def duel_observes_a_pass_with_an_unused_legal_attack(self):
        board, source, enemy, _ = self.small_board()
        self.start_duel(board, source, enemy)
        self.settle(board)
        health = source.current_hp, enemy.current_hp
        self.assertIs(board.current_turn_unit(), source)
        self.assertEqual(source.get_status(self.status).lock_turns_left, 3)
        declared_attack = board.build_queued_action(self.attack(source, enemy, choice_code='right'))
        self.assertEqual(declared_attack.target_unit_ids, [enemy.unit_id])
        self.assertEqual(source.attacks_used, 0)
        self.play(board, dict(type='end_turn'))
        self.assertIs(board.current_turn_unit(), enemy)
        self.assertEqual((source.attacks_used, source.current_hp, enemy.current_hp), (0, *health))
        self.assertEqual(source.get_status(self.status).lock_turns_left, 2)
        atomic_json(Path('outcome.json'), dict(passed=True, legal_attack=declared_attack.target_unit_ids,
                    attacks_used=source.attacks_used, health_before=health,
                    health_after=[source.current_hp, enemy.current_hp], next_actor=enemy.unit_id))

    def duel_observes_two_protections_after_recasting_at_the_first_opportunity(self):
        board, source, first, second = self.small_board(outsider=True)
        second.position = core.Position(10, 6)
        for unit in (source, first, second):
            unit.max_health = unit.current_hp = 8
        self.start_duel(board, source, first)
        self.settle(board)
        for _ in range(3):
            self.play(board, self.attack(source, first, choice_code='right'))
            self.advance(board, first)
            self.play(board, self.attack(first, source))
            self.advance(board, source)
        remaining = source.get_status(self.status)
        self.assertEqual((remaining.opponent_id, remaining.lock_turns_left, remaining.protection_turns_left),
                         (first.unit_id, 0, 1))
        self.assertEqual(source.get_skill(self.duel).cooldown_remaining, 0)
        board.perform_action(self.skill(source, self.duel, x=9, y=5))
        self.assertIn(second.unit_id, board.pending_damage_choice['options'])
        self.play(board, self.choice(source, second.unit_id))
        self.assertEqual(source.position, core.Position(9, 5))
        active = sorted((status.opponent_id, status.protection_turns_left)
                        for status in source.statuses if status.name == self.status)
        self.assertEqual(active, sorted([(first.unit_id, 1), (second.unit_id, 4)]))
        health = source.current_hp
        simultaneous = {}
        # Resolve the same ordinary hit used by a real attack, without changing either owner's turn.
        for attacker in (first, second):
            hit = board.resolve_attack_damage(attacker, source, action_name='决斗重叠：对方普攻')
            self.assertIsNotNone(hit)
            self.assertTrue(hit.cancelled)
            self.assertEqual(source.current_hp, health)
            simultaneous[attacker.unit_id] = dict(cancelled=hit.cancelled, reason=hit.reason, hp=source.current_hp)
        self.play(board, self.attack(source, second, choice_code='down_right'))
        self.advance(board, second)
        self.assertEqual([(status.opponent_id, status.protection_turns_left)
                          for status in source.statuses if status.name == self.status], [(second.unit_id, 3)])
        before = source.current_hp
        self.play(board, self.attack(second, source))
        self.assertLess(source.current_hp, before)
        second_after = source.current_hp
        self.advance(board, first)
        self.play(board, self.attack(first, source))
        self.assertEqual(source.current_hp, second_after)
        atomic_json(Path('outcome.json'), dict(overlap=active, simultaneous=simultaneous,
                    after_old_expiry=dict(second_attack=[before, second_after], first_attack=source.current_hp)))

    def duel_arc_can_only_declare_and_hit_the_counterpart(self):
        board, source, enemy, third = self.small_board(outsider=True)
        third.position = core.Position(8, 4)
        for other in (enemy, third):
            other.max_health = other.current_hp = 4
            other.current_mana = 0
        self.start_duel(board, source, enemy)
        self.settle(board)
        wrong = self.attack(source, third, choice_code='up')
        rejected = False
        try:
            self.play(board, wrong)
        except core.ActionError:
            rejected = True
        atomic_json(Path('outcome.json'), dict(wrong_rejected=rejected, third_after_wrong=third.current_hp,
                    attacks_after_wrong=source.attacks_used))
        self.assertTrue(rejected)
        self.assertEqual((enemy.current_hp, third.current_hp, source.attacks_used), (4, 4, 0))
        correct = self.attack(source, enemy, choice_code='right')
        queued = board.build_queued_action(correct)
        self.assertEqual(queued.target_unit_ids, [enemy.unit_id])
        self.assertIn(third.position, queued.target_cells)
        self.play(board, correct)
        self.assertLess(enemy.current_hp, 4)
        self.assertEqual((third.current_hp, source.attacks_used), (4, 1))
        atomic_json(Path('outcome.json'), dict(wrong_rejected=True, correct=correct,
                    counterpart_after=enemy.current_hp, third_after=third.current_hp))
