"""R212 native ion shield and transformed tactical skill choices."""

from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_lucun_wall_choices import LucunChoices, Position, create_hero
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class HondaCommonChoices(LucunChoices):
    def transform(self, board, owner, x=5, y=5):
        self.play(board, self.skill(owner, 'honda_limit_release', x=x, y=y))
        self.assertEqual(board.unit_cells(owner), [Position(x, y)])

    def reach_honda_reaction(self, board, owner):
        while board.pending_chain is not None:
            if board.pending_chain.current_unit_id() == owner.unit_id:
                return board.reaction_snapshot_for(owner)['actions']
            board.perform_action({'type': 'chain_skip'})
        return []

    def standard_ion_shield_saves_two_recipients_without_mana_on_two_actual_attacks(self):
        owner, caster, ally, outside = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('excel_r210', 2), ('bard', 1), ('bard', 1)))
        board = self.board([(owner, 5, 5), (caster, 8, 5), (ally, 7, 4), (outside, 8, 7)],
                           (caster, owner, ally, outside))
        owner.current_hp, owner.current_mana, caster.current_mana = 0.25, 0, 0
        caster.base_stats.attack, caster.base_attack_actions_per_turn = 8, 3
        ally.current_hp, ally.current_mana, outside.current_mana = 0.25, 0, 0
        outside.current_hp = outside.max_health = 8
        attack = self.strike(caster, owner)
        code = 'ion_shield'
        saved = [owner.unit_id, ally.unit_id]
        hand = dict(type='chain_react', unit_id=owner.unit_id, action_code=code, target_unit_ids=saved)
        board.perform_action(attack)
        options = self.reach_honda_reaction(board, owner)
        self.assertIn((code, 2), {(item.action_code, item.chain_speed)
                                  for item in board.pending_chain.options_by_unit[owner.unit_id]})
        self.assertCountEqual(next(item['preview']['target_unit_ids'] for item in options
                                   if item['action_code'] == code), saved)
        self.save_board(board, owner, '真实范围普攻同时危及本多与近身友军，远一点的第三友军同在攻击区但不在离子盾资格内。')

        skipped = self.restore()
        self.settle(skipped)
        self.assertTrue(all(unit_id not in skipped.units for unit_id in saved))

        def finish(world, reply):
            source = world.get_unit(owner.unit_id)
            self.assertIsNotNone(reply)
            self.assertEqual(reply.get('action_code'), code)
            self.assertCountEqual(world.payload_target_unit_ids(reply), saved)
            for index in range(1, 3):
                self.play(world, reply)
                self.assertEqual([world.get_unit(unit_id).current_hp for unit_id in saved], [0.25, 0.25])
                self.assertEqual((source.current_mana, source.get_skill(code).uses_this_turn), (0, index))
                self.assertEqual([world.get_unit(unit_id).total_shields() for unit_id in saved], [0, 0])
                world.perform_action(attack)
                offered = self.reach_honda_reaction(world, source)
                self.assertEqual(any(item['action_code'] == code for item in offered), index == 1)
            self.settle(world)
            self.assertTrue(all(unit_id not in world.units for unit_id in saved))
            return dict(two_targets_saved_twice=True, third_attack_goes_through=True, mana_paid=0,
                        out_of_range_ally_lost=8 - world.get_unit(outside.unit_id).current_hp)

        expected = finish(board, hand)
        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        options = trial.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(trial, source, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(manual=hand, manual_result=expected, standard=chosen)
        actual = finish(trial, chosen)
        self.evidence(manual=hand, manual_result=expected, standard=chosen, standard_result=actual)
        self.assertEqual(actual, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=chosen, samples_wall_cpu_ms=[elapsed],
                    verified_components=['ion_shield'], selection='本多变形前零魔真实多目标离子盾选择'))

    def standard_leaps_over_a_unit_after_two_walks_and_then_hits_the_real_target(self):
        owner, obstacle, enemy = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('bard', 1), ('bard', 2)))
        board = self.board([(owner, 5, 5), (obstacle, 7, 5), (enemy, 10, 5)], (owner, enemy, obstacle))
        self.transform(board, owner)
        for x in (4, 5):
            self.play(board, dict(type='move', unit_id=owner.unit_id, x=x, y=5))
        code = 'fly_leap'
        owner.current_mana = 1
        enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.5, 0, 6
        self.assertEqual((owner.normal_move_actions_used, owner.has_flying, owner.current_mana), (2, False, 1))
        self.assertFalse(board.attack_target_allowed(owner, enemy)[0])
        hand = self.skill(owner, code, x=8, y=5)
        self.assertTrue(owner.get_skill(code).can_use(board, owner, hand)[0])
        self.save_board(board, owner, '真变形后已走两次。付1魔飞跃须穿过己方站位，落地后才能立即用普通攻击打到残血敌人。')

        def finish(world, command):
            source, target = world.get_unit(owner.unit_id), world.get_unit(enemy.unit_id)
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('unit_id')),
                             ('skill', code, source.unit_id))
            self.play(world, command)
            self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used), (Position(8, 5), 0, 2))
            self.assertIn(obstacle.unit_id, world.units)
            self.assertTrue(world.attack_target_allowed(source, target)[0])
            self.play(world, self.strike(source, target))
            self.assertNotIn(target.unit_id, world.units)
            return dict(kill=True, distance=3, fee=1, normal_moves_still_two=True, ally_intact=True)

        self.compare_active(board, owner, hand, finish)

    def standard_uses_true_sword_grant_before_release_and_zero_cost_grant_is_locked_after(self):
        owner = create_hero('excel_r212', 1)
        swords = [create_hero(f'excel_r{row:03d}', 1) for row in (41, 47, 55)]
        first, second, witness = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 5, 5), (first, 7, 5), (second, 8, 5), (witness, 12, 8)]
        pieces.extend((member, 12 + index * 2, 11) for index, member in enumerate(swords))
        board = self.board(pieces, (owner, first, second, witness))
        owner.cannot_move = True
        members = [owner, *swords]
        catalog = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                   for unit in members}
        lineup = [SimpleNamespace(code=unit.hero_code) for unit in members]

        def rank(registrations):
            return next(row for row in synergy_counts(registrations, catalog)
                        if (row['category'], row['name']) == ('role', '剑士'))

        below, bond = rank(lineup[:-1]), rank(lineup)
        self.assertEqual((below['count'], below['tier'], bond['count'], bond['tier']), (2, 0, 3, 1))
        code = 'chess_synergy_pierce'
        self.assertNotIn(code, owner.skill_map())
        field = SynergyField({1: [bond]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertNotIn(code, first.skill_map())
        self.assertEqual(owner.get_skill(code).mana_cost, 0)
        for target in (first, second):
            target.current_mana, target.current_hp, target.base_stats.defense = 0, 0.5, 4
            target.physical_immunity = True
        north = self.skill(owner, 'strong_drill', cells=[dict(x=5, y=y) for y in (2, 3, 4)])
        self.play(board, north)
        self.assertFalse(owner.get_skill('strong_drill').can_use(board, owner)[0])
        hand = self.skill(owner, code, cells=[first.position.to_dict(), second.position.to_dict()])
        self.save_board(board, owner, '三名真正剑士队友给未变形本多免费穿刺。已正式耗完强钻，当前双敌物免。')

        later = self.restore()
        changed = later.get_unit(owner.unit_id)
        self.transform(later, changed, x=6, y=5)
        free = changed.get_skill(code)
        self.assertIn(code, changed.skill_map())
        self.assertEqual(changed.current_mana, 5)
        self.assertFalse(free.can_use(later, changed, hand)[0])
        with self.assertRaises(ActionError):
            later.perform_action(hand)
        self.assertEqual([later.get_unit(target.unit_id).current_hp for target in (first, second)], [0.5, 0.5])

        def finish(world, command):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('unit_id')),
                             ('skill', code, source.unit_id))
            self.assertCountEqual(world.build_queued_action(command).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, command)
            self.assertTrue(all(target.unit_id not in world.units for target in (first, second)))
            self.assertEqual((source.current_mana, source.get_skill(code).uses_this_turn), (0, 1))
            return dict(actual_kills=2, mana_paid=0, native_drill_still_spent=True)

        self.compare_active(board, owner, hand, finish, officially_blocked_after_transformation=True)

    def released_natural_recovery_only_pays_at_the_next_personal_turn_start(self):
        owner, foe = [create_hero(code, side) for code, side in (('excel_r212', 1), ('bard', 2))]
        board = self.board([(owner, 5, 5), (foe, 12, 10)], (owner, foe))
        owner.current_hp, owner.max_health = 1.5, 4
        self.transform(board, owner)
        self.play(board, self.skill(owner, 'fly_leap', x=8, y=5))
        self.assertEqual((owner.current_hp, owner.current_mana), (1.5, 4))
        self.advance(board, foe)
        self.assertEqual((owner.current_hp, owner.current_mana), (1.5, 4))
        end = {'type': 'end_turn'}
        wall, cpu = perf_counter(), process_time()
        self.play(board, end)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertIs(board.current_turn_unit(), owner)
        self.assertEqual((owner.current_hp, owner.current_mana), (1.75, 5))
        self.evidence(before_personal_turn=[1.5, 4], after_personal_turn=[1.75, 5], exact_recovery=[0.25, 1])
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=1, choice=end, samples_wall_cpu_ms=[elapsed], verified_components=['HondaReleasedStatus'],
                    selection='真实敌轮末交棒，本多本人轮初自然回血回魔'))
