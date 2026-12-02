"""R183 clan defense and full, optional lethal substitution."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_spear_left_traits import SpearLeftTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.corpse_knight import CorpseSoldier
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class NizoClanAudit(SpearLeftTraitsAudit):
    def matching_bodies_change_real_defense_at_five_steps_without_stacking(self):
        actor, enemy, origin = [create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('bard', 2), ('bard', 2))]
        origin.name = '敌方紫炎原身'
        board = self.make_board([(actor, 5, 5), (enemy, 4, 5), (origin, 14, 4)], (enemy, actor, origin))
        actor.max_health = actor.current_hp = 4
        enemy.base_stats.attack, enemy.current_mana = 5, 0
        strike = self.attack(enemy, actor)
        self.assertEqual(actor.stat('defense'), 4)
        self.play(board, strike)
        self.assertEqual(actor.current_hp, 3)
        summon = CorpseSoldier(1, actor.unit_id)
        summon.name = '六武冢召唤物'
        board.summon_unit(summon, core.Position(10, 10), summoner=actor)
        self.assertEqual((board.distance_between_units(actor, summon), actor.stat('defense')), (5, 5))
        clone = StandardCloneSummon(2, origin)
        board.summon_unit(clone, core.Position(10, 5), summoner=origin)
        self.assertEqual((clone.is_clone, clone.player_id, board.distance_between_units(actor, clone), actor.stat('defense')),
                         (True, 2, 5, 5))
        self.advance(board, enemy)
        self.play(board, strike)
        self.assertEqual(actor.current_hp, 2.5)
        self.advance(board, actor)
        self.play(board, self.move(actor, 4, 6))
        self.assertEqual((board.distance_between_units(actor, summon), board.distance_between_units(actor, clone),
                          actor.stat('defense')), (6, 6, 4))
        self.advance(board, enemy)
        self.play(board, strike)
        self.assertEqual(actor.current_hp, 1.5)
        atomic_json(Path('outcome.json'), dict(incoming=strike, actor_hp=[4, 3, 2.5, 1.5],
                    defense=[4, 5, 5, 4], summon=summon.unit_id, clone=clone.unit_id))

    def guard_board(self, *, enemy=False, hp=0.25, guard_hp=2, shield=False, named=True, far=False):
        side = 2 if enemy else 1
        actor, attacker, target = [create_hero(code, owner) for code, owner in (
            ('excel_r183', 1), ('excel_r283', 3 - side), ('bard', side))]
        if named:
            target.name = '前线紫炎'
        x = 11 if far else 10
        board = self.make_board([(actor, 5, 5), (attacker, x + 1, 5), (target, x, 5)], (attacker, actor, target))
        actor.max_health, actor.current_hp, actor.base_stats.defense = 2, guard_hp, 9
        attacker.current_mana, attacker.base_stats.attack = 0, 5
        target.max_health, target.current_hp = max(1, hp), hp
        target.current_mana, target.shields = 0, int(shield)
        incoming, prompt = self.real_lethal_window(board, attacker, target)
        return board, actor, target, incoming, prompt

    def standard_takes_original_damage_and_poison_to_save_a_named_ally(self):
        board, actor, friend, incoming, prompt = self.guard_board()
        self.assertIsNotNone(prompt)
        self.assertEqual((board.distance_between_units(actor, friend), actor.stat('defense'), prompt['unit_id'],
                          prompt['choice_context']['target_unit_id'], prompt['choice_context']['damage']),
                         (5, 10, actor.unit_id, friend.unit_id, 1))
        self.save_board(board, actor, '30单位，五格同族友军真正面临致命带毒普攻，二藏可安全代受')
        skip = self.restore()
        self.play(skip, self.choice(actor, 'decline'))
        self.assertNotIn(friend.unit_id, skip.units)

        def settle(world, action):
            self.play(world, action)
            guard, preserved = (world.get_unit(unit.unit_id) for unit in (actor, friend))
            self.assertEqual((guard.stat('defense'), guard.current_hp, preserved.current_hp), (10, 1, 0.25))
            self.assertTrue(guard.has_status('剧毒计数点'))
            self.assertFalse(preserved.has_status('剧毒计数点'))

        hand = self.choice(actor, 'protect')
        settle(board, hand)
        trial = self.restore()
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_damage_choice_action(trial)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=hand, standard=chosen))
        self.assertEqual(chosen, hand)
        settle(trial, chosen)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(trial.all_units()),
                    candidates=len(prompt['options']), seed=self.audit_spec['seed'], verified_components=['NizoClanGuardTrait'],
                    choice=chosen, samples_wall_cpu_ms=[elapsed], selection='正式带毒致命普攻的代受选择'))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=hand, standard=chosen, guarded_hp=1,
                    friend_hp=0.25, poison_only_guard=True, refusal_killed_friend=True))

    def standard_declines_a_named_enemy_or_a_fatal_trade_and_checks_guard_qualification(self):
        for params, hp in ((dict(hp=2), 1), (dict(shield=True), 0.25), (dict(named=False), 0), (dict(far=True), 0)):
            _, actor, target, _, prompt = self.guard_board(**params)
            self.assertIsNone(prompt)
            self.assertEqual((actor.current_hp, target.current_hp), (2, hp))
        results = {}
        for enemy, hp in ((True, 2), (False, 0.5)):
            board, actor, target, incoming, prompt = self.guard_board(enemy=enemy, guard_hp=hp)
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['choice_context']['target_unit_id'], actor.stat('defense')), (target.unit_id, 10))
            self.save_board(board, actor, '真实权限：可手动救敌方族人，也可牺牲本人救友方族人')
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
            results['enemy' if enemy else 'sacrifice'] = dict(incoming=incoming, standard=chosen,
                    original_alive_if_accepted=True, actor_hp=actor.current_hp, manual_actor_dies=not enemy)
        atomic_json(Path('outcome.json'), results)

    def original_immunity_and_evasion_precede_guard_but_accepted_spell_damage_redirects(self):
        results = {}
        for immune in (True, False):
            actor, target, enemy = [create_hero(code, side) for code, side in (
                ('excel_r183', 1), ('bard', 1), ('excel_r164', 2))]
            target.name = '六武冢受击者'
            board = self.make_board([(actor, 5, 5), (target, 10, 5), (enemy, 11, 5)], (enemy, actor, target))
            target.current_hp, target.current_mana, target.magic_immunity = 0.25, 0, immune
            actor.max_health = actor.current_hp = 2
            enemy.base_stats.attack, enemy.current_mana = 6, 2
            spell = self.skill(enemy, 'pierce', cells=[dict(x=x, y=5) for x in (10, 9)])
            self.assertTrue(actor.magic_immunity)
            board.perform_action(spell)
            for _ in range(16):
                if board.pending_chain is None or board.pending_damage_choice is not None:
                    break
                board.perform_action(dict(type='chain_skip'))
            if immune:
                self.assertIsNone(board.pending_damage_choice)
                self.assertEqual((actor.current_hp, target.current_hp), (2, 0.25))
            else:
                prompt = board.pending_damage_choice
                self.assertIsNotNone(prompt)
                self.assertEqual((prompt['unit_id'], prompt['choice_context']['target_unit_id'], prompt['choice_context']['damage']),
                                 (actor.unit_id, target.unit_id, 1))
                self.play(board, self.choice(actor, 'protect'))
                self.assertEqual((actor.magic_immunity, actor.current_hp, target.current_hp), (True, 1, 0.25))
            self.assertEqual(enemy.current_mana, 0.5)
            results['immune_original' if immune else 'immune_guard'] = dict(incoming=spell, actor_hp=actor.current_hp,
                    target_hp=target.current_hp)

        actor, target, enemy = [create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('excel_r164', 1), ('excel_r283', 2))]
        target.name = '六武冢回避者'
        board = self.make_board([(actor, 5, 5), (target, 10, 5), (enemy, 11, 5)], (enemy, actor, target))
        actor.max_health = actor.current_hp = 2
        target.current_hp, target.current_mana = 0.25, 1
        enemy.base_stats.attack, enemy.base_stats.attack_range, enemy.current_mana = 6, 1, 0
        strike = self.attack(enemy, target)
        board.perform_action(strike)
        self.assertEqual(board.pending_chain.current_unit_id(), target.unit_id)
        self.assertIsNone(board.pending_damage_choice)
        evasion = dict(type='chain_react', unit_id=target.unit_id, action_code='evasion', x=9, y=5)
        self.play(board, evasion)
        self.assertIsNone(board.pending_damage_choice)
        self.assertEqual((actor.current_hp, target.position, target.current_hp, target.current_mana),
                         (2, core.Position(9, 5), 0.25, 0.5))
        results['evaded_original'] = dict(incoming=strike, evasion=evasion, actor_hp=actor.current_hp,
                                          target_hp=target.current_hp)
        atomic_json(Path('outcome.json'), results)

    def named_summon_and_enemy_clone_enable_defense_and_redirect_destruction(self):
        outcomes = {}
        for clone_case in (False, True):
            actor, attacker, origin = [create_hero(code, side) for code, side in (
                ('excel_r183', 1), ('excel_r283', 1 if clone_case else 2), ('bard', 2))]
            origin.name = '敌侧紫炎'
            board = self.make_board([(actor, 5, 5), (attacker, 11, 10), (origin, 14, 4)], (attacker, actor, origin))
            self.trim_background(board)
            self.assertEqual(actor.stat('defense'), 4)
            if clone_case:
                body, source = StandardCloneSummon(2, origin), origin
            else:
                body, source = CorpseSoldier(1, actor.unit_id), actor
                body.name = '六武冢召唤物'
            board.summon_unit(body, core.Position(10, 10), summoner=source)
            self.assertEqual((body.is_summon, body.is_clone, body.player_id, body.summoner_id),
                             (True, clone_case, source.player_id, source.unit_id))
            self.assertIn('紫炎' if clone_case else '六武冢', body.name)
            self.assertEqual((board.distance_between_units(actor, body), actor.stat('defense')), (5, 5))
            actor.max_health = actor.current_hp = 2
            attacker.current_mana, attacker.base_stats.attack = 0, 3
            body.current_hp = health = 1 if clone_case else 0.25
            incoming, prompt = self.real_lethal_window(board, attacker, body)
            self.assertIsNotNone(prompt)
            ctx = prompt['choice_context']
            self.assertEqual((prompt['unit_id'], ctx['target_unit_id'], ctx['clone_destruction']),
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
            outcomes['enemy_clone' if clone_case else 'ally_summon'] = dict(incoming=incoming,
                    body_hp=body.current_hp, guard_hp=actor.current_hp)
        atomic_json(Path('outcome.json'), outcomes)
