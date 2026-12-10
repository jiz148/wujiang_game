"""R211 native Protection versus the costlier wall and actual natural mana turns."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_lucun_wall_choices import LucunChoices, create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LucunCommonChoices(LucunChoices):
    def standard_prefers_cheaper_self_protection_with_same_two_hit_survival(self):
        owner, attacker = (create_hero(code, side) for code, side in (('excel_r211', 1), ('bard', 2)))
        board = self.board([(owner, 5, 5), (attacker, 9, 5)], (attacker, owner))
        owner.current_hp, owner.current_mana = 0.25, 3
        attacker.current_mana, attacker.base_stats.attack, attacker.base_attack_actions_per_turn = 0, 8, 2
        incoming = self.strike(attacker, owner)
        protection = dict(type='chain_react', unit_id=owner.unit_id, action_code='protection',
                          target_unit_ids=[owner.unit_id])
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertTrue({'protection', 'sky_sacrifice_wall'} <= {
            item.action_code for item in board.pending_chain.options_by_unit[owner.unit_id]})
        self.save_board(board, owner, '四格两次致死普攻只威胁吕村。每条链分别付费祭天或一次保护都能活，保护保留2魔。')

        def follow(world, source, mana):
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, mana, 1))
            self.play(world, incoming)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, mana, 0))
            return dict(survives_two_hits=True, mana=mana)

        paid = self.restore()
        paid_source = paid.get_unit(owner.unit_id)
        for remaining in (1.5, 0):
            paid.perform_action(self.wall(paid_source, paid_source))
            self.assertIsNotNone(paid.pending_damage_choice)
            paid.perform_action(dict(type='damage_choice', unit_id=paid_source.unit_id, target_unit_id='decline'))
            self.settle(paid)
            self.assertEqual((paid_source.current_hp, paid_source.current_mana, paid_source.total_shields()),
                             (0.25, remaining, 0))
            if remaining:
                paid.perform_action(incoming)
        costly = dict(survives_two_hits=True, mana=0)

        def finish(world, command):
            self.assertIsNotNone(command)
            self.assertEqual((command.get('type'), command.get('action_code'), command.get('unit_id')),
                             ('chain_react', 'protection', owner.unit_id))
            source = world.get_unit(owner.unit_id)
            self.play(world, command)
            return follow(world, source, 2)

        expected = finish(board, protection)
        trial = self.restore()
        current = trial.get_unit(owner.unit_id)
        options = trial.reaction_snapshot_for(current)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(trial, current, options, 'standard')
        duration = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(manual=protection, manual_result=expected, expensive_actual_wall=costly, standard=chosen)
        actual = finish(trial, chosen)
        self.evidence(manual=protection, manual_result=expected, expensive_actual_wall=costly,
                      standard=chosen, standard_result=actual)
        self.assertEqual(actual, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=chosen, samples_wall_cpu_ms=[duration],
                    verified_components=['protection'], selection='标准在两种真实自保连锁间选费用较少者'))

    def natural_mana_only_refills_on_actual_personal_turn_and_clamps_at_cap(self):
        owner, first, other = (create_hero(code, side) for code, side in
                               (('excel_r211', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 5, 5), (first, 9, 5), (other, 9, 7)], (first, other, owner))
        owner.current_mana = 2
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), other)
        self.assertEqual(owner.current_mana, 2)
        hand = {'type': 'end_turn'}
        self.save_board(board, owner, '30单位真实从敌方轮末交给吕村本人，实测自然回魔1及后续距离上限0.25的截断。')
        wall, cpu = perf_counter(), process_time()
        self.play(board, hand)
        duration = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertIs(board.current_turn_unit(), owner)
        self.assertEqual(owner.current_mana, 3)
        self.advance(board, first)
        owner.current_mana = owner.max_mana() - 0.25
        before = owner.current_mana
        self.play(board, hand)
        self.assertEqual(owner.current_mana, before)
        self.play(board, hand)
        self.assertIs(board.current_turn_unit(), owner)
        self.assertEqual(owner.current_mana, owner.max_mana())
        self.evidence(actual_own_turn_gain=1, actual_other_turn_gain=0, capped_actual_gain=0.25)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    choice=hand, samples_wall_cpu_ms=[duration], verified_components=['NaturalManaRecoveryTrait'],
                    selection='实际敌轮交接至吕村本人，魔2→3；第二次回合验证接近上限截断'))
