"""R184's real lethal rescue by the original or one of its own clones."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_spear_left_traits import SpearLeftTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.corpse_knight import CorpseSoldier
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AshigaruGuardAudit(SpearLeftTraitsAudit):
    def signed_native_clones_offer_sacrifice_and_standard_uses_one_to_save_the_ally(self):
        actor, friend, enemy = [create_hero(code, side) for code, side in (
            ('excel_r184', 1), ('bard', 1), ('excel_r283', 2))]
        friend.name = '前线六武冢'
        board = self.make_board([(actor, 5, 5), (friend, 10, 5), (enemy, 11, 5)], (actor, enemy, friend))
        actor.max_health = actor.current_hp = 2
        actor.base_stats.defense = 10
        cast = self.skill(actor, 'ashigaru_six_clones', cells=[dict(x=x, y=y) for x, y in (
            (5, 3), (5, 4), (5, 6), (5, 7), (6, 4), (6, 6))])
        self.play(board, cast)
        own = [u for u in board.all_units() if u.is_clone and u.summoner_id == actor.unit_id]
        self.assertEqual(len(own), 6)
        self.assertTrue(all(unit.player_id == actor.player_id for unit in own))
        original = StandardCloneSummon(friend.player_id, friend)
        hostile = StandardCloneSummon(enemy.player_id, enemy)
        summon = CorpseSoldier(actor.player_id, actor.unit_id)
        for body, spot, source in ((original, (10, 8), friend), (hostile, (11, 8), enemy), (summon, (7, 7), actor)):
            board.summon_unit(body, core.Position(*spot), summoner=source)
        for x in range(1, 10):
            spare = next(unit for unit in board.all_units() if unit.position == core.Position(x, 12))
            board.remove_unit(spare)
        friend.current_hp, friend.current_mana = 0.25, 0
        enemy.base_stats.attack, enemy.current_mana = 5, 0
        self.assertLessEqual(board.distance_between_units(actor, friend), 5)
        self.advance(board, enemy)
        for body in own:
            body.max_health = body.current_hp = 3
            body.shields = 1
        incoming, prompt = self.real_lethal_window(board, enemy, friend)
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['unit_id'], prompt['choice_context']['target_unit_id'], prompt['choice_context']['damage']),
                         (actor.unit_id, friend.unit_id, 1))
        clone_ids = {unit.unit_id for unit in own}
        self.assertCountEqual(prompt['options'], {'protect', *clone_ids})
        self.save_board(board, actor, '30单位，足轻正式召出的六具普通分身可替死，另外三种实体没有这个资格')
        for rejected in (original, hostile, summon):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.choice(actor, rejected.unit_id))
        self.assertEqual(friend.current_hp, 0.25)

        refusal = self.restore()
        self.play(refusal, self.choice(actor, 'decline'))
        self.assertNotIn(friend.unit_id, refusal.units)
        fallback = self.restore()
        self.play(fallback, self.choice(actor, 'protect'))
        owner, kept = (fallback.get_unit(unit.unit_id) for unit in (actor, friend))
        self.assertEqual((owner.stat('defense'), owner.current_hp, kept.current_hp), (10, 1, 0.25))
        self.assertTrue(owner.has_status('剧毒计数点'))
        self.assertFalse(kept.has_status('剧毒计数点'))
        self.assertTrue(clone_ids <= fallback.units.keys())

        def sacrifice(world, action):
            chosen_id = action.get('target_unit_id')
            self.assertIn(chosen_id, clone_ids)
            donor = world.get_unit(chosen_id)
            self.assertEqual((donor.current_hp, donor.total_shields()), (3, 1))
            self.play(world, action)
            owner, saved = (world.get_unit(unit.unit_id) for unit in (actor, friend))
            self.assertIn(donor, world.destroyed_units)
            self.assertEqual((donor.current_hp, owner.current_hp, saved.current_hp), (0, 2, 0.25))
            self.assertFalse(saved.has_status('剧毒计数点'))
            self.assertFalse(owner.has_status('剧毒计数点'))
            self.assertEqual(clone_ids - world.units.keys(), {donor.unit_id})
            self.assertTrue({original.unit_id, hostile.unit_id, summon.unit_id} <= world.units.keys())
            return dict(removed_clone=chosen_id, guard_hp=owner.current_hp, saved_hp=saved.current_hp)

        manual = self.choice(actor, own[0].unit_id)
        manual_result = sacrifice(board, manual)
        trial = self.restore()
        units = len(trial.all_units())
        wall, cpu = perf_counter(), process_time()
        standard = ai.choose_damage_choice_action(trial)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(split=cast, incoming=incoming, offered=prompt['options'],
                    manual=manual_result, standard_choice=standard))
        standard_result = sacrifice(trial, standard)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units, candidates=len(prompt['options']),
                    seed=self.audit_spec['seed'], choice=standard, verified_components=['AshigaruGuardTrait'],
                    samples_wall_cpu_ms=[elapsed], selection='真实致命提示的七个选项中，标准AI牺牲自己一具普通分身'))
        first_donor = standard_result['removed_clone']
        second, next_prompt = self.real_lethal_window(trial, enemy, friend)
        self.assertIsNotNone(next_prompt)
        living = clone_ids - {first_donor}
        self.assertCountEqual(next_prompt['options'], {'protect', *living})
        with self.assertRaises(core.ActionError):
            trial.perform_action(self.choice(actor, first_donor))
        second_donor = min(living)
        self.play(trial, self.choice(actor, second_donor))
        self.assertNotIn(second_donor, trial.units)
        self.assertEqual((trial.get_unit(actor.unit_id).current_hp, trial.get_unit(friend.unit_id).current_hp), (2, 0.25))
        atomic_json(Path('outcome.json'), dict(split=cast, incoming=incoming, offered=prompt['options'],
                    manual=manual_result, standard_choice=standard, standard=standard_result,
                    protect_damage=1, protect_poison_to_owner=True, refusal_fatal=True,
                    followup=second, followup_options=next_prompt['options'], second_donor=second_donor))

    def bare_guard_board(self, *, enemy_target=False, hp=0.25, shield=False, named=True, far=False):
        side = 2 if enemy_target else 1
        actor, attacker, victim = [create_hero(code, team) for code, team in (
            ('excel_r184', 1), ('excel_r283', 3 - side), ('bard', side))]
        if named:
            victim.name = '前线紫炎'
        x = 11 if far else 10
        board = self.make_board([(actor, 5, 5), (attacker, x + 1, 5), (victim, x, 5)], (attacker, actor, victim))
        actor.current_hp = actor.max_health = 2
        attacker.base_stats.attack, attacker.current_mana = 5, 0
        victim.max_health, victim.current_hp, victim.current_mana, victim.shields = max(1, hp), hp, 0, int(shield)
        return board, actor, attacker, victim

    def without_clones_standard_takes_the_real_safe_fallback_hit(self):
        board, actor, attacker, ally = self.bare_guard_board()
        incoming, prompt = self.real_lethal_window(board, attacker, ally)
        self.assertIsNotNone(prompt)
        self.assertEqual((board.distance_between_units(actor, ally), prompt['unit_id'], prompt['options']),
                         (5, actor.unit_id, ['protect']))
        self.save_board(board, actor, '30单位，无分身时仍能由足轻自身安全代受，族人在五格边界')

        def accept(world, action):
            self.play(world, action)
            owner, friend = (world.get_unit(unit.unit_id) for unit in (actor, ally))
            self.assertEqual((owner.current_hp, friend.current_hp), (1, 0.25))
            self.assertTrue(owner.has_status('剧毒计数点'))
            self.assertFalse(friend.has_status('剧毒计数点'))

        manual = self.choice(actor, 'protect')
        accept(board, manual)
        trial = self.restore()
        standard = ai.choose_damage_choice_action(trial)
        self.assertEqual(standard, manual)
        accept(trial, standard)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=manual, standard=standard,
                    owner_hp=1, friend_hp=0.25, only_owner_poisoned=True))

    def checks_real_fatality_and_range_and_declines_rescuing_the_named_enemy(self):
        for params, hp in ((dict(hp=2), 1), (dict(shield=True), 0.25), (dict(named=False), 0), (dict(far=True), 0)):
            board, actor, attacker, victim = self.bare_guard_board(**params)
            _, prompt = self.real_lethal_window(board, attacker, victim)
            self.assertIsNone(prompt)
            self.assertEqual((actor.current_hp, victim.current_hp), (2, hp))

        board, actor, enemy, victim = self.bare_guard_board(enemy_target=True)
        self.trim_background(board)
        clone = StandardCloneSummon(actor.player_id, actor)
        board.summon_unit(clone, core.Position(6, 6), summoner=actor)
        incoming, prompt = self.real_lethal_window(board, enemy, victim)
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['unit_id'], prompt['choice_context']['target_unit_id']), (actor.unit_id, victim.unit_id))
        self.assertCountEqual(prompt['options'], ['protect', clone.unit_id])
        self.save_board(board, actor, '30单位，同名敌方可以手动救援，但标准应保留自己和分身')
        hand = self.restore()
        self.play(hand, self.choice(actor, clone.unit_id))
        self.assertNotIn(clone.unit_id, hand.units)
        self.assertEqual((hand.get_unit(actor.unit_id).current_hp, hand.get_unit(victim.unit_id).current_hp), (2, 0.25))
        standard = ai.choose_damage_choice_action(board)
        self.assertEqual(standard, self.choice(actor, 'decline'))
        self.play(board, standard)
        self.assertNotIn(victim.unit_id, board.units)
        self.assertIn(clone.unit_id, board.units)
        self.assertEqual(actor.current_hp, 2)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual_enemy_saved=True, standard=standard,
                    standard_enemy_destroyed=True, clone_retained=True))

    def actual_named_summon_or_clone_can_be_saved_and_the_target_cannot_sacrifice_itself(self):
        data = {}
        for variant in ('summon', 'enemy_clone', 'own_clone'):
            actor, attacker, origin = [create_hero(code, side) for code, side in (
                ('excel_r184', 1), ('excel_r283', 1 if variant == 'enemy_clone' else 2), ('bard', 2))]
            origin.name = '敌侧紫炎'
            board = self.make_board([(actor, 5, 5), (attacker, 11, 10), (origin, 14, 4)], (attacker, actor, origin))
            actor.max_health = actor.current_hp = 2
            attacker.base_stats.attack, attacker.current_mana = 3, 0
            sacrifice = StandardCloneSummon(1, actor)
            board.summon_unit(sacrifice, core.Position(6, 7), summoner=actor)
            if variant == 'summon':
                recipient, source = CorpseSoldier(1, actor.unit_id), actor
                recipient.name = '六武冢召唤物'
            else:
                source = origin if variant == 'enemy_clone' else actor
                recipient = StandardCloneSummon(source.player_id, source)
            board.summon_unit(recipient, core.Position(10, 10), summoner=source)
            self.assertEqual((recipient.is_summon, recipient.is_clone, recipient.player_id, recipient.summoner_id),
                             (True, variant != 'summon', source.player_id, source.unit_id))
            self.assertEqual(board.distance_between_units(actor, recipient), 5)
            recipient.current_hp = before = 0.25 if variant == 'summon' else 1
            incoming, prompt = self.real_lethal_window(board, attacker, recipient)
            self.assertIsNotNone(prompt)
            ctx = prompt['choice_context']
            self.assertEqual((prompt['unit_id'], ctx['target_unit_id'], ctx['clone_destruction']),
                             (actor.unit_id, recipient.unit_id, variant != 'summon'))
            self.assertCountEqual(prompt['options'], ['protect', sacrifice.unit_id])
            with self.assertRaises(core.ActionError):
                board.perform_action(self.choice(actor, recipient.unit_id))
            self.play(board, self.choice(actor, sacrifice.unit_id))
            self.assertIn(sacrifice, board.destroyed_units)
            self.assertTrue(recipient.alive)
            self.assertEqual((actor.current_hp, recipient.current_hp), (2, before))
            self.assertFalse(recipient.has_status('剧毒计数点'))
            data[variant] = dict(incoming=incoming, selected=sacrifice.unit_id, guarded=recipient.unit_id,
                                 guard_hp=actor.current_hp, guarded_hp=recipient.current_hp)
        atomic_json(Path('outcome.json'), data)
