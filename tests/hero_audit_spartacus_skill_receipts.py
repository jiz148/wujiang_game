"""R196 prompts depend on actual effects and the originating declaration."""

from pathlib import Path

from hero_audit_spartacus_cooperation import SpartacusCooperationAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LeaveBeforeHurricane(core.Trait):
    def __init__(self, evader, target):
        super().__init__('受击前离开声明区域')
        self.evader = evader.unit_id
        self.target = target.unit_id

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if ((declared.payload.get('skill_code') or declared.payload.get('origin_skill_code')) == 'battle_hurricane'
                and reaction.actor_id == self.evader
                and reaction.payload.get('action_code') == 'evasion'):
            battle.move_unit(battle.get_unit(self.target), core.Position(7, 5), forced=True, exact_distance=1,
                             tags={f'source:{self.owner.unit_id}'})


class SpartacusSkillReceipts(SpartacusCooperationAudit):
    def allied_shatter_damage_and_placement_generate_one_recipient_swap(self):
        caster, owner, friend, enemy = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r196', 1), ('bard', 1), ('bard', 2)))
        board = self.make_board([(caster, 5, 5), (owner, 7, 5), (friend, 12, 8), (enemy, 10, 3)],
                                (caster, owner, enemy, friend))
        owner.max_health = owner.current_hp = 6
        owner.shields, owner.current_mana = 0, 2
        action = self.skill(caster, 'earth_shatter')
        board.perform_action(action)
        prompts = []
        landing = f'{owner.unit_id}@6,5'
        while board.pending_chain is not None or board.pending_damage_choice is not None:
            offer = board.pending_damage_choice
            if offer is None:
                board.perform_action({'type': 'chain_skip'})
                continue
            prompts.append((offer['unit_id'], offer['kind']))
            choice = landing if offer['kind'] == 'optional_placement' and offer['unit_id'] == caster.unit_id else 'decline'
            if choice != 'decline':
                self.assertIn(choice, offer['options'])
            board.perform_action(dict(type='damage_choice', unit_id=offer['unit_id'], target_unit_id=choice))
        state = self.state(owner)
        atomic_json(Path('outcome.json'), dict(cast=action, prompts=prompts, landing=landing,
                    affected=state, hp=owner.current_hp))
        self.assertEqual((owner.current_hp, owner.position, state['mana'], state['cap']),
                         (5.5, core.Position(6, 5), 3, 5))
        self.assertEqual(prompts, [(caster.unit_id, 'optional_swap'), (caster.unit_id, 'optional_placement'),
                                   (owner.unit_id, 'optional_swap')])

    def hurricane_two_real_damage_segments_generate_only_one_swap_prompt(self):
        owner, caster, friend, first, second = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r194', 2), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(owner, 8, 5), (caster, 5, 5), (friend, 11, 5), (first, 4, 4), (second, 4, 6)],
                                (caster, owner, friend))
        owner.max_health = owner.current_hp = 5
        owner.current_mana = owner.shields = 0
        caster.base_stats.attack = 5
        action = self.skill(caster, 'battle_hurricane', cells=[dict(x=x, y=y) for x in (8, 9) for y in range(3, 8)])
        self.assertEqual(board.build_queued_action(action).payload['hurricane_hits'], 2)
        board.perform_action(action)
        observed = self.clear_choices(board)
        atomic_json(Path('outcome.json'), dict(cast=action, choices=observed, hp=owner.current_hp))
        self.assertEqual((observed, owner.current_hp), (['optional_swap'], 4))

    def declared_skill_without_real_effect_never_opens_a_swap(self):
        owner, caster, evader, first, second = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r194', 2), ('excel_r164', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(owner, 8, 5), (caster, 5, 5), (evader, 9, 4), (first, 4, 4), (second, 4, 6)],
                                (caster, evader, owner))
        owner.max_health = owner.current_hp = 5
        owner.current_mana = owner.shields = 0
        evader.current_mana = 1
        caster.traits.append(LeaveBeforeHurricane(evader, owner).bind(caster))
        action = self.skill(caster, 'battle_hurricane', cells=[dict(x=x, y=y) for x in (8, 9) for y in range(3, 8)])
        board.perform_action(action)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        self.assertIn(owner.unit_id, board.pending_chain.queued_action.target_unit_ids)
        evade = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=10, y=4)
        board.perform_action(evade)
        observed = self.clear_choices(board)
        atomic_json(Path('outcome.json'), dict(cast=action, evade=evade, choices=observed,
                    hp=owner.current_hp, position=owner.position.to_dict()))
        self.assertEqual((owner.position, owner.current_hp, observed), (core.Position(7, 5), 5, []))
