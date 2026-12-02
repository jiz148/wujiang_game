"""R182's local Castle, clan magic capacity, and actual lethal substitution."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_spear_left_traits import SpearLeftTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.corpse_knight import CorpseSoldier
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class FiregateTraitsAudit(SpearLeftTraitsAudit):
    castle = '紫炎的霞城'

    def real_castle_recovers_mana_only_on_own_turn_and_reduces_actual_damage(self):
        actor, friend, enemy, castle = [create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('elite_soldier', 1), ('bard', 2), ('excel_r177', 1))]
        friend.name = '六武冢盟友'
        board = self.make_board([(actor, 5, 5), (friend, 7, 8), (enemy, 4, 5), (castle, 10, 5)],
                                (actor, friend, enemy, castle))
        self.trim_background(board)
        actor.max_health = actor.current_hp = 3
        actor.current_mana, friend.current_mana = 4.5, 0
        enemy.base_stats.attack, enemy.current_mana = 5, 0
        self.assertTrue(board.unit_in_weather(self.castle, actor))
        self.assertTrue(board.unit_in_weather(self.castle, friend))
        self.assertEqual((actor.stat('defense'), actor.max_mana(), friend.stat('defense')), (5, 6, 2))
        self.advance(board, friend)
        self.assertEqual((actor.current_mana, friend.current_mana), (4.5, 0))
        self.advance(board, enemy)
        self.assertEqual((actor.current_mana, friend.current_mana), (4.5, 0))
        strike = self.attack(enemy, actor)
        self.play(board, strike)
        self.assertEqual(actor.current_hp, 2.5)
        self.advance(board, castle)
        self.assertEqual(actor.current_mana, 4.5)
        self.save_board(board, actor, '30单位，真实局部霞城内，其他武将回合已经过，火门尚未回魔')
        wall, cpu = perf_counter(), process_time()
        self.advance(board, actor)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((actor.current_mana, actor.max_mana()), (5.5, 6))
        self.advance(board, actor)
        self.assertEqual((actor.current_mana, actor.max_mana()), (6, 6))
        self.advance(board, actor)
        self.assertEqual((actor.current_mana, friend.current_mana), (6, 0))
        self.advance(board, castle)
        horse = board.mounted_unit_for(castle)
        self.assertIsNotNone(horse)
        movement = self.move(horse, 11, 5)
        self.play(board, movement)
        self.assertEqual(castle.position, core.Position(11, 5))
        self.assertFalse(board.unit_in_weather(self.castle, actor))
        self.assertTrue(board.unit_in_weather(self.castle, friend))
        self.assertEqual((actor.stat('defense'), actor.max_mana(), friend.stat('defense')), (4, 6, 2))
        actor.current_mana = 3
        self.advance(board, actor)
        self.assertEqual(actor.current_mana, 3)
        self.advance(board, enemy)
        self.play(board, strike)
        self.assertEqual(actor.current_hp, 1.5)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], verified_components=['FiregateClanTrait'],
                    samples_wall_cpu_ms=[sample], selection='真实霞城内火门本人行动槽开始，自动回魔', before=4.5, after=5.5))
        atomic_json(Path('outcome.json'), dict(strike=strike, castle_move=movement, defense=[5, 4], hp=[3, 2.5, 1.5],
                    own_turn_mana=[5.5, 6, 6, 3], outside_magic_cap=6, friend_defense=2, friend_mana=0))

    def named_bodies_raise_only_the_current_mana_ceiling_without_stacking(self):
        actor, origin, enemy = [create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('bard', 2), ('bard', 2))]
        origin.name = '远处的敌方紫炎'
        board = self.make_board([(actor, 5, 5), (origin, 14, 4), (enemy, 2, 5)], (actor, enemy, origin))
        actor.current_mana = 3.5
        self.assertEqual((actor.current_mana, actor.max_mana(), actor.stat('defense')), (3.5, 5, 4))
        summon = CorpseSoldier(1, actor.unit_id)
        summon.name = '六武冢召唤物'
        board.summon_unit(summon, core.Position(10, 10), summoner=actor)
        self.assertEqual((board.distance_between_units(actor, summon), actor.current_mana, actor.max_mana()), (5, 3.5, 6))
        clone = StandardCloneSummon(2, origin)
        board.summon_unit(clone, core.Position(10, 5), summoner=origin)
        self.assertEqual((clone.is_clone, clone.player_id, board.distance_between_units(actor, clone)), (True, 2, 5))
        self.assertEqual((actor.current_mana, actor.max_mana(), actor.stat('defense')), (3.5, 6, 4))
        self.play(board, self.move(actor, 4, 5))
        self.assertEqual((board.distance_between_units(actor, summon), board.distance_between_units(actor, clone),
                          actor.current_mana, actor.max_mana()), (6, 6, 3.5, 5))
        atomic_json(Path('outcome.json'), dict(summon=summon.unit_id, clone=clone.unit_id,
                    max_mana=[5, 6, 6, 5], current_mana=actor.current_mana, defense=actor.stat('defense')))

    def last_matching_departure_clamps_only_mana_above_the_new_ceiling(self):
        recorded = {}
        for mode in ('move', 'destroy'):
            for mana, expected in ((4.5, 4.5), (6, 5)):
                with self.subTest(mode=mode, mana=mana):
                    actor, kin, enemy = [create_hero(code, side) for code, side in (
                        ('excel_r182', 1), ('bard', 1), ('excel_r283', 2))]
                    kin.name = '五格紫炎'
                    order = (kin, actor, enemy) if mode == 'move' else (enemy, actor, kin)
                    board = self.make_board([(actor, 5, 5), (kin, 10, 5), (enemy, 11, 5)], order)
                    actor.current_mana = mana
                    self.assertEqual((board.distance_between_units(actor, kin), actor.max_mana(), actor.current_mana),
                                     (5, 6, mana))
                    if mode == 'move':
                        action = self.move(kin, 11, 4)
                        self.play(board, action)
                        self.assertEqual(board.distance_between_units(actor, kin), 6)
                    else:
                        kin.current_hp, kin.current_mana = 0.25, 0
                        enemy.current_mana, enemy.base_stats.attack = 0, 5
                        action, prompt = self.real_lethal_window(board, enemy, kin)
                        self.assertIsNotNone(prompt)
                        self.assertEqual(prompt['choice_context']['target_unit_id'], kin.unit_id)
                        self.play(board, self.choice(actor, 'decline'))
                        self.assertIn(kin, board.destroyed_units)
                    recorded[f'{mode}-{mana}'] = dict(action=action, prior_mana=mana, current_mana=actor.current_mana,
                                                      max_mana=actor.max_mana(), expected_current=expected)
                    atomic_json(Path('outcome.json'), recorded)
                    self.assertEqual((actor.max_mana(), actor.current_mana), (5, expected))

    def firegate_guard_board(self, *, enemy=False, hp=0.25, guard_hp=2, shield=False, named=True, far=False):
        side = 2 if enemy else 1
        actor, attacker, target = [create_hero(code, owner) for code, owner in (
            ('excel_r182', 1), ('excel_r283', 3 - side), ('bard', side))]
        if named:
            target.name = '前线紫炎'
        x = 11 if far else 10
        board = self.make_board([(actor, 5, 5), (attacker, x + 1, 5), (target, x, 5)], (attacker, actor, target))
        actor.max_health, actor.current_hp, actor.base_stats.defense = 2, guard_hp, 10
        attacker.current_mana, attacker.base_stats.attack = 0, 5
        target.max_health, target.current_hp = max(1, hp), hp
        target.current_mana, target.shields = 0, int(shield)
        incoming, prompt = self.real_lethal_window(board, attacker, target)
        return board, actor, target, incoming, prompt

    def standard_safely_takes_all_original_damage_and_poison_for_a_named_ally(self):
        board, actor, ally, incoming, prompt = self.firegate_guard_board()
        self.assertIsNotNone(prompt)
        self.assertEqual((board.distance_between_units(actor, ally), actor.max_mana(), prompt['unit_id'],
                          prompt['choice_context']['target_unit_id'], prompt['choice_context']['damage']),
                         (5, 6, actor.unit_id, ally.unit_id, 1))
        self.save_board(board, actor, '30单位，五格同族友军面临1点致命毒伤，火门守10但代受应承担完整原伤')
        rejecting = self.restore()
        self.play(rejecting, self.choice(actor, 'decline'))
        self.assertNotIn(ally.unit_id, rejecting.units)

        def accept(world, command):
            self.play(world, command)
            guard, target = (world.get_unit(unit.unit_id) for unit in (actor, ally))
            self.assertEqual((guard.stat('defense'), guard.current_hp, target.current_hp), (10, 1, 0.25))
            self.assertTrue(guard.has_status('剧毒计数点'))
            self.assertFalse(target.has_status('剧毒计数点'))

        hand = self.choice(actor, 'protect')
        accept(board, hand)
        trial = self.restore()
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_damage_choice_action(trial)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, hand=hand, standard=chosen, refusal_fatal=True))
        self.assertEqual(chosen, hand)
        accept(trial, chosen)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(trial.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(prompt['options']), verified_components=['FiregateClanTrait'],
                    choice=chosen, samples_wall_cpu_ms=[sample], selection='真实致命伤的代受选择，标准AI完整保友'))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, hand=hand, standard=chosen, refusal_fatal=True,
                    actor_hp=1, old_target_hp=0.25, poisoned_only_guard=True))

    def guard_rejects_ineligible_hits_and_standard_keeps_itself_alive(self):
        for args, hp in ((dict(hp=2), 1), (dict(shield=True), 0.25), (dict(named=False), 0), (dict(far=True), 0)):
            _, actor, target, _, prompt = self.firegate_guard_board(**args)
            self.assertIsNone(prompt)
            self.assertEqual((actor.current_hp, target.current_hp), (2, hp))

        outcomes = {}
        for enemy, hp in ((True, 2), (False, 0.5)):
            board, actor, target, incoming, prompt = self.firegate_guard_board(enemy=enemy, guard_hp=hp)
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['choice_context']['target_unit_id'], actor.max_mana()), (target.unit_id, 6))
            self.save_board(board, actor, '真实同族代受。可帮敌人或以火门自己阵亡换友军')
            hand = self.restore()
            self.play(hand, self.choice(actor, 'protect'))
            self.assertEqual(hand.get_unit(target.unit_id).current_hp, 0.25)
            if enemy:
                self.assertEqual(hand.get_unit(actor.unit_id).current_hp, 1)
            else:
                self.assertNotIn(actor.unit_id, hand.units)
            chosen = ai.choose_damage_choice_action(board)
            self.assertEqual(chosen, self.choice(actor, 'decline'))
            self.play(board, chosen)
            self.assertNotIn(target.unit_id, board.units)
            self.assertEqual(actor.current_hp, hp)
            outcomes['enemy' if enemy else 'sacrifice'] = dict(incoming=incoming, choice=chosen, actor_hp=actor.current_hp,
                    target_hp_under_manual_protect=0.25, manual_costs_actor_life=not enemy)
        atomic_json(Path('outcome.json'), outcomes)

    def actual_summon_and_opposing_clone_transfer_damage_or_destruction(self):
        outcomes = {}
        for clone_case in (False, True):
            actor, attacker, origin = [create_hero(code, side) for code, side in (
                ('excel_r182', 1), ('excel_r283', 1 if clone_case else 2), ('bard', 2))]
            origin.name = '敌侧紫炎'
            board = self.make_board([(actor, 5, 5), (attacker, 11, 10), (origin, 14, 4)], (attacker, actor, origin))
            self.trim_background(board)
            self.assertEqual(actor.max_mana(), 5)
            if clone_case:
                body, source = StandardCloneSummon(2, origin), origin
            else:
                body, source = CorpseSoldier(1, actor.unit_id), actor
                body.name = '六武冢召唤物'
            board.summon_unit(body, core.Position(10, 10), summoner=source)
            self.assertEqual((body.is_summon, body.is_clone, body.player_id, body.summoner_id),
                             (True, clone_case, source.player_id, source.unit_id))
            self.assertIn('紫炎' if clone_case else '六武冢', body.name)
            self.assertEqual((board.distance_between_units(actor, body), actor.max_mana()), (5, 6))
            actor.max_health = actor.current_hp = 2
            attacker.current_mana, attacker.base_stats.attack = 0, 3
            body.current_hp = health = 1 if clone_case else 0.25
            incoming, prompt = self.real_lethal_window(board, attacker, body)
            self.assertIsNotNone(prompt)
            context = prompt['choice_context']
            self.assertEqual((prompt['unit_id'], context['target_unit_id'], context['clone_destruction']),
                             (actor.unit_id, body.unit_id, clone_case))
            self.play(board, self.choice(actor, 'protect'))
            self.assertIn(body.unit_id, board.units)
            self.assertEqual(body.current_hp, health)
            self.assertFalse(body.has_status('剧毒计数点'))
            if clone_case:
                self.assertIn(actor, board.destroyed_units)
                self.assertEqual(actor.current_hp, 0)
                self.assertTrue(origin.alive)
            else:
                self.assertEqual(actor.current_hp, 1)
                self.assertTrue(actor.has_status('剧毒计数点'))
            outcomes['opposing_clone' if clone_case else 'allied_summon'] = dict(incoming=incoming,
                    body_hp=body.current_hp, actor_hp=actor.current_hp, matching_mana_cap=6)
        atomic_json(Path('outcome.json'), outcomes)
