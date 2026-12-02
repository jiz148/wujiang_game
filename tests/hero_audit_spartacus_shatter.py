"""R196 Earth Shatter uses the real action, response, damage and placement paths."""

from pathlib import Path
import random

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SpartacusShatterAudit(MirrorCommonAudit):
    code = 'earth_shatter'
    buff = '天崩地裂强化'

    def shatter_board(self, pieces, order, *, signed=False):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=16, height=16)
        board.chess_rng = random.Random(seed)
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        for unit, x, y in pieces:
            board.add_unit(unit, core.Position(x, y))
        if signed:
            for i in range(30 - len(pieces)):
                background = create_hero('elite_soldier', 2)
                background.current_mana = 0
                background.cannot_attack = background.cannot_move = True
                board.add_unit(background, core.Position(i % 16, 13 + i // 16))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        return board

    @staticmethod
    def setup(unit, hp, defense=4, mana=0, shields=0):
        unit.max_health = unit.current_hp = hp
        unit.base_stats.defense = defense
        unit.current_mana, unit.shields = mana, shields

    @staticmethod
    def response(owner, target):
        return dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=target)

    def reach_effect_or_choice(self, battle, *, stop_at_area=False):
        for _ in range(32):
            if battle.pending_damage_choice is not None:
                return
            chain = battle.pending_chain
            if chain is None or (stop_at_area and chain.queued_action.payload.get('effect_code') == 'area_damage'):
                return
            battle.perform_action(dict(type='chain_skip'))
        self.fail('天崩地裂的正式连锁未在预计步骤内结束。')

    def shatter_freezes_area_buffs_before_damage_then_swaps_and_places(self):
        owner, evader, injured, shielded, immune, friendly, outside, swap, placement = (
            create_hero(code, side) for code, side in (
                ('excel_r196', 1), ('excel_r164', 2), ('bard', 2), ('bard', 2), ('bard', 2),
                ('bard', 1), ('bard', 2), ('bard', 1), ('bard', 1)))
        initial = core.Position(5, 5)
        board = self.shatter_board([(owner, 5, 5), (evader, 8, 5), (injured, 8, 6), (shielded, 5, 2),
                                    (immune, 2, 5), (friendly, 6, 6), (outside, 9, 6),
                                    (swap, 11, 5), (placement, 11, 9)], (owner, injured, swap, placement))
        self.setup(owner, 5, defense=5)
        self.setup(evader, 3, mana=0.5)
        for unit in (injured, shielded, immune, friendly, outside, swap, placement):
            self.setup(unit, 3, shields=int(unit in (shielded, immune)))
        immune.magic_immunity = True
        skill = owner.get_skill(self.code)
        action = self.skill(owner, self.code)
        declared = board.build_queued_action(action)
        frozen = {core.Position(x, y) for x in range(2, 9) for y in range(2, 9)} - {initial}
        self.assertEqual(set(declared.target_cells), frozen)
        self.assertCountEqual(declared.target_unit_ids,
                              [unit.unit_id for unit in (evader, injured, shielded, immune, friendly)])
        self.assertEqual((owner.stat('attack'), owner.stat('defense'), skill.mana_cost, skill.max_uses_per_battle),
                         (4, 5, 0, 1))
        board.perform_action(action)
        self.reach_effect_or_choice(board, stop_at_area=True)
        chain = board.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual((chain.current_unit_id(), chain.queued_action.payload['effect_code']),
                         (evader.unit_id, 'area_damage'))
        self.assertEqual((owner.stat('attack'), owner.stat('defense'), chain.queued_action.payload['attack_power'],
                          owner.get_status(self.buff).duration), (5, 6, 5, 1))
        self.assertEqual(set(chain.queued_action.target_cells), frozen)
        self.assertEqual(injured.current_hp, 3)
        self.assertIn('evasion', [item['action_code'] for item in board.reaction_snapshot_for(evader)['actions']])
        evade = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=9, y=5)
        board.perform_action(evade)
        self.reach_effect_or_choice(board)

        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['action_name']),
                         ('optional_swap', owner.unit_id, '斯巴达克斯技能换位'))
        self.assertIn(swap.unit_id, prompt['options'])
        board.perform_action(self.response(owner, swap.unit_id))
        self.reach_effect_or_choice(board)
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['action_name']),
                         ('optional_placement', owner.unit_id, '天崩地裂友军搬运'))
        selected = f'{placement.unit_id}@11,6'
        self.assertIn(selected, prompt['options'])
        with self.assertRaises(core.ActionError):
            board.perform_action(self.response(owner, f'{placement.unit_id}@6,5'))
        board.perform_action(self.response(owner, selected))
        self.reach_effect_or_choice(board)

        damage = [(unit.current_hp, unit.total_shields())
                  for unit in (evader, injured, shielded, immune, friendly, outside)]
        state = dict(action=action, evade=evade, swap=swap.unit_id, placement=selected, hit_cells=len(frozen),
                     damage=damage, owner=owner.position.to_dict(), ally=swap.position.to_dict(),
                     moved=placement.position.to_dict(), mana=owner.current_mana, uses=skill.uses_this_battle,
                     stats=[owner.stat('attack'), owner.stat('defense')])
        atomic_json(Path('outcome.json'), state)
        self.assertIsNone(board.pending_damage_choice)
        self.assertIsNone(board.pending_chain)
        self.assertEqual((evader.position, evader.current_mana), (core.Position(9, 5), 0))
        self.assertEqual(damage, [(3, 0), (2, 0), (3, 0), (3, 1), (2, 0), (3, 0)])
        self.assertEqual((owner.position, swap.position, placement.position, owner.current_hp),
                         (core.Position(11, 5), initial, core.Position(11, 6), 5))
        self.assertFalse(owner.has_status('斯巴达克斯双攻'))
        self.assertEqual((owner.current_mana, skill.uses_this_battle, owner.stat('attack'), owner.stat('defense')),
                         (0, 1, 5, 6))
        with self.assertRaises(core.ActionError):
            board.perform_action(action)
        self.advance(board, injured)
        self.assertIsNone(owner.get_status(self.buff))
        self.assertEqual((owner.stat('attack'), owner.stat('defense')), (4, 5))
        self.advance(board, owner)
        with self.assertRaises(core.ActionError):
            board.perform_action(action)
        self.assertEqual((owner.current_mana, skill.uses_this_battle), (0, 1))
        atomic_json(Path('outcome.json'), state | dict(after_expiry=[owner.stat('attack'), owner.stat('defense')],
                    recast_blocked=True))

    def finish_shatter(self, board, owner, action, *, automatic):
        board.perform_action(action)
        choices = []
        for kind in ('optional_swap', 'optional_placement'):
            self.reach_effect_or_choice(board)
            prompt = board.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id']), (kind, owner.unit_id))
            choice = (ai.choose_damage_choice_action(board) if automatic else self.response(owner, 'decline'))
            choices.append(choice)
            board.perform_action(choice)
        self.reach_effect_or_choice(board)
        self.assertIsNone(board.pending_damage_choice)
        self.assertIsNone(board.pending_chain)
        self.assertEqual(owner.get_skill(self.code).uses_this_battle, 1)
        return choices

    def standard_shatter_uses_the_real_two_kill_window(self):
        owner, ally, first, second, outside = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('bard', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.shatter_board([(owner, 5, 5), (ally, 10, 6), (first, 7, 5), (second, 8, 8),
                                    (outside, 11, 5)], (owner, outside, ally), signed=True)
        owner.current_mana = 0
        owner.normal_move_actions_used = owner.normal_move_actions_per_turn()
        self.setup(ally, 4)
        for unit in (first, second):
            self.setup(unit, 0.75)
        self.setup(outside, 4)
        outside.cannot_move = outside.cannot_attack = True
        manual = self.skill(owner, self.code)
        self.assertCountEqual(board.build_queued_action(manual).target_unit_ids, [first.unit_id, second.unit_id])
        self.save_board(board, owner, '30单位，初始无普攻或付费机会；天崩地裂能正式击破两敌且无友伤。')
        skipped = self.restore()
        self.play(skipped, dict(type='end_turn'))
        self.assertEqual([skipped.get_unit(unit.unit_id).current_hp for unit in (first, second)], [0.75, 0.75])

        def result(world):
            actor, friendly, distant = (world.get_unit(unit.unit_id) for unit in (owner, ally, outside))
            return dict(defeated=all(unit.unit_id not in world.units for unit in (first, second)),
                        ally_hp=friendly.current_hp, outside_hp=distant.current_hp, mana=actor.current_mana)

        controls = self.finish_shatter(board, owner, manual, automatic=False)
        expected = result(board)
        self.assertEqual(expected, dict(defeated=True, ally_hp=4, outside_hp=4, mana=0))
        live = self.restore()
        actor = live.get_unit(owner.unit_id)
        units = len(live.all_units())
        chosen, sample, count = JeraTravelAudit.standard_choice(live, actor)
        record = dict(manual=manual, manual_followups=controls, manual_result=expected, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.get('skill_code'), self.code)
        followups = self.finish_shatter(live, actor, chosen, automatic=True)
        observed = result(live)
        atomic_json(Path('outcome.json'), record | dict(standard_followups=followups, standard_result=observed))
        self.assertEqual(observed, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units, seed=self.audit_spec['seed'],
                    candidates=count, choice=chosen, samples_wall_cpu_ms=[sample], verified_components=[self.code],
                    selection='完整标准在正式同盘用天崩地裂无友伤双杀'))

    def standard_holds_shatter_when_the_real_cast_kills_a_friend_for_chip_damage(self):
        owner, good, fragile, foe = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('bard', 1), ('bard', 1), ('bard', 2)))
        board = self.shatter_board([(owner, 5, 5), (good, 10, 6), (fragile, 6, 7), (foe, 8, 5)],
                                   (owner, foe, good, fragile), signed=True)
        owner.current_mana = 0
        owner.normal_move_actions_used = owner.normal_move_actions_per_turn()
        self.setup(fragile, 0.25)
        self.setup(foe, 4, defense=5)
        self.setup(good, 4)
        foe.cannot_attack = foe.cannot_move = True
        harmful = self.skill(owner, self.code)
        self.assertCountEqual(board.build_queued_action(harmful).target_unit_ids, [fragile.unit_id, foe.unit_id])
        self.save_board(board, owner, '30单位，真用大招只伤强敌半血却击破当前仍活着的残血友军。')
        self.finish_shatter(board, owner, harmful, automatic=False)
        self.assertNotIn(fragile.unit_id, board.units)
        self.assertEqual(foe.current_hp, 3.5)
        live = self.restore()
        actor = live.get_unit(owner.unit_id)
        chosen, sample, count = JeraTravelAudit.standard_choice(live, actor)
        record = dict(manual=harmful, manual_ally_defeated=True, manual_foe_hp=foe.current_hp, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertIsNotNone(chosen)
        self.play(live, chosen)
        actual = (live.get_unit(fragile.unit_id).current_hp, live.get_unit(foe.unit_id).current_hp,
                  actor.get_skill(self.code).uses_this_battle)
        atomic_json(Path('outcome.json'), record | dict(standard_result=actual))
        self.assertEqual(chosen['type'], 'end_turn')
        self.assertEqual(actual, (0.25, 4, 0))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(live.all_units()),
                    seed=self.audit_spec['seed'], candidates=count, choice=chosen, samples_wall_cpu_ms=[sample],
                    verified_components=[self.code], selection='完整标准避免杀友换敌方0.5伤害'))
