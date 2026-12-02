"""R179's local Castle and clan traits through real actions and damage choices."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_zanci_traits import ZanciTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.corpse_knight import CorpseSoldier
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SpearLeftTraitsAudit(ZanciTraitsAudit):
    castle = '紫炎的霞城'

    def trim_background(self, board):
        far = next(unit for unit in board.all_units() if unit.position == core.Position(1, 12))
        board.remove_unit(far)

    def real_lethal_window(self, board, attacker, victim):
        incoming = self.attack(attacker, victim)
        board.perform_action(incoming)
        for _ in range(16):
            if board.pending_chain is None or board.pending_damage_choice is not None:
                break
            board.perform_action(dict(type='chain_skip'))
        return incoming, board.pending_damage_choice

    def spear_guard_board(self, *, enemy=False, hp=0.25, shield=False, named=True, far=False):
        side = 2 if enemy else 1
        guard = create_hero('excel_r179', 1)
        attacker, victim = create_hero('excel_r283', 3 - side), create_hero('bard', side)
        if named:
            victim.name = '战线紫炎'
        x = 11 if far else 10
        board = self.make_board([(guard, 5, 5), (attacker, x + 1, 5), (victim, x, 5)],
                                (attacker, guard, victim))
        guard.max_health = guard.current_hp = 2
        attacker.current_mana, attacker.base_stats.attack = 0, 5
        victim.max_health, victim.current_hp, victim.current_mana, victim.shields = max(1, hp), hp, 0, int(shield)
        incoming, prompt = self.real_lethal_window(board, attacker, victim)
        return board, guard, victim, incoming, prompt

    def clan_guard_standard_protects_a_named_ally_and_redirects_damage_and_poison(self):
        board, guard, friend, incoming, prompt = self.spear_guard_board()
        self.assertIsNotNone(prompt)
        self.assertEqual((board.distance_between_units(guard, friend), prompt['kind'], prompt['unit_id'],
                          prompt['choice_context']['target_unit_id'], prompt['choice_context']['damage']),
                         (5, 'optional_unit_selection', guard.unit_id, friend.unit_id, 1))
        self.assertEqual((guard.current_hp, friend.current_hp), (2, 0.25))
        self.save_board(board, guard, '真实带毒普攻即将击破五格边界同名队友，枪左可安全代受一血')
        decline = self.restore()
        self.play(decline, self.choice(guard, 'decline'))
        self.assertNotIn(friend.unit_id, decline.units)

        def protect(world, action):
            owner, beneficiary = (world.get_unit(unit.unit_id) for unit in (guard, friend))
            self.play(world, action)
            self.assertEqual((owner.current_hp, beneficiary.current_hp), (1, 0.25))
            self.assertTrue(owner.has_status('剧毒计数点'))
            self.assertFalse(beneficiary.has_status('剧毒计数点'))
            return dict(guard_hp=owner.current_hp, friend_hp=beneficiary.current_hp,
                        guard_poisoned=True, friend_poisoned=False)

        manual_choice = self.choice(guard, 'protect')
        manual = protect(board, manual_choice)
        world = self.restore()
        wall, cpu = perf_counter(), process_time()
        standard_choice = ai.choose_damage_choice_action(world)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=manual, standard_choice=standard_choice))
        self.assertEqual(standard_choice, manual_choice)
        standard = protect(world, standard_choice)
        self.assertEqual(standard, manual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(prompt['options']), choice=standard_choice,
                    verified_components=['SpearClanGuardTrait'], samples_wall_cpu_ms=[sample],
                    selection='真实致命伤触发代受提示，标准AI保全队友并承受该次伤害与剧毒'))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=manual, standard=standard,
                    standard_choice=standard_choice, decline_kills_original=True))

    def clan_guard_blocks_ineligible_cases_and_standard_leaves_the_enemy_unprotected(self):
        for params, hp in ((dict(hp=2), 1), (dict(shield=True), 0.25), (dict(named=False), 0), (dict(far=True), 0)):
            with self.subTest(params=params):
                _, guard, target, _, prompt = self.spear_guard_board(**params)
                self.assertIsNone(prompt)
                self.assertEqual((guard.current_hp, target.current_hp), (2, hp))
        board, guard, enemy, incoming, prompt = self.spear_guard_board(enemy=True)
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt['choice_context']['target_unit_id'], enemy.unit_id)
        self.save_board(board, guard, '同名敌军也有真实代受窗口，人工可替敌军，标准AI保留自己')
        hand = self.restore()
        self.play(hand, self.choice(guard, 'protect'))
        self.assertEqual((hand.get_unit(guard.unit_id).current_hp, hand.get_unit(enemy.unit_id).current_hp), (1, 0.25))
        selected = ai.choose_damage_choice_action(board)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, hand_guard_hp=1, hand_enemy_hp=0.25,
                    standard_choice=selected))
        self.assertEqual(selected, self.choice(guard, 'decline'))
        self.play(board, selected)
        self.assertNotIn(enemy.unit_id, board.units)
        self.assertEqual(guard.current_hp, 2)

    def clan_bodies_raise_attack_at_the_corner_and_transfer_summon_or_clone_destruction(self):
        record = {}
        for clone_case in (False, True):
            guard = create_hero('excel_r179', 1)
            attacker = create_hero('excel_r283', 1 if clone_case else 2)
            original = create_hero('bard', 2)
            original.name = '敌侧紫炎'
            board = self.make_board([(guard, 5, 5), (attacker, 11, 10), (original, 14, 4)],
                                    (attacker, guard, original))
            self.trim_background(board)
            self.assertEqual(guard.stat('attack'), 4)
            if clone_case:
                body, summoner = StandardCloneSummon(2, original), original
            else:
                body, summoner = CorpseSoldier(1, guard.unit_id), guard
                body.name = '六武冢召唤物'
            board.summon_unit(body, core.Position(10, 10), summoner=summoner)
            self.assertEqual((len(board.all_units()), body.is_summon, body.is_clone, body.player_id, body.summoner_id),
                             (30, True, clone_case, summoner.player_id, summoner.unit_id))
            self.assertIn('紫炎' if clone_case else '六武冢', body.name)
            self.assertEqual((board.distance_between_units(guard, body), guard.stat('attack')), (5, 5))
            guard.max_health = guard.current_hp = 2
            attacker.current_mana, attacker.base_stats.attack = 0, 3
            body.current_hp = initial_hp = 1 if clone_case else 0.25
            incoming, prompt = self.real_lethal_window(board, attacker, body)
            self.assertIsNotNone(prompt)
            context = prompt['choice_context']
            self.assertEqual((prompt['unit_id'], context['target_unit_id'], context['clone_destruction']),
                             (guard.unit_id, body.unit_id, clone_case))
            if clone_case:
                self.save_board(board, guard, '真实普攻击中11×11角落的敌方同名分身，允许代受直接破坏')
            self.play(board, self.choice(guard, 'protect'))
            self.assertIn(body.unit_id, board.units)
            self.assertEqual(body.current_hp, initial_hp)
            self.assertFalse(body.has_status('剧毒计数点'))
            if clone_case:
                self.assertIn(guard, board.destroyed_units)
                self.assertEqual(guard.current_hp, 0)
                self.assertTrue(original.alive)
            else:
                self.assertEqual(guard.current_hp, 1)
                self.assertTrue(guard.has_status('剧毒计数点'))
                self.advance(board, guard)
                self.play(board, self.move(guard, 4, 5))
                self.assertEqual((board.distance_between_units(guard, body), guard.stat('attack')), (6, 4))
            record['opposing_clone' if clone_case else 'allied_summon'] = dict(incoming=incoming,
                    body_hp=body.current_hp, guard_hp=guard.current_hp, guard_attack=guard.stat('attack'))
        atomic_json(Path('outcome.json'), record)

    def moving_castle_gives_five_steps_and_a_second_effective_basic_attack(self):
        guard, castle = create_hero('excel_r179', 1), create_hero('excel_r177', 1)
        friend, enemy = create_hero('bard', 1), create_hero('bard', 2)
        friend.name = '六武冢见证'
        board = self.make_board([(guard, 5, 5), (castle, 10, 5), (friend, 7, 3), (enemy, 7, 0)],
                                (guard, castle, enemy, friend))
        self.trim_background(board)
        self.assertTrue(board.unit_in_weather(self.castle, guard))
        self.assertEqual((guard.stat('speed'), guard.stat('attack'), guard.attack_actions_per_turn()), (5, 5, 2))
        self.play(board, self.move(guard, 5, 0))
        self.assertEqual((guard.position, guard.normal_move_steps_used), (core.Position(5, 0), 5))
        self.assertTrue(board.unit_in_weather(self.castle, guard))
        guard.current_mana, guard.cannot_move = 0, True
        enemy.current_mana, enemy.current_hp, enemy.max_health = 0, 4, 4
        attack = self.attack(guard, cells=[dict(x=6, y=0)])
        self.play(board, attack)
        self.assertEqual((guard.attacks_used, enemy.current_hp), (1, 3))
        self.save_board(board, guard, '实走五码后已普攻一次，仍在紫炎霞城角落，标准AI可用第二次普攻')
        self.play(board, attack)
        self.assertEqual((guard.attacks_used, enemy.current_hp), (2, 2))
        with self.assertRaises(core.ActionError):
            board.perform_action(attack)

        world = self.restore()
        active, rival = (world.get_unit(unit.unit_id) for unit in (guard, enemy))
        wall, cpu = perf_counter(), process_time()
        selected, candidates = self.standard_turn(world, active)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(hand=attack, standard_choice=selected, weather_hp=enemy.current_hp))
        self.assertGreater(candidates, 0)
        self.assertEqual(selected.get('type'), 'attack')
        self.play(world, selected)
        self.assertEqual((active.attacks_used, rival.current_hp), (2, 2))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                    seed=self.audit_spec['seed'], candidates=candidates, choice=selected,
                    verified_components=['SpearWeatherTrait'], samples_wall_cpu_ms=[sample],
                    selection='30个在场单位，霞城已用一次普攻，标准AI选用有效的第二次普攻'))

        self.advance(board, castle)
        mounted = board.mounted_unit_for(castle)
        self.assertIsNotNone(mounted)
        self.play(board, self.move(mounted, 11, 5))
        self.assertEqual(castle.position, core.Position(11, 5))
        self.assertFalse(board.unit_in_weather(self.castle, guard))
        self.assertEqual((guard.stat('speed'), guard.stat('attack'), guard.attack_actions_per_turn()), (4, 5, 1))
        self.advance(board, guard)
        enemy.current_mana = 0
        before = enemy.current_hp
        self.play(board, attack)
        self.assertEqual((guard.attacks_used, enemy.current_hp), (1, before - 1))
        with self.assertRaises(core.ActionError):
            board.perform_action(attack)
        atomic_json(Path('outcome.json'), dict(hand=attack, standard_choice=selected, weather_hp=rival.current_hp,
                    outside_hp=enemy.current_hp, castle_position=castle.position.to_dict(), dry_speed=4,
                    dry_attacks=guard.attacks_used, clan_attack=guard.stat('attack')))
