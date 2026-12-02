"""R181 clan range and lethal substitution with true recipients and choices."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_spear_left_traits import SpearLeftTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.corpse_knight import CorpseSoldier
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class IroClanAudit(SpearLeftTraitsAudit):
    def real_clan_range_enables_the_standard_two_cell_basic_and_does_not_stack(self):
        actor, target, origin = [create_hero(code, side) for code, side in (
            ('excel_r181', 1), ('bard', 2), ('bard', 2))]
        origin.name = '远处敌侧紫炎'
        board = self.make_board([(actor, 5, 5), (target, 7, 5), (origin, 14, 4)], (actor, target, origin))
        self.trim_background(board)
        target.current_mana, target.current_hp = 0, 0.25
        strike = self.attack(actor, target)
        self.assertEqual(actor.targeting_range(), 1)
        with self.assertRaises(core.ActionError):
            board.perform_action(strike)
        self.assertEqual((actor.attacks_used, target.current_hp), (0, 0.25))
        summon = CorpseSoldier(1, actor.unit_id)
        summon.name = '六武冢召唤物'
        board.summon_unit(summon, core.Position(10, 10), summoner=actor)
        self.assertEqual((board.distance_between_units(actor, summon), actor.targeting_range()), (5, 2))
        actor.current_mana, actor.cannot_move = 0, True
        actor.get_skill('iro_eye').cooldown_remaining = 2
        self.save_board(board, actor, '30单位：角落同族召唤物使伊郎真正够到相距两格的残血原目标')
        self.play(board, strike)
        self.assertNotIn(target.unit_id, board.units)
        trial = self.restore()
        owner = trial.get_unit(actor.unit_id)
        chosen, _ = self.standard_turn(trial, owner)
        atomic_json(Path('outcome.json'), dict(hand=strike, standard=chosen, signed_range=actor.targeting_range()))
        self.assertEqual((chosen.get('type'), chosen.get('target_unit_id')), ('attack', target.unit_id))
        self.play(trial, chosen)
        self.assertNotIn(target.unit_id, trial.units)

        clone = StandardCloneSummon(2, origin)
        board.summon_unit(clone, core.Position(10, 5), summoner=origin)
        self.assertEqual((clone.is_clone, clone.player_id, board.distance_between_units(actor, clone), actor.targeting_range()),
                         (True, 2, 5, 2))
        actor.cannot_move = False
        self.advance(board, actor)
        self.play(board, self.move(actor, 4, 5))
        self.assertEqual((board.distance_between_units(actor, summon), board.distance_between_units(actor, clone),
                          actor.targeting_range()), (6, 6, 1))
        atomic_json(Path('outcome.json'), dict(hand=strike, standard=chosen, target_defeated=True,
                    one_matching_range=2, two_matching_range=2, out_of_range=actor.targeting_range()))

    def iro_guard_board(self, *, enemy=False, hp=0.25, guard_hp=2, shield=False, named=True, far=False):
        side = 2 if enemy else 1
        actor, attacker, victim = [create_hero(code, owner) for code, owner in (
            ('excel_r181', 1), ('excel_r283', 3 - side), ('bard', side))]
        if named:
            victim.name = '战线紫炎'
        x = 11 if far else 10
        board = self.make_board([(actor, 5, 5), (attacker, x + 1, 5), (victim, x, 5)], (attacker, actor, victim))
        actor.max_health, actor.current_hp = 2, guard_hp
        attacker.current_mana, attacker.base_stats.attack = 0, 5
        victim.max_health, victim.current_hp, victim.current_mana, victim.shields = max(1, hp), hp, 0, int(shield)
        incoming, prompt = self.real_lethal_window(board, attacker, victim)
        return board, actor, victim, incoming, prompt

    def standard_rescues_the_named_ally_and_redirects_full_health_loss_and_poison(self):
        board, actor, ally, incoming, prompt = self.iro_guard_board()
        self.assertIsNotNone(prompt)
        self.assertEqual((board.distance_between_units(actor, ally), actor.targeting_range(), prompt['unit_id'],
                          prompt['choice_context']['target_unit_id'], prompt['choice_context']['damage']),
                         (5, 2, actor.unit_id, ally.unit_id, 1))
        self.save_board(board, actor, '30单位，五格同族友军将被带毒普攻击破，伊郎可以安全代受')
        declined = self.restore()
        self.play(declined, self.choice(actor, 'decline'))
        self.assertNotIn(ally.unit_id, declined.units)

        def protect(world, action):
            owner, friend = (world.get_unit(unit.unit_id) for unit in (actor, ally))
            self.play(world, action)
            self.assertEqual((owner.current_hp, friend.current_hp), (1, 0.25))
            self.assertTrue(owner.has_status('剧毒计数点'))
            self.assertFalse(friend.has_status('剧毒计数点'))

        hand = self.choice(actor, 'protect')
        protect(board, hand)
        trial = self.restore()
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_damage_choice_action(trial)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, hand=hand, standard=chosen, declined_fatal=True))
        self.assertEqual(chosen, hand)
        protect(trial, chosen)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(trial.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(prompt['options']), verified_components=['IroClanGuardTrait'],
                    choice=chosen, samples_wall_cpu_ms=[elapsed], selection='同族代受真实可选，标准AI安全保全友军'))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, hand=hand, standard=chosen, declined_fatal=True,
                    actor_hp=1, ally_hp=0.25, poison_only_on_actor=True))

    def clan_guard_requires_a_real_fatal_hit_and_standard_declines_enemy_or_self_sacrifice(self):
        for kwargs, hp in ((dict(hp=2), 1), (dict(shield=True), 0.25), (dict(named=False), 0), (dict(far=True), 0)):
            _, actor, target, _, prompt = self.iro_guard_board(**kwargs)
            self.assertIsNone(prompt)
            self.assertEqual((actor.current_hp, target.current_hp), (2, hp))

        outcomes = {}
        for enemy, hp in ((True, 2), (False, 0.5)):
            board, actor, target, incoming, prompt = self.iro_guard_board(enemy=enemy, guard_hp=hp)
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['choice_context']['target_unit_id'], actor.targeting_range()), (target.unit_id, 2))
            self.save_board(board, actor, '真实代受可选。对照替敌人承伤，或以伊郎阵亡换取较低价值友军存活')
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
            outcomes['enemy' if enemy else 'sacrifice'] = dict(incoming=incoming, standard=chosen,
                    actor_hp=actor.current_hp, hand_target_hp=0.25, manual_guard_dies=not enemy)
        atomic_json(Path('outcome.json'), outcomes)

    def named_summon_and_opposing_clone_give_range_and_transfer_real_lethal_results(self):
        report = {}
        for clone_case in (False, True):
            actor, attacker, source = [create_hero(code, side) for code, side in (
                ('excel_r181', 1), ('excel_r283', 1 if clone_case else 2), ('bard', 2))]
            source.name = '敌侧紫炎'
            board = self.make_board([(actor, 5, 5), (attacker, 11, 10), (source, 14, 4)], (attacker, actor, source))
            self.trim_background(board)
            self.assertEqual(actor.targeting_range(), 1)
            if clone_case:
                body, owner = StandardCloneSummon(2, source), source
            else:
                body, owner = CorpseSoldier(1, actor.unit_id), actor
                body.name = '六武冢召唤物'
            board.summon_unit(body, core.Position(10, 10), summoner=owner)
            self.assertEqual((body.is_summon, body.is_clone, body.player_id, body.summoner_id),
                             (True, clone_case, owner.player_id, owner.unit_id))
            self.assertIn('紫炎' if clone_case else '六武冢', body.name)
            self.assertEqual((board.distance_between_units(actor, body), actor.targeting_range()), (5, 2))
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
                self.assertTrue(source.alive)
            else:
                self.assertEqual(actor.current_hp, 1)
                self.assertTrue(actor.has_status('剧毒计数点'))
            report['opposing_clone' if clone_case else 'allied_summon'] = dict(incoming=incoming,
                    body_hp=body.current_hp, actor_hp=actor.current_hp, range_with_named_body=2)
        atomic_json(Path('outcome.json'), report)
