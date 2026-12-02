"""R180's clan mana, lethal substitution, turn recovery and Light Wall."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_spear_left_traits import SpearLeftTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.corpse_knight import CorpseSoldier
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class YaichiTraitsAudit(SpearLeftTraitsAudit):
    def nearby_clan_expands_mana_without_granting_it_and_recovery_waits_for_own_turn(self):
        actor, clan, enemy = [create_hero(code, side) for code, side in (
            ('excel_r180', 1), ('bard', 1), ('bard', 2))]
        clan.name = '五格紫炎'
        board = self.make_board([(actor, 5, 5), (clan, 11, 5), (enemy, 2, 5)], (actor, clan, enemy))
        actor.current_mana = 3.5
        self.assertEqual((actor.current_mana, actor.max_mana()), (3.5, 4))
        self.play(board, self.move(actor, 6, 5))
        self.assertEqual((board.distance_between_units(actor, clan), actor.current_mana, actor.max_mana()), (5, 3.5, 5))
        self.advance(board, clan)
        self.assertEqual(actor.current_mana, 3.5)
        self.advance(board, enemy)
        self.assertEqual(actor.current_mana, 3.5)
        self.save_board(board, actor, '30单位，队友与敌将轮未回魔；推进矢一本人轮测自然回复')
        wall, cpu = perf_counter(), process_time()
        self.advance(board, actor)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((actor.current_mana, actor.max_mana()), (4.5, 5))
        self.advance(board, actor)
        self.assertEqual((actor.current_mana, actor.max_mana()), (5, 5))
        self.advance(board, actor)
        self.assertEqual(actor.current_mana, 5)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], verified_components=['NaturalManaRecoveryTrait'],
                    samples_wall_cpu_ms=[elapsed], selection='轮次交接自动触发', before=3.5, after=4.5))
        atomic_json(Path('outcome.json'), dict(start=3.5, no_gain_from_clan_or_other_turn=True,
                    own_turn_mana=[4.5, 5, 5], nearby_max=5))

    def loss_of_matching_neighbor_immediately_clamps_only_excess_mana(self):
        results = []
        for mana, expected in ((3.5, 3.5), (5, 4)):
            actor, clan, enemy = [create_hero(code, side) for code, side in (
                ('excel_r180', 1), ('bard', 1), ('bard', 2))]
            clan.name = '五格紫炎'
            board = self.make_board([(actor, 5, 5), (clan, 10, 5), (enemy, 2, 5)], (clan, actor, enemy))
            actor.current_mana = mana
            self.assertEqual((board.distance_between_units(actor, clan), actor.max_mana(), actor.current_mana),
                             (5, 5, mana))
            if mana == 5:
                self.save_board(board, actor, '矢一满5魔，五格边缘的最后一名同族能正常移到六格')
            movement = self.move(clan, 11, 5)
            self.play(board, movement)
            results.append(dict(movement=movement, prior_mana=mana, actual_mana=actor.current_mana,
                                actual_cap=actor.max_mana(), distance=board.distance_between_units(actor, clan)))
            atomic_json(Path('outcome.json'), results)
            self.assertEqual((board.distance_between_units(actor, clan), actor.max_mana()), (6, 4))
            self.assertEqual(actor.current_mana, expected)

    def yaichi_guard_board(self, *, enemy=False, hp=0.25, shield=False, named=True, far=False):
        side = 2 if enemy else 1
        guard = create_hero('excel_r180', 1)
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

    def standard_rescues_a_named_ally_and_redirects_the_whole_poison_hit(self):
        board, actor, ally, incoming, prompt = self.yaichi_guard_board()
        self.assertIsNotNone(prompt)
        self.assertEqual((board.distance_between_units(actor, ally), actor.max_mana(), prompt['unit_id'],
                          prompt['kind'], prompt['choice_context']['target_unit_id'], prompt['choice_context']['damage']),
                         (5, 5, actor.unit_id, 'optional_unit_selection', ally.unit_id, 1))
        self.save_board(board, actor, '30单位，带毒实普攻威胁五格同名友军，矢一有足够生命代受')
        skipped = self.restore()
        self.play(skipped, self.choice(actor, 'decline'))
        self.assertNotIn(ally.unit_id, skipped.units)

        def settle(world, action):
            guard, friend = (world.get_unit(unit.unit_id) for unit in (actor, ally))
            self.play(world, action)
            self.assertEqual((guard.current_hp, friend.current_hp), (1, 0.25))
            self.assertTrue(guard.has_status('剧毒计数点'))
            self.assertFalse(friend.has_status('剧毒计数点'))
            return dict(guard_hp=guard.current_hp, friend_hp=friend.current_hp, poison_only_on_guard=True)

        hand = self.choice(actor, 'protect')
        expected = settle(board, hand)
        standard = self.restore()
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_damage_choice_action(standard)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=hand, standard=chosen, result=expected))
        self.assertEqual(chosen, hand)
        self.assertEqual(settle(standard, chosen), expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(prompt['options']), choice=chosen,
                    verified_components=['YaichiClanTrait'], samples_wall_cpu_ms=[elapsed],
                    selection='真实带毒致命伤进入同族代受提示，标准AI选保友军'))

    def clan_guard_checks_real_lethality_range_and_bodies_and_ai_declines_enemy(self):
        for options, hp in ((dict(hp=2), 1), (dict(shield=True), 0.25), (dict(named=False), 0), (dict(far=True), 0)):
            _, actor, unit, _, prompt = self.yaichi_guard_board(**options)
            self.assertIsNone(prompt)
            self.assertEqual((actor.current_hp, unit.current_hp), (2, hp))
        board, actor, enemy, incoming, prompt = self.yaichi_guard_board(enemy=True)
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['choice_context']['target_unit_id'], actor.max_mana()), (enemy.unit_id, 5))
        self.save_board(board, actor, '30单位，同名敌人也能由玩家在真实提示保住，标准策略应保留矢一')
        hand = self.restore()
        self.play(hand, self.choice(actor, 'protect'))
        self.assertEqual((hand.get_unit(actor.unit_id).current_hp, hand.get_unit(enemy.unit_id).current_hp), (1, 0.25))
        chosen = ai.choose_damage_choice_action(board)
        self.assertEqual(chosen, self.choice(actor, 'decline'))
        self.play(board, chosen)
        self.assertNotIn(enemy.unit_id, board.units)
        self.assertEqual(actor.current_hp, 2)
        outcome = {'enemy_hero': dict(incoming=incoming, choice=chosen, hand_guard_hp=1, actual_guard_hp=2)}
        for clone_case in (False, True):
            actor, attacker, origin = [create_hero(code, side) for code, side in (
                ('excel_r180', 1), ('excel_r283', 1 if clone_case else 2), ('bard', 2))]
            origin.name = '敌侧紫炎'
            board = self.make_board([(actor, 5, 5), (attacker, 11, 10), (origin, 14, 4)], (attacker, actor, origin))
            self.trim_background(board)
            self.assertEqual(actor.max_mana(), 4)
            if clone_case:
                unit, source = StandardCloneSummon(2, origin), origin
            else:
                unit, source = CorpseSoldier(1, actor.unit_id), actor
                unit.name = '六武冢召唤物'
            board.summon_unit(unit, core.Position(10, 10), summoner=source)
            self.assertEqual((unit.is_summon, unit.is_clone, unit.player_id, unit.summoner_id),
                             (True, clone_case, source.player_id, source.unit_id))
            self.assertIn('紫炎' if clone_case else '六武冢', unit.name)
            self.assertEqual((board.distance_between_units(actor, unit), actor.max_mana()), (5, 5))
            actor.max_health = actor.current_hp = 2
            attacker.current_mana, attacker.base_stats.attack = 0, 3
            unit.current_hp = hp = 1 if clone_case else 0.25
            incoming, prompt = self.real_lethal_window(board, attacker, unit)
            self.assertIsNotNone(prompt)
            context = prompt['choice_context']
            self.assertEqual((prompt['unit_id'], context['target_unit_id'], context['clone_destruction']),
                             (actor.unit_id, unit.unit_id, clone_case))
            self.play(board, self.choice(actor, 'protect'))
            self.assertIn(unit.unit_id, board.units)
            self.assertEqual(unit.current_hp, hp)
            self.assertFalse(unit.has_status('剧毒计数点'))
            if clone_case:
                self.assertIn(actor, board.destroyed_units)
                self.assertEqual(actor.current_hp, 0)
                self.assertTrue(origin.alive)
            else:
                self.assertEqual(actor.current_hp, 1)
                self.assertTrue(actor.has_status('剧毒计数点'))
            outcome['enemy_clone' if clone_case else 'ally_summon'] = dict(
                incoming=incoming, actor_hp=actor.current_hp, body_hp=unit.current_hp)
        atomic_json(Path('outcome.json'), outcome)

    def standard_light_wall_saves_the_actual_recipient_on_a_signed_enemy_chain(self):
        actor, ally, enemy, bystander = [create_hero(code, side) for code, side in (
            ('excel_r180', 1), ('elite_soldier', 1), ('bard', 2), ('elite_soldier', 1))]
        board = self.make_board([(actor, 4, 5), (ally, 8, 5), (enemy, 8, 4), (bystander, 4, 7)], (enemy, actor, ally))
        actor.current_mana, ally.current_hp, enemy.base_stats.attack = 2, 0.25, 10
        incoming = self.attack(enemy, ally)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(actor.get_skill('light_wall').chain_speed, 2)
        control = dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall', target_unit_ids=[ally.unit_id])
        with self.assertRaises(core.ActionError):
            board.perform_action(dict(control, target_unit_ids=[bystander.unit_id]))
        self.assertEqual(actor.current_mana, 2)
        self.save_board(board, actor, '30单位，四格范边界的直线队友受致命攻击，矢一有实际光墙窗口')
        skip = self.restore()
        self.settle(skip)
        self.assertNotIn(ally.unit_id, skip.units)

        def apply(world, command):
            source, friend = (world.get_unit(unit.unit_id) for unit in (actor, ally))
            self.assertEqual((command['action_code'], command['target_unit_ids']), ('light_wall', [friend.unit_id]))
            self.play(world, command)
            actual = (source.current_mana, friend.current_hp, friend.total_shields())
            self.assertEqual(actual, (1, 0.25, 0))
            return actual

        expected = apply(board, control)
        world = self.restore()
        source = world.get_unit(actor.unit_id)
        options = world.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(world, source, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=control, standard=chosen, result=expected))
        self.assertIsNotNone(chosen)
        self.assertEqual(apply(world, chosen), expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                    candidates=len(options), seed=self.audit_spec['seed'], verified_components=['light_wall'],
                    choice=chosen, samples_wall_cpu_ms=[elapsed], selection='真实四格直线友军光墙连锁'))

    def light_wall_geometry_funding_self_and_unused_shield_expiry(self):
        for position, mana in ((core.Position(9, 5), 1), (core.Position(7, 6), 1), (core.Position(8, 5), 0.5)):
            actor, ally, enemy = [create_hero(code, side) for code, side in (
                ('excel_r180', 1), ('elite_soldier', 1), ('bard', 2))]
            board = self.make_board([(actor, 4, 5), (ally, position.x, position.y), (enemy, position.x, position.y - 1)],
                                    (enemy, actor))
            actor.current_mana, ally.current_hp, enemy.base_stats.attack = mana, 0.25, 10
            board.perform_action(self.attack(enemy, ally))
            self.assertNotIn('light_wall', [action['action_code'] for action in board.reaction_snapshot_for(actor)['actions']])
            self.settle(board)
            self.assertEqual(actor.current_mana, mana)
            self.assertNotIn(ally.unit_id, board.units)

        actor, enemy = create_hero('excel_r180', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 4, 5), (enemy, 5, 5)], (enemy, actor))
        actor.current_hp, actor.current_mana, enemy.base_stats.attack = 0.25, 1, 10
        board.perform_action(self.attack(enemy, actor))
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.play(board, dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall',
                              target_unit_ids=[actor.unit_id]))
        self.assertEqual((actor.current_hp, actor.current_mana, actor.total_shields()), (0.25, 0, 0))

        actor, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r180', 1), ('excel_r164', 1), ('excel_r165', 2)))
        board = self.make_board([(actor, 5, 5), (ally, 7, 5), (enemy, 10, 5)], (enemy, actor, ally))
        actor.current_mana, ally.current_mana = 1, 1
        incoming = self.skill(enemy, 'remote_dragon_breath', cells=[dict(x=x, y=y) for x in (7, 8) for y in (5, 6)])
        board.perform_action(incoming)
        evasion = dict(type='chain_react', unit_id=ally.unit_id, action_code='evasion', x=6, y=5)
        light_wall = dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall', target_unit_ids=[ally.unit_id])
        health = ally.current_hp
        commands = {actor.unit_id: light_wall, ally.unit_id: evasion}
        response_order = []
        while commands:
            self.assertIsNotNone(board.pending_chain)
            responder = board.pending_chain.current_unit_id()
            self.assertIn(responder, commands)
            command = commands.pop(responder)
            response_order.append(command['action_code'])
            board.perform_action(command)
        self.settle(board)
        self.assertTrue(any(f'{ally.name} 获得了 1 层临时护盾' in log for log in board.logs))
        self.assertEqual((ally.position, ally.current_hp, ally.total_shields(), actor.current_mana),
                         (core.Position(6, 5), health, 0, 0))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, evasion=evasion, light_wall=light_wall,
                    response_order=response_order, outside_line_or_range_and_unfunded_rejected=True,
                    self_protection=True, shield_after=0))

    def observe_two_light_wall_targets_in_the_same_formal_pierce_chain(self):
        actor, first, second, enemy = [create_hero(code, side) for code, side in (
            ('excel_r180', 1), ('elite_soldier', 1), ('elite_soldier', 1), ('excel_r164', 2))]
        board = self.make_board([(actor, 5, 3), (first, 5, 4), (second, 6, 4), (enemy, 7, 4)], (enemy, actor))
        first.current_hp = second.current_hp = 0.25
        actor.current_mana, enemy.base_stats.attack = 2, 10
        incoming = self.skill(enemy, 'pierce', cells=[dict(x=x, y=4) for x in (6, 5)])
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        chosen = dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall',
                      target_unit_ids=[first.unit_id, second.unit_id])
        self.save_board(board, actor, '穿刺同时威胁两名范内直线友军，记录现有光墙能否一次保护两者')
        self.play(board, chosen)
        self.assertEqual((actor.current_mana, first.current_hp, second.current_hp,
                          first.total_shields(), second.total_shields()), (0, 0.25, 0.25, 0, 0))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, one_wall=chosen, mana_before=2,
                    mana_after=actor.current_mana, surviving_targets=[first.unit_id, second.unit_id]))
