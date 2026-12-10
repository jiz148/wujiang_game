"""R209 actual thirty-unit manual and complete Standard native skill choices."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import MagicImmunityStatus
from wujiang.tactical.heroes.dragon_right_eye import HeavenEyeStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


Position = core.Position


class KotaroChoices(MirrorCommonAudit):
    def board(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        for i in range(30 - len(board.all_units())):
            board.add_unit(create_hero('bard', 1), Position(1 + i % 13, 12 + i // 13))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.settle(board)
        self.assertIs(board.current_turn_unit(), order[0])
        self.assertEqual(len(board.all_units()), 30)
        return board

    @staticmethod
    def strike(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def standard(self, board, owner):
        before = random.getstate(), board.chess_rng.getstate()
        seen = []
        with prediction_observer(seen.append):
            move, chosen = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
        self.assertEqual((random.getstate(), board.chess_rng.getstate()), before)
        self.assertIn(chosen, (None, owner))
        candidates = [row['actions'] for record in seen for row in record['candidates'] if row['actor'] == owner.unit_id]
        return move, candidates[-1] if candidates else []

    def compare(self, board, owner, manual, finish, **details):
        expected = finish(board, manual, False)
        trial = self.restore()
        chosen, candidates = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=manual, manual_result=expected, standard=chosen, relevant_candidates=candidates, **details)
        actual = finish(trial, chosen, True)
        self.evidence(manual=manual, manual_result=expected, standard=chosen, standard_result=actual,
                      relevant_candidates=candidates, **details)
        self.assertEqual(actual, expected)
        return chosen, candidates

    def status_trigger(self, board, choice, candidates, sample, component, label, **details):
        count = sum(row['payload'].get('skill_code') == choice['skill_code'] for row in candidates)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], candidates=count, choice=choice, samples_wall_cpu_ms=[sample],
                    verified_components=[component], selection=label, **details))

    @staticmethod
    def stats(unit):
        return tuple(unit.stat(key) for key in ('attack', 'defense', 'speed'))

    def standard_uses_fan_tian_gate_on_the_real_ally_rider_then_six_blade_hits_harder(self):
        owner, ally, namesake, witness = [create_hero(code, side) for code, side in
                                          (('excel_r209', 1), ('masamune', 1), ('masamune', 2), ('bard', 2))]
        board = self.board([(owner, 7, 4), (ally, 8, 4), (namesake, 14, 5), (witness, 9, 6)],
                           (owner, ally, namesake, witness))
        owner.cannot_move = True
        witness.current_hp = witness.max_health = 6
        witness.base_stats.defense, witness.current_mana = 3, 0
        code = 'kotaro_fantian_gate'
        skill = owner.get_skill(code)
        hand = self.skill(owner, code, target_unit_id=ally.unit_id)
        wrong = self.skill(owner, code, target_unit_id=namesake.unit_id)
        self.assertTrue(skill.can_use(board, owner, hand)[0])
        self.assertFalse(skill.can_use(board, owner, wrong)[0])
        self.assertIsNotNone(board.mounted_unit_for(ally))
        initial = self.stats(ally)
        self.assertTrue(board.unit_target_in_range_and_line(owner, ally, owner.targeting_range()))
        self.assertFalse(board.unit_target_in_range_and_line(owner, namesake, owner.targeting_range()))
        self.save_board(board, owner, '两阵营各有真天位骑士。范内己方骑士得到支援后，六刀流保攻并实际多伤。')

        def follow(world, lifted):
            rider, target = [world.get_unit(unit.unit_id) for unit in (ally, witness)]
            self.advance(world, rider)
            self.play(world, self.skill(rider, 'mounted_leap', x=8, y=7))
            self.assertIsNone(world.mounted_unit_for(rider))
            self.play(world, self.skill(rider, 'six_blade_style'))
            expected_attack = initial[0] + 1 if lifted else initial[0] - 1
            self.assertEqual((rider.stat('attack'), rider.attack_actions_per_turn()), (expected_attack, 6))
            self.play(world, self.strike(rider, target) | {'choice_code': 'up_right', **target.position.to_dict()})
            return target.current_hp

        unbuffed = follow(self.restore(), False)
        standard_sample = []

        def finish(world, action, automatic):
            source, rider = [world.get_unit(unit.unit_id) for unit in (owner, ally)]
            mount = world.mounted_unit_for(rider)
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('target_unit_id')),
                             ('skill', code, rider.unit_id))
            if automatic:
                wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            rider_stats = self.stats(rider)
            if automatic:
                standard_sample.extend(((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000))
            self.assertEqual(rider_stats, tuple(value + 1 for value in initial))
            self.assertTrue(rider.has_status('樊天门'))
            self.assertFalse(mount.has_status('樊天门'))
            self.assertFalse(world.get_unit(namesake.unit_id).has_status('樊天门'))
            self.assertEqual(source.get_skill(code).uses_this_battle, 1)
            hp = follow(world, True)
            self.assertLess(hp, unbuffed)
            return dict(rider_stats=self.stats(rider), actual_six_slots=rider.attack_actions_per_turn(),
                        actual_enemy_hp=hp, unbuffed_hp=unbuffed, mount_did_not_receive=True)

        chosen, candidates = self.compare(board, owner, hand, finish, out_of_range_namesake_rejected=True)
        self.status_trigger(board, chosen, candidates, standard_sample, 'FanTianGateStatus',
                            '标准选招后的正式樊天门及骑士三属性实时读值')

    def select_eye_trait(self, board, owner, activation, *, trait_name=None):
        board.perform_action(activation)
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_option_selection', owner.unit_id))
        labels = prompt['choice_context']['option_labels']
        if trait_name is None:
            answer = ai.choose_damage_choice_action(board)
        else:
            index = next(key for key, result in labels.items() if result == trait_name)
            answer = dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=index)
        self.assertIn(answer['target_unit_id'], labels)
        self.play(board, answer)
        status = owner.get_status('天眼借特性')
        self.assertIsInstance(status, HeavenEyeStatus)
        self.assertEqual((status.borrowed.name, status.borrowed.owner), (labels[answer['target_unit_id']], owner))
        return status

    def standard_heaven_eye_freely_chooses_and_uses_lifesteal_instead_of_an_irrelevant_trait(self):
        owner, donor, near, weak_donor = [create_hero(code, side) for code, side in
                                          (('excel_r209', 1), ('excel_r208', 2), ('bard', 2), ('bard', 2))]
        board = self.board([(owner, 5, 5), (donor, 12, 9), (near, 8, 5), (weak_donor, 13, 4)],
                           (owner, near, weak_donor, donor))
        owner.current_hp = 0.25
        near.current_hp = near.max_health = 8
        near.base_stats.defense, near.current_mana = 3, 0
        code = 'kotaro_heaven_eye'
        hand = self.skill(owner, code, target_unit_id=donor.unit_id)
        self.assertNotIn(near.unit_id, board.basic_attack_target_ids_for_payload(owner))
        self.save_board(board, owner, '公开敌将两种源特性。当前没有普攻，借攻击吸血后普通走近无连锁对手，真伤能救残血本体。')

        standard_activation_sample = []
        standard_attack_sample = []

        def attack_after_copy(world, source, *, measure=False):
            target = world.get_unit(near.unit_id)
            self.play(world, self.move(source, 7, 5))
            if measure:
                wall, cpu = perf_counter(), process_time()
            self.play(world, self.strike(source, target))
            if measure:
                standard_attack_sample.extend(((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000))
            self.assertEqual(target.current_hp, 7.5)
            return source.current_hp

        control = self.restore()
        control_owner = control.get_unit(owner.unit_id)
        self.select_eye_trait(control, control_owner, hand, trait_name='伪神器不可连锁')
        self.assertEqual(attack_after_copy(control, control_owner), 0.25)

        def finish(world, chosen, automatic):
            source, original = [world.get_unit(unit.unit_id) for unit in (owner, donor)]
            self.assertEqual((chosen.get('type'), chosen.get('skill_code'), chosen.get('target_unit_id')),
                             ('skill', code, original.unit_id))
            original_names = [trait.name for trait in original.traits]
            if automatic:
                wall, cpu = perf_counter(), process_time()
            status = self.select_eye_trait(world, source, chosen, trait_name=None if automatic else '攻击吸血')
            if automatic:
                standard_activation_sample.extend(((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000))
            self.assertEqual((status.borrowed.name, status.duration), ('攻击吸血', 2))
            self.assertEqual([trait.name for trait in original.traits], original_names)
            self.assertEqual(attack_after_copy(world, source, measure=automatic), 0.5)
            self.assertEqual(source.get_skill(code).cooldown_remaining, 2)
            return dict(borrowed=status.borrowed.name, hp_after_real_attack=0.5, no_source_consumption=True)

        chosen, candidates = self.compare(board, owner, hand, finish, actual_other_trait_did_not_heal=True)
        self.status_trigger(board, chosen, candidates, standard_activation_sample, 'HeavenEyeStatus',
                            '标准选招后正式天眼及特性选择结算',
                            copied_trait='攻击吸血', actual_use_wall_cpu_ms=standard_attack_sample)

    def standard_retains_heaven_eye_for_the_useful_donor_revealed_next_turn(self):
        owner, dull, hidden = [create_hero(code, side) for code, side in
                               (('excel_r209', 1), ('bard', 2), ('excel_r208', 2))]
        board = self.board([(owner, 5, 5), (dull, 13, 4), (hidden, 7, 6)], (owner, dull, hidden))
        owner.cannot_move = True
        owner.current_hp, owner.max_health = 2, 2
        owner.current_mana = owner.max_mana()
        hidden.add_status(core.StatusEffect('隐身', duration=1, tick_scope='owner_turn_end'), source=hidden)
        code = 'kotaro_heaven_eye'
        skill = owner.get_skill(code)
        wrong = self.skill(owner, code, target_unit_id=dull.unit_id)
        future = self.skill(owner, code, target_unit_id=hidden.unit_id)
        hold = {'type': 'end_turn'}
        self.assertTrue(skill.can_use(board, owner, wrong)[0])
        self.assertFalse(skill.can_use(board, owner, future)[0])
        self.save_board(board, owner, '本人满血满魔，眼下唯一公开可借原地回复当轮无益。隐身敌在其后正式移动攻击并到期公开，可留给下轮改借。')

        def next_own(world, command):
            source, stranger = [world.get_unit(unit.unit_id) for unit in (owner, hidden)]
            if command.get('skill_code') == code:
                self.select_eye_trait(world, source, command, trait_name='原地回复')
            else:
                self.play(world, command)
            self.advance(world, stranger)
            self.play(world, self.move(stranger, 6, 5))
            self.play(world, self.strike(stranger, source))
            self.assertLess(source.current_hp, 2)
            self.advance(world, source)
            self.assertFalse(stranger.is_stealthed())
            available = source.get_skill(code).can_use(world, source, future)[0]
            if available:
                self.select_eye_trait(world, source, future, trait_name='攻击吸血')
            status = source.get_status('天眼借特性')
            return dict(available_after_reveal=available, next_trait=status.borrowed.name if status else None,
                        injury_from_enemy=source.current_hp < 2)

        wasted = next_own(self.restore(), wrong)
        self.assertEqual(wasted, dict(available_after_reveal=False, next_trait='原地回复', injury_from_enemy=True))
        expected = next_own(board, hold)
        self.assertEqual(expected, dict(available_after_reveal=True, next_trait='攻击吸血', injury_from_enemy=True))
        trial = self.restore()
        chosen, candidates = self.standard(trial, trial.get_unit(owner.unit_id))
        actual = next_own(trial, chosen)
        self.evidence(manual=hold, manual_result=expected, premature=wrong, premature_result=wasted,
                      standard=chosen, standard_result=actual, relevant_candidates=candidates)
        self.assertEqual(actual, expected)

    def standard_one_heart_blade_kills_the_hidden_double_immune_foe_ordinary_cannot_touch(self):
        owner, hidden, ordinary, reserve = [create_hero(code, side) for code, side in
                                             (('excel_r209', 1), ('bard', 2), ('bard', 2), ('bard', 2))]
        board = self.board([(owner, 5, 5), (hidden, 6, 5), (ordinary, 5, 6), (reserve, 12, 8)],
                           (owner, ordinary, hidden, reserve))
        owner.current_mana, owner.cannot_move = 0, True
        hidden.current_hp, hidden.base_stats.defense, hidden.current_mana = 0.5, 3, 2
        hidden.physical_immunity, hidden.shields = True, 2
        hidden.add_status(MagicImmunityStatus(source_name='双免对照'), source=hidden)
        hidden.add_status(core.StatusEffect('隐身'), source=hidden)
        ordinary.current_hp = ordinary.max_health = 8
        ordinary.physical_immunity, ordinary.magic_immunity, ordinary.current_mana = True, True, 0
        code = 'kotaro_one_heart_blade'
        hand = self.skill(owner, code, target_unit_id=hidden.unit_id)
        self.assertNotIn(hidden.unit_id, board.basic_attack_target_ids_for_payload(owner))
        self.assertTrue(owner.get_skill(code).can_use(board, owner, hand)[0])
        self.save_board(board, owner, '普通只声明可见的物免替代目标。范内半血隐身敌持双免双盾，一心一刀可无连锁击破。')

        control = self.restore()
        with self.assertRaises(core.ActionError):
            control.perform_action(self.strike(owner, hidden))
        self.play(control, self.strike(owner, ordinary))
        self.assertEqual(control.get_unit(ordinary.unit_id).current_hp, 8)

        def finish(world, picked, automatic):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((picked.get('type'), picked.get('skill_code'), picked.get('target_unit_id')),
                             ('skill', code, hidden.unit_id))
            world.perform_action(picked)
            self.assertIsNone(world.pending_chain)
            self.settle(world)
            self.assertNotIn(hidden.unit_id, world.units)
            self.assertEqual((source.current_mana, source.attacks_used, source.get_skill(code).cooldown_remaining),
                             (0, 0, 4))
            return dict(hidden_and_double_immune_defeated=True, no_enemy_chain=True, mana_fee=0,
                        ordinary_attacks_untouched=True, failed_ordinary_control=True)

        self.compare(board, owner, hand, finish)

    def standard_uses_the_real_optional_parry_twice_and_cannot_on_the_third_hit(self):
        owner, enemy = [create_hero(code, side) for code, side in (('excel_r209', 1), ('bard', 2))]
        board = self.board([(owner, 5, 5), (enemy, 6, 5)], (enemy, owner))
        owner.current_hp, owner.max_health, owner.current_mana = 1.5, 2, 0
        enemy.base_stats.attack, enemy.current_mana, enemy.base_attack_actions_per_turn = 8, 0, 3
        code = 'kotaro_parry'
        incoming = self.strike(enemy, owner)
        hand = dict(type='chain_react', unit_id=owner.unit_id, action_code=code)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.save_board(board, owner, '敌军同一轮三次真普攻。可选龙眼挡开前两次，第三次不得再挡；跳过本次当场受伤。')

        skipped = self.restore()
        self.settle(skipped)
        self.assertEqual(skipped.get_unit(owner.unit_id).current_hp, 0.5)

        def finish(world, first, automatic):
            source = world.get_unit(owner.unit_id)
            parry = source.get_skill(code)
            self.assertIsNotNone(first)
            self.assertEqual((first.get('type'), first.get('action_code'), first.get('unit_id')),
                             ('chain_react', code, source.unit_id))
            self.play(world, first)
            self.assertEqual((source.current_hp, parry.uses_in_enemy_turn), (1.5, 1))
            self.assertIsNone(source.get_status('龙眼挡开'))
            world.perform_action(incoming)
            other = ai.choose_chain_reaction(world, source, world.reaction_snapshot_for(source)['actions'],
                                             'standard') if automatic else hand
            self.assertIsNotNone(other)
            self.assertEqual(other.get('action_code'), code)
            self.play(world, other)
            self.assertEqual((source.current_hp, parry.uses_in_enemy_turn), (1.5, 2))
            world.perform_action(incoming)
            options = world.reaction_snapshot_for(source)['actions'] if world.pending_chain else []
            self.assertNotIn(code, {option['action_code'] for option in options})
            self.settle(world)
            self.assertEqual((source.current_hp, parry.uses_in_enemy_turn), (0.5, 2))
            return dict(first_two_hp=1.5, third_hp=0.5, optional_skip_took_hp=1, two_reactions_used=True)

        expected = finish(board, hand, False)
        trial = self.restore()
        actor = trial.get_unit(owner.unit_id)
        options = trial.reaction_snapshot_for(actor)['actions']
        start_wall, start_cpu = perf_counter(), process_time()
        selection = ai.choose_chain_reaction(trial, actor, options, 'standard')
        elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        self.evidence(manual=hand, manual_result=expected, standard=selection, presented_options=options)
        actual = finish(trial, selection, True)
        self.evidence(manual=hand, manual_result=expected, standard=selection, standard_result=actual)
        self.assertEqual(actual, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=selection, samples_wall_cpu_ms=[elapsed],
                    verified_components=['kotaro_parry', 'KotaroParryTrait'],
                    selection='完整标准在真普攻连锁中选择可选挡开，两次挡后第三击仍伤血'))
