"""R211 public choice, transfer receipts and multi-wall legality."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.golden_wheel_lucun import SunWheel
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SunWheelDefenses(MirrorCommonAudit):
    def arena(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=18, height=18)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, xy in pieces:
            board.add_unit(unit, Position(*xy))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])
        return board

    @staticmethod
    def evidence(**data):
        atomic_json(Path('outcome.json'), data)

    @staticmethod
    def strike(owner, target):
        return dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id)

    def seek_reactor(self, board, actor):
        for _ in range(len(board.all_units()) + 1):
            window = board.pending_chain
            self.assertIsNotNone(window)
            if window.current_unit_id() == actor.unit_id:
                return window
            board.perform_action({'type': 'chain_skip'})
        self.fail('未轮到指定武将进行连锁')

    def reach_prompt(self, board, actor, context_key):
        for _ in range(len(board.all_units()) + 2):
            prompt = board.pending_damage_choice
            if prompt is not None:
                self.assertEqual((prompt['unit_id'], prompt['player_id'], prompt['kind']),
                                 (actor.unit_id, actor.player_id, 'optional_unit_selection'))
                self.assertEqual(prompt['choice_context'][context_key], actor.unit_id)
                return prompt
            if board.pending_chain is None:
                break
            board.perform_action({'type': 'chain_skip'})
        self.fail('缺少该项真实可选提示')

    @staticmethod
    def choose_unit(board, actor, unit_id):
        board.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=unit_id))

    def summon(self, board, owner, anchor):
        self.play(board, self.skill(owner, 'sun_wheel_summon', **anchor.to_dict()))
        wheel = next(unit for unit in board.all_units() if isinstance(unit, SunWheel))
        self.assertEqual((wheel.summoner_id, wheel.position), (owner.unit_id, anchor))
        return wheel

    def gale(self, board, enemy, required):
        skill = enemy.get_skill('black_flame_gale')
        cells = next(pattern for pattern in skill.patterns(board, enemy)
                     if all(body.position in pattern for body in required))
        return self.skill(enemy, skill.code, cells=[cell.to_dict() for cell in cells])

    def final_hp_transfer_and_decline_keep_the_real_gale_displacement_on_lucun(self):
        branches = []
        for transfer in (False, True):
            owner, enemy = create_hero('excel_r211', 1), create_hero('excel_r052', 2)
            board = self.arena([(owner, (5, 5)), (enemy, (2, 5))], (owner, enemy))
            owner.base_stats.attack_range = 3
            wheel = self.summon(board, owner, Position(5, 2))
            owner.current_hp = owner.max_health = 5
            owner.current_mana = enemy.current_mana = 0
            enemy.base_stats.attack = 3
            wheel.current_hp = wheel.max_health = 4
            self.advance(board, enemy)
            action = self.gale(board, enemy, (owner,))
            declaration = board.build_queued_action(action)
            self.assertCountEqual(declaration.target_unit_ids, [owner.unit_id])
            board.perform_action(action)
            prompt = self.reach_prompt(board, owner, 'wheel_transfer')
            self.assertEqual((prompt['options'], prompt['choice_context']['damage']), ([wheel.unit_id], 1))
            choice = wheel.unit_id if transfer else 'decline'
            self.choose_unit(board, owner, choice)
            self.settle(board)
            self.assertEqual((owner.position, wheel.position), (Position(7, 5), Position(5, 2)))
            self.assertEqual((owner.current_hp, wheel.current_hp), (5, 3) if transfer else (4, 4))
            branches.append(dict(transfer=transfer, owner_hp=owner.current_hp, wheel_hp=wheel.current_hp,
                                 owner_landing=owner.position.to_dict(), wheel_landing=wheel.position.to_dict(),
                                 amount_in_native_prompt=prompt['choice_context']['damage']))
        self.evidence(branches=branches, only_final_hp_transferred=True)

    def transferred_final_hp_does_not_consume_the_wheels_separate_ordinary_shield(self):
        owner, enemy = create_hero('excel_r211', 1), create_hero('bard', 2)
        board = self.arena([(owner, (5, 5)), (enemy, (5, 7))], (owner, enemy))
        owner.base_stats.attack_range = 3
        wheel = self.summon(board, owner, Position(5, 2))
        owner.current_hp = owner.max_health = 5
        owner.current_mana = enemy.current_mana = 0
        enemy.base_stats.attack = 3
        self.advance(board, enemy)
        wheel.current_hp = wheel.max_health = 4
        wheel.shields = 1
        board.perform_action(self.strike(enemy, owner))
        prompt = self.reach_prompt(board, owner, 'wheel_transfer')
        self.assertEqual(prompt['choice_context']['damage'], 1)
        self.choose_unit(board, owner, wheel.unit_id)
        self.settle(board)
        self.evidence(hp=(owner.current_hp, wheel.current_hp), wheel_shields=wheel.total_shields(),
                      original_reaction_did_not_target_wheel=True)
        self.assertEqual((owner.current_hp, wheel.current_hp, wheel.total_shields()), (5, 3, 1))

    def wall_fixture(self, *, mixed):
        owner, enemy, affected, other, outsider = (create_hero(code, team) for code, team in (
            ('excel_r211', 1), ('excel_r052', 2), ('excel_r031', 1),
            ('elite_soldier', 2 if mixed else 1), ('bard', 1)))
        board = self.arena([(owner, (12, 12)), (enemy, (8, 5)), (affected, (5, 5)),
                            (other, (6, 6)), (outsider, (12, 11))], (enemy, owner, affected, other, outsider))
        owner.current_mana, enemy.current_mana = 1.5, 0
        enemy.base_stats.attack = 4
        for unit in (affected, other, outsider):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense, unit.current_mana = 3, 0
        action = self.gale(board, enemy, (affected, other))
        self.assertCountEqual(board.build_queued_action(action).target_unit_ids, [affected.unit_id, other.unit_id])
        board.perform_action(action)
        window = self.seek_reactor(board, owner)
        option = next(option for option in window.options_by_unit[owner.unit_id]
                      if option.action_code == 'sky_sacrifice_wall')
        return board, owner, affected, other, outsider, option

    def actual_four_wall_choices_can_repeat_for_one_fee_and_reject_unaffected_units(self):
        board, owner, first, second, outsider, option = self.wall_fixture(mixed=False)
        self.assertCountEqual(option.preview['target_unit_ids'], [first.unit_id, second.unit_id])
        reaction = dict(type='chain_react', unit_id=owner.unit_id, action_code='sky_sacrifice_wall')
        with self.assertRaises(ActionError):
            board.perform_action(reaction | {'target_unit_id': outsider.unit_id})
        self.assertEqual(owner.current_mana, 1.5)
        board.perform_action(reaction | {'target_unit_id': first.unit_id})
        snapshots = []
        for target in (first, second, first):
            prompt = self.reach_prompt(board, owner, 'sky_sacrifice_wall')
            self.assertCountEqual(prompt['options'], [first.unit_id, second.unit_id])
            snapshots.append((prompt['choice_context']['current_shields'][first.unit_id],
                              prompt['choice_context']['current_shields'][second.unit_id]))
            self.choose_unit(board, owner, target.unit_id)
        self.assertIsNone(board.pending_damage_choice)
        self.settle(board)
        self.assertEqual(snapshots, [(1, 0), (2, 0), (2, 1)])
        self.assertEqual((owner.current_mana, first.current_hp, second.current_hp, outsider.current_hp),
                         (0, 8, 8, 8))
        self.assertEqual((first.total_shields(), second.total_shields(), outsider.total_shields()), (0, 0, 0))
        self.evidence(walls_by_recipient=[3, 1], snapshots=snapshots, paid_one_time=1.5,
                      invalid_unaffected_rejected=True, no_fifth_prompt=True, leftovers_expired=True)

    def actual_mixed_gale_allows_currently_affected_enemy_as_wall_recipient(self):
        board, owner, ally, enemy, outsider, option = self.wall_fixture(mixed=True)
        window = board.pending_chain.queued_action
        self.evidence(raw_affected=window.target_unit_ids, immediate=window.immediate_reaction_recipient_ids,
                      legal_walls=option.preview['target_unit_ids'], enemy_id=enemy.unit_id)
        self.assertCountEqual(option.preview['target_unit_ids'], [ally.unit_id, enemy.unit_id])
        self.assertNotIn(outsider.unit_id, option.preview['target_unit_ids'])
        reaction = dict(type='chain_react', unit_id=owner.unit_id, action_code='sky_sacrifice_wall',
                        target_unit_id=enemy.unit_id)
        board.perform_action(reaction)
        prompt = self.reach_prompt(board, owner, 'sky_sacrifice_wall')
        self.assertIn(ally.unit_id, prompt['options'])
        self.choose_unit(board, owner, 'decline')
        self.settle(board)
        self.assertEqual((owner.current_mana, ally.current_hp, enemy.current_hp, outsider.current_hp),
                         (0, 7, 8, 8))
        self.evidence(actual_enemy_saved=True, actual_ally_took_damage=True,
                      outsider_unaffected=True, payment_once=1.5, optional_stop_after_first_wall=True)
