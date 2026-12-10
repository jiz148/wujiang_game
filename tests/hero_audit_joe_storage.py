"""R217 native storage, Touchdown, and paid replay through real declarations."""
from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class JoeStorageAudit(LucunChoices):
    @staticmethod
    def stored(joe):
        return joe.get_skill('joe_touchdown')

    @staticmethod
    def visible_codes(board, joe):
        preview = joe.get_skill('joe_touchdown').preview(board, joe)
        return [skill['code'] for row in preview['selection']['targets'] for skill in row['skills']]

    def release(self, joe, code, **inner):
        return self.skill(joe, 'joe_touchdown', mimic_skill_code=code, copied_payload=inner)

    def active_mana_is_captured_but_same_side_true_instant_pain_sharing_still_hits(self):
        joe, giver, instant, enemy = (create_hero(code, side) for code, side in (
            ('excel_r217', 1), ('excel_r063', 1), ('excel_r289', 1), ('bard', 2)))
        board = self.board([(joe, 5, 5), (giver, 4, 5), (instant, 5, 4), (enemy, 12, 10)],
                           (giver, instant, enemy, joe))
        joe.current_mana, giver.current_mana = 1, 2
        joe.current_hp, joe.max_health, instant.current_hp, instant.max_health = 6, 8, 2, 8
        active = self.skill(giver, 'add_mana', target_unit_id=joe.unit_id)
        swift = self.skill(instant, 'meteor_equal_pain', target_unit_id=joe.unit_id)
        self.assertEqual((giver.get_skill('add_mana').timing, instant.get_skill('meteor_equal_pain').timing),
                         ('active', 'instant'))
        wall, cpu = perf_counter(), process_time()
        self.play(board, active)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((joe.current_mana, giver.current_mana, self.stored(joe).stored_code), (1, 1, 'add_mana'))
        self.advance(board, instant)
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), enemy)
        self.assertEqual(board.build_queued_action(swift).speed, 3)
        self.play(board, swift)
        log = [line for line in board.logs if '抵消并储存' in line]
        row = dict(actual_hp=[joe.current_hp, instant.current_hp], stored=self.stored(joe).stored_code,
                   capture_logs=log, active=active, actual_instant=swift,
                   instant_uses=instant.get_skill('meteor_equal_pain').uses_this_battle)
        self.evidence(**row)
        self.assertEqual(row['actual_hp'], [4, 4])
        self.assertIn('skill:meteor_equal_pain', instant.actions_taken_this_turn)
        self.assertEqual((row['stored'], len(log)), ('add_mana', 1))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], verified_components=['JoeSkillStorageTrait'], choice=active,
                    samples_wall_cpu_ms=[elapsed], selection='真实友方付费主动对乔取消并储存。'))

    def hostile_active_uses_original_resolution_and_leaves_the_slot_untouched(self):
        joe, ally = [create_hero(code, 1) for code in ('excel_r217', 'excel_r063')]
        enemy = create_hero('excel_r216', 2)
        board = self.board([(joe, 5, 5), (ally, 4, 5), (enemy, 8, 4)], (ally, enemy, joe), total=3)
        joe.current_hp = joe.max_health = 8
        joe.current_mana, ally.current_mana = 0, 2
        self.play(board, self.skill(ally, 'add_mana', target_unit_id=joe.unit_id))
        self.assertEqual(self.stored(joe).stored_code, 'add_mana')
        self.advance(board, enemy)
        enemy.current_mana = 2
        damage = self.skill(enemy, 'remote_dragon_breath', cells=[dict(x=x, y=y)
                            for x in (5, 6) for y in (5, 6)])
        self.assertEqual(board.build_queued_action(damage).target_unit_ids, [joe.unit_id])
        self.play(board, damage)
        storage = self.stored(joe)
        self.assertEqual((joe.current_hp, enemy.current_mana, storage.stored_source_id, storage.stored_code),
                         (7.5, 0, ally.unit_id, 'add_mana'))
        self.evidence(real_hostile_cast=damage, actual_joe_hp=joe.current_hp, mana_spent=2,
                      storage_donor=storage.stored_source_id, stored_skill=storage.stored_code)

    def own_rending_and_its_stored_copy_share_the_same_once_per_battle_limit(self):
        joe, donor = [create_hero(code, 1) for code in ('excel_r217', 'excel_r044')]
        enemy = create_hero('bard', 2)
        board = self.board([(joe, 5, 5), (donor, 4, 5), (enemy, 6, 5)], (joe, donor, enemy), total=3)
        for unit in (joe, enemy):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense = 3
            unit.current_mana = 0
        native = self.skill(joe, 'rending', x=6, y=5)
        self.play(board, native)
        self.assertEqual((enemy.current_hp, joe.get_skill('rending').uses_this_battle), (7.5, 1))
        self.advance(board, donor)
        incoming = self.skill(donor, 'rending', x=5, y=5)
        self.assertEqual(board.build_queued_action(incoming).target_unit_ids, [joe.unit_id])
        self.play(board, incoming)
        self.assertEqual((joe.current_hp, self.stored(joe).stored_code), (8, 'rending'))
        self.advance(board, joe)
        saved = self.release(joe, 'rending', x=6, y=5)
        hp_before_attempts = enemy.current_hp
        reasons = []
        for command in (native, saved):
            with self.assertRaises(core.ActionError) as refused:
                board.perform_action(command)
            reasons.append(str(refused.exception))
        self.assertTrue(all('本场' in reason for reason in reasons))
        self.assertEqual((enemy.current_hp, self.stored(joe).stored_code, self.stored(joe).uses_this_turn),
                         (hp_before_attempts, 'rending', 0))
        self.evidence(native=native, real_capture=incoming, rejected_actions=[native, saved], rejection_reasons=reasons,
                      remaining_enemy_hp=enemy.current_hp, actual_slot=self.stored(joe).stored_code)

    def ritual_direct_hp_assignment_is_cancelled_only_for_joe_and_is_stored(self):
        joe, doctor, other = [create_hero(code, 1) for code in ('excel_r217', 'excel_r144', 'bard')]
        foe = create_hero('bard', 2)
        board = self.board([(joe, 5, 5), (doctor, 4, 5), (other, 5, 6), (foe, 12, 10)],
                           (doctor, joe, foe, other), total=4)
        for unit in (joe, doctor, other):
            unit.current_hp, unit.max_health = 8, 16
        ritual = self.skill(doctor, 'medical_ritual')
        self.assertCountEqual(board.build_queued_action(ritual).target_unit_ids,
                              [joe.unit_id, doctor.unit_id, other.unit_id])
        self.play(board, ritual)
        actual = [(unit.current_hp, unit.has_status('病医仪式')) for unit in (joe, doctor, other)]
        self.evidence(actual=actual, ordered_units=['乔', '病医', '其他友军'],
                      stored=self.stored(joe).stored_code, formal_action=ritual)
        self.assertEqual(actual, [(8, False), (1, True), (1, True)])
        self.assertEqual(self.stored(joe).stored_code, 'medical_ritual')

    def touchdown_releases_real_stored_skill_even_after_original_donor_is_destroyed(self):
        joe, donor, recipient, shooter = (create_hero(code, side) for code, side in (
            ('excel_r217', 1), ('excel_r063', 1), ('bard', 1), ('bard', 2)))
        board = self.board([(joe, 5, 5), (donor, 4, 5), (recipient, 6, 5), (shooter, 4, 2)],
                           (donor, shooter, joe, recipient), total=4)
        joe.current_mana, donor.current_mana, recipient.current_mana = 1, 1, 0
        donor.current_hp, shooter.current_mana, shooter.base_stats.attack = 0.25, 0, 8
        self.play(board, self.skill(donor, 'add_mana', target_unit_id=joe.unit_id))
        self.assertEqual((joe.current_mana, donor.current_mana, self.visible_codes(board, joe)), (1, 0, ['add_mana']))
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), shooter)
        self.play(board, self.strike(shooter, donor))
        self.assertNotIn(donor.unit_id, board.units)
        self.assertTrue(any(unit.unit_id == donor.unit_id for unit in board.destroyed_units))
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), joe)
        release = self.release(joe, 'add_mana', target_unit_id=recipient.unit_id)
        row = dict(donor_defeated=True, donor_id=donor.unit_id, stored_after_defeat=self.stored(joe).stored_code,
                   public_codes_after_defeat=self.visible_codes(board, joe),
                   legal_after_defeat=self.stored(joe).can_use(board, joe, release))
        self.evidence(**row)
        self.assertEqual(row['public_codes_after_defeat'], ['add_mana'])
        self.assertTrue(row['legal_after_defeat'][0])
        self.play(board, release)
        row.update(joe_mana=joe.current_mana, recipient_mana=recipient.current_mana,
                   stored_after_release=self.stored(joe).stored_code)
        self.evidence(**row)
        self.assertEqual((joe.current_mana, recipient.current_mana, self.stored(joe).stored_code), (0, 1, None))

    def latest_active_replaces_slot_and_touchdown_checks_original_fee_and_target_before_spending(self):
        joe, donor, recipient, distant, enemy = (create_hero(code, side) for code, side in (
            ('excel_r217', 1), ('excel_r063', 1), ('bard', 1), ('bard', 1), ('bard', 2)))
        board = self.board([(joe, 5, 5), (donor, 4, 5), (recipient, 6, 5), (distant, 13, 5), (enemy, 15, 10)],
                           (donor, enemy, joe, recipient, distant), total=5)
        joe.current_mana, donor.current_mana, recipient.current_mana = 1, 5, 0
        self.play(board, self.skill(donor, 'add_mana', target_unit_id=joe.unit_id))
        self.assertEqual(self.visible_codes(board, joe), ['add_mana'])
        self.play(board, self.skill(donor, 'ethereal_form', target_unit_id=joe.unit_id))
        self.assertEqual((joe.current_mana, donor.current_mana, self.visible_codes(board, joe)), (1, 2.5, ['ethereal_form']))
        self.assertFalse(joe.has_status('虚灵'))
        self.advance(board, joe)
        release = self.release(joe, 'ethereal_form', target_unit_id=recipient.unit_id)

        def reject(command):
            skill = self.stored(joe)
            before = joe.current_mana, skill.uses_this_turn, skill.stored_code
            with self.assertRaises(core.ActionError) as caught:
                board.perform_action(command)
            self.assertEqual((joe.current_mana, skill.uses_this_turn, skill.stored_code), before)
            return str(caught.exception)

        rejected = {
            'old_code': reject(self.release(joe, 'add_mana', target_unit_id=recipient.unit_id)),
            'cannot_pay': reject(release),
        }
        joe.gain_mana(2)
        rejected['out_of_range'] = reject(self.release(joe, 'ethereal_form', target_unit_id=distant.unit_id))
        self.assertEqual((joe.current_mana, recipient.current_mana), (3, 0))
        self.play(board, release)
        status = recipient.get_status('虚灵')
        self.assertIsNotNone(status)
        caster, actual_code = next(item for item in reversed(board.successful_active_skill_history)
                                   if item[1] == 'ethereal_form')
        self.evidence(rejected=rejected, final_code='ethereal_form', actual_mana=joe.current_mana,
                      recipient_effect=dict(type=status.name, source=caster, remaining=status.duration),
                      slot_after_release=self.stored(joe).stored_code)
        self.assertEqual((joe.current_mana, caster, actual_code, status.duration), (1.5, joe.unit_id, 'ethereal_form', 2))
        self.assertEqual((self.stored(joe).stored_code, self.stored(joe).uses_this_turn), (None, 1))

    def true_sidewide_granted_skill_hits_other_recipient_and_can_be_released_by_joe(self):
        joe, donor, swordsman, first, second = (create_hero(code, side) for code, side in (
            ('excel_r217', 1), ('excel_r041', 1), ('excel_r047', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(joe, 5, 5), (donor, 4, 5), (swordsman, 11, 8), (first, 6, 5), (second, 7, 5)],
                           (donor, first, joe, second, swordsman), total=5)
        for enemy in (first, second):
            enemy.current_hp = enemy.max_health = 8
            enemy.base_stats.defense, enemy.current_mana = 3, 0
        joe.current_hp = joe.max_health = 8
        joe.current_mana = 0
        donor.base_stats.attack = 8
        code = 'chess_synergy_pierce'
        team = (joe, donor, swordsman)
        catalog = {unit.hero_code: dict(role=unit.role, race=unit.race, attribute=unit.attribute) for unit in team}
        tier = next(row for row in synergy_counts([SimpleNamespace(code=unit.hero_code) for unit in team], catalog)
                    if row['name'] == '剑士')
        self.assertEqual((tier['count'], tier['tier']), (3, 1))
        self.assertNotIn(code, donor.skill_map())
        field = SynergyField({1: [tier]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(code, donor.skill_map())
        self.assertNotIn(code, {skill.code for skill in donor.skills})
        cast = self.skill(donor, code, cells=[Position(x, 5).to_dict() for x in (5, 6)])
        queued = board.build_queued_action(cast)
        self.assertCountEqual(queued.target_unit_ids, [joe.unit_id, first.unit_id])
        self.play(board, cast)
        self.assertEqual((joe.current_hp, first.current_hp, second.current_hp), (8, 7, 8))
        self.assertEqual(self.stored(joe).stored_code, code)
        self.advance(board, joe)
        release = self.release(joe, code, cells=[Position(x, 5).to_dict() for x in (6, 7)])
        row = dict(captured=self.stored(joe).stored_code, real_other_original_hit=first.current_hp,
                   originally_unaffected=second.current_hp, donor_native=False,
                   public_codes=self.visible_codes(board, joe),
                   release_legal=self.stored(joe).can_use(board, joe, release))
        self.evidence(**row)
        self.assertEqual(row['public_codes'], [code])
        self.assertTrue(row['release_legal'][0])
        first_before, second_before = first.current_hp, second.current_hp
        self.play(board, release)
        row.update(joe_mana=joe.current_mana, hits=[first_before - first.current_hp, second_before - second.current_hp],
                   stored_after_release=self.stored(joe).stored_code)
        self.evidence(**row)
        self.assertEqual((row['hits'], joe.current_mana, self.stored(joe).stored_code), ([0.5, 0.5], 0, None))

    def touchdown_cannot_release_again_in_same_owner_bundle_even_after_fresh_capture(self):
        joe, recipient, opponent = (create_hero(code, side) for code, side in (
            ('excel_r217', 1), ('bard', 1), ('bard', 2)))
        board = self.board([(joe, 5, 5), (recipient, 6, 5), (opponent, 12, 10)],
                           (joe, opponent, recipient), total=3)
        donor = create_hero('excel_r063', 1)
        donor.is_summon = True
        board.summon_unit(donor, Position(4, 5), summoner=joe)
        self.advance(board, joe)
        self.assertIn(donor, board.current_turn_bundle_units())
        self.assertTrue(donor.can_take_turn_actions(board))
        self.assertEqual(board.unit_turn_slot_id(donor), joe.unit_id)
        joe.current_mana, recipient.current_mana, donor.current_mana = 3, 0, 5
        bundle = board.turn_number
        self.play(board, self.skill(donor, 'add_mana', target_unit_id=joe.unit_id))
        self.play(board, self.release(joe, 'add_mana', target_unit_id=recipient.unit_id))
        self.assertEqual((joe.current_mana, recipient.current_mana, self.stored(joe).uses_this_turn), (2, 1, 1))
        self.play(board, self.skill(donor, 'ethereal_form', target_unit_id=joe.unit_id))
        self.assertEqual((self.stored(joe).stored_code, self.visible_codes(board, joe)),
                         ('ethereal_form', ['ethereal_form']))
        recast = self.release(joe, 'ethereal_form', target_unit_id=recipient.unit_id)
        self.assertTrue(joe.can_pay_mana(1.5))
        self.assertEqual(board.turn_number, bundle)
        with self.assertRaises(core.ActionError) as caught:
            board.perform_action(recast)
        self.assertIn('次数', str(caught.exception))
        self.assertEqual((joe.current_mana, self.stored(joe).stored_code, recipient.has_status('虚灵')),
                         (2, 'ethereal_form', False))
        self.advance(board, joe)
        self.assertGreater(board.turn_number, bundle)
        self.play(board, recast)
        self.evidence(original_turn=bundle, cleared_next_own_turn=board.turn_number, two_real_captures_same_bundle=True,
                      rejected_same_turn=str(caught.exception), remaining_joe_magic=joe.current_mana,
                      applied_on_following_turn=recipient.has_status('虚灵'))
        self.assertEqual((joe.current_mana, self.stored(joe).stored_code, recipient.has_status('虚灵')),
                         (0.5, None, True))
