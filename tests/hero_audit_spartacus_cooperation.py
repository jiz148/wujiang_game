"""Real allied movement, actual ordinary attacks, and R196's limited ultimate."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.iro import IroEyeBindStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class BindDuringGale(core.Trait):
    def __init__(self, recipient_id):
        super().__init__('暴风落位前的束缚反例')
        self.recipient_id = recipient_id

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if declared.payload.get('skill_code') == 'gladiator_gale' and reaction.payload.get('action_code') == 'evasion':
            recipient = battle.get_unit(self.recipient_id)
            recipient.add_status(IroEyeBindStatus(), source=self.owner)


class SpartacusCooperationAudit(MirrorCommonAudit):
    def clear_choices(self, board, *, rotate_to=None):
        choices = []
        while board.pending_chain is not None or board.pending_damage_choice is not None:
            prompt = board.pending_damage_choice
            if prompt is None:
                board.perform_action({'type': 'chain_skip'})
                continue
            choices.append(prompt['kind'])
            selected = rotate_to if prompt['kind'] == 'rotation' and rotate_to is not None else 'decline'
            if selected != 'decline':
                self.assertIn(selected, prompt['options'])
            board.perform_action(dict(type='damage_choice', unit_id=prompt['unit_id'], target_unit_id=selected))
        return choices

    @staticmethod
    def state(owner):
        bonus = owner.get_status('斯巴达克斯双攻')
        return dict(position=owner.position.to_dict(), mana=owner.current_mana, cap=owner.max_mana(),
                    attack_cap=owner.attack_actions_per_turn(), used_attacks=owner.attacks_used,
                    duration=bonus.duration if bonus is not None else 0,
                    used_ultimate=owner.get_skill('earth_shatter').uses_this_battle)

    def off_slot_gale_reopens_shatter_and_grants_two_attacks_for_one_future_slot(self):
        owner, donor, foe, anchor = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r195', 1), ('bard', 2), ('bard', 1)))
        board = self.make_board([(owner, 5, 5), (donor, 9, 5), (foe, 10, 5), (anchor, 13, 6)],
                                (owner, donor, foe, anchor))
        foe.max_health = foe.current_hp = 8
        foe.base_stats.defense, foe.shields, foe.current_mana = 3, 0, 0
        owner.current_mana = 2
        shatter = self.skill(owner, 'earth_shatter')
        board.perform_action(shatter)
        self.clear_choices(board)
        original = self.state(owner)
        self.assertEqual((original['used_ultimate'], original['mana'], original['cap']), (1, 2, 4))
        with self.assertRaises(core.ActionError):
            board.perform_action(shatter)
        self.advance(board, donor)
        self.save_board(board, owner, '30单位，友军正式空线暴风换入已使用过大招的斯巴达克斯。')
        gale = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                          cells=[dict(x=9, y=y) for y in range(4, -1, -1)])
        wall, cpu = perf_counter(), process_time()
        board.perform_action(gale)
        prompts = self.clear_choices(board)
        sample = [[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]]
        moved = self.state(owner)
        self.advance(board, owner)
        next_turn = self.state(owner)
        attack = dict(type='attack', unit_id=owner.unit_id, target_unit_id=foe.unit_id, choice_code='right')
        start_hp = foe.current_hp
        for _ in range(2):
            board.perform_action(attack)
            self.clear_choices(board)
        self.assertEqual(owner.attacks_used, 2)
        self.assertLess(foe.current_hp, start_hp)
        with self.assertRaises(core.ActionError):
            board.perform_action(attack)
        board.perform_action(shatter)
        self.clear_choices(board)
        cast_again = self.state(owner)
        self.advance(board, donor)
        expired = self.state(owner)
        atomic_json(Path('outcome.json'), dict(original=original, moved=moved, start_of_next_turn=next_turn,
                    after_recast=cast_again, expired=expired, target_hp=foe.current_hp, move=gale, prompts=prompts))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], candidates=1, action=gale, samples_wall_cpu_ms=sample,
                    selection='正式暴风位移触发斯巴达克斯协同', verified_components=['SpartacusMovedByAllyTrait']))
        self.assertEqual((moved['position'], moved['used_ultimate'], moved['mana'], moved['cap']),
                         (dict(x=9, y=5), 0, 3, 5))
        self.assertEqual(prompts, ['optional_swap'])
        self.assertEqual((next_turn['attack_cap'], cast_again['used_attacks'], cast_again['used_ultimate']), (2, 2, 1))
        self.assertEqual((expired['attack_cap'], expired['duration'], expired['cap'], expired['mana']), (1, 0, 5, 3))

    def two_actual_rotations_in_own_slot_refresh_without_a_third_attack(self):
        owner, donor, foe = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r192', 1), ('bard', 2)))
        board = self.make_board([(owner, 4, 5), (donor, 5, 5), (foe, 4, 4)], (owner, foe, donor))
        owner.current_mana = 4
        donor.max_health = donor.current_hp = 8
        donor.base_stats.defense, donor.current_mana, donor.shields = 3, 0, 0
        foe.max_health = foe.current_hp = 8
        foe.base_stats.defense, foe.current_mana, foe.shields = 3, 0, 0
        shatter = self.skill(owner, 'earth_shatter')
        board.perform_action(shatter)
        self.clear_choices(board)
        self.assertEqual(self.state(owner)['used_ultimate'], 1)

        def rotate(cells):
            paid = self.skill(owner, 'pierce', cells=[dict(x=x, y=y) for x, y in cells])
            board.perform_action(paid)
            observed = self.clear_choices(board, rotate_to=owner.unit_id)
            self.assertIn('rotation', observed)
            return self.state(owner), observed

        first, first_prompts = rotate(((5, 5), (6, 5)))
        second, second_prompts = rotate(((4, 5), (3, 5)))
        attack = dict(type='attack', unit_id=owner.unit_id, target_unit_id=foe.unit_id, choice_code='up')
        for _ in range(2):
            board.perform_action(attack)
            self.clear_choices(board)
        with self.assertRaises(core.ActionError):
            board.perform_action(attack)
        board.perform_action(shatter)
        self.clear_choices(board)
        self.advance(board, foe)
        between = self.state(owner)
        self.advance(board, owner)
        next_slot = self.state(owner)
        self.advance(board, foe)
        expired = self.state(owner)
        atomic_json(Path('outcome.json'), dict(first=first, second=second, first_prompts=first_prompts,
                    second_prompts=second_prompts, after_own=between, next_own=next_slot, expired=expired))
        self.assertEqual((first['position'], first['used_ultimate'], first['cap'], first['mana'], first['attack_cap']),
                         (dict(x=5, y=5), 0, 5, 3.5, 2))
        self.assertEqual((second['position'], second['used_ultimate'], second['cap'], second['mana'], second['attack_cap']),
                         (dict(x=4, y=5), 0, 6, 3, 2))
        self.assertEqual(next_slot['attack_cap'], 2)
        self.assertEqual((expired['attack_cap'], expired['cap'], expired['mana']), (1, 6, 3))

    def failed_friendly_gale_swap_does_not_award_cooperation(self):
        owner, donor, evader, target = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r195', 1), ('excel_r164', 2), ('bard', 2)))
        board = self.make_board([(owner, 9, 8), (donor, 3, 3), (evader, 4, 4), (target, 5, 5)],
                                (owner, donor, evader, target))
        board.perform_action(self.skill(owner, 'earth_shatter'))
        self.clear_choices(board)
        self.advance(board, donor)
        owner.current_mana = 2
        evader.current_mana = 1
        target.current_hp = target.max_health = 4
        target.base_stats.defense, target.shields, target.current_mana = 2, 0, 0
        donor.traits.append(BindDuringGale(owner.unit_id).bind(donor))
        original = self.state(owner)
        cast = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                          cells=[dict(x=n, y=n) for n in range(4, 9)])
        board.perform_action(cast)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        board.perform_action(dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=4, y=3))
        self.clear_choices(board)
        actual = self.state(owner)
        atomic_json(Path('outcome.json'), dict(cast=cast, original=original, actual=actual, target_hp=target.current_hp))
        self.assertTrue(owner.has_status('六武冢之眼束缚'))
        self.assertEqual(target.current_hp, 3)
        self.assertEqual(donor.get_skill('gladiator_gale').uses_this_turn, 1)
        self.assertEqual(actual, original)

    def standard_uses_earned_second_attack_to_defeat_the_remaining_enemy(self):
        owner, donor, first, second = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r195', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(owner, 5, 5), (donor, 9, 5), (first, 10, 5), (second, 8, 5)],
                                (donor, owner, first, second))
        board.add_unit(create_hero('elite_soldier', 2), core.Position(15, 15))
        for target in (first, second):
            target.base_stats.defense, target.current_hp, target.shields, target.current_mana = 4, 0.25, 0, 0
        owner.current_mana = 0
        board.perform_action(self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                                       cells=[dict(x=9, y=y) for y in range(4, -1, -1)]))
        self.clear_choices(board)
        self.advance(board, owner)
        self.assertEqual(owner.position, core.Position(9, 5))
        owner.current_mana = 0
        owner.get_skill('earth_shatter').uses_this_battle = 1
        attack_first = dict(type='attack', unit_id=owner.unit_id, target_unit_id=first.unit_id, choice_code='right')
        attack_second = dict(type='attack', unit_id=owner.unit_id, target_unit_id=second.unit_id, choice_code='left')
        self.play(board, attack_first)
        self.assertEqual((owner.attacks_used, owner.attack_actions_per_turn(), second.current_hp), (1, 2, 0.25))
        self.assertNotIn(first.unit_id, board.units)
        self.save_board(board, owner, '友方实际换位所得第二击，东边敌军已击破，西边仍有可击破敌军。')
        no_bonus = self.restore()
        normal = no_bonus.get_unit(owner.unit_id)
        normal.remove_status(normal.get_status('斯巴达克斯双攻'), no_bonus)
        with self.assertRaises(core.ActionError):
            no_bonus.perform_action(attack_second)
        self.assertIn(second.unit_id, no_bonus.units)
        self.play(board, attack_second)
        self.assertNotIn(second.unit_id, board.units)
        standard = self.restore()
        live = standard.get_unit(owner.unit_id)
        command, decisions = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        self.assertIsNotNone(command)
        self.assertEqual(command['type'], 'attack')
        self.play(standard, command)
        atomic_json(Path('outcome.json'), dict(hand=attack_second, standard=command, decision=str(decisions),
                    attacks=live.attacks_used, surviving_target=second.unit_id in standard.units))
        self.assertEqual(live.attacks_used, 2)
        self.assertNotIn(second.unit_id, standard.units)
