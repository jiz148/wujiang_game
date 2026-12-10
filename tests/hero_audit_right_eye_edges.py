"""R209 real parry windows, attached effects, and One Heart Blade boundaries."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class RightEyeEdges(MirrorCommonAudit):
    def arena(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=16, height=16)
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, xy in pieces:
            board.add_unit(unit, Position(*xy))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])
        return board

    @staticmethod
    def strike(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def options(board, actor):
        if board.pending_chain is None:
            return set()
        return {option.action_code for option in board.pending_chain.options_by_unit.get(actor.unit_id, ())}

    @staticmethod
    def evidence(**data):
        atomic_json(Path('outcome.json'), data)

    def parry(self, board, actor):
        self.assertIn('kotaro_parry', self.options(board, actor))
        self.play(board, dict(type='chain_react', unit_id=actor.unit_id, action_code='kotaro_parry'))

    def parry_skip_and_two_actual_uses_then_reset_next_enemy_hero_turn(self):
        owner, first, second = (create_hero(code, player) for code, player in (
            ('excel_r209', 1), ('excel_r209', 2), ('bard', 2)))
        board = self.arena([(owner, (6, 5)), (first, (5, 5)), (second, (6, 4))],
                           (first, owner, second))
        owner.current_hp = owner.max_health = 20
        owner.current_mana, first.current_mana, second.current_mana = 0, 3, 0
        owner.base_stats.defense = 3
        first.base_stats.attack = second.base_stats.attack = 4
        response = owner.get_skill('kotaro_parry')
        pierce = self.skill(first, 'pierce', cells=[{'x': 6, 'y': 5}, {'x': 7, 'y': 5}])
        plain = self.strike(first, owner)
        first_turn = board.turn_number

        board.perform_action(plain)
        self.assertIn(response.code, self.options(board, owner))
        self.settle(board)
        after_skipping = owner.current_hp
        self.assertEqual((after_skipping, response.uses_in_enemy_turn), (19, 0))
        board.perform_action(plain)
        self.parry(board, owner)
        self.assertEqual((owner.current_hp, response.uses_in_enemy_turn), (after_skipping, 1))
        board.perform_action(pierce)
        self.parry(board, owner)
        self.assertEqual((owner.current_hp, response.uses_in_enemy_turn), (after_skipping, 2))
        self.assertFalse(owner.has_status('龙眼挡开'))
        board.perform_action(pierce)
        self.assertNotIn(response.code, self.options(board, owner))
        self.settle(board)
        after_third = owner.current_hp
        self.assertEqual((after_third, response.uses_in_enemy_turn, first.attacks_used,
                          first.get_skill('pierce').uses_this_turn, first.current_mana), (18, 2, 2, 2, 0))

        self.advance(board, second)
        board.perform_action(self.strike(second, owner))
        self.parry(board, owner)
        self.assertEqual((owner.current_hp, response.enemy_turn_number, response.uses_in_enemy_turn),
                         (after_third, board.turn_number, 1))
        self.assertGreater(board.turn_number, first_turn)
        self.evidence(skip_hp=after_skipping, third_threat_after_two_parries_hp=after_third,
                      first_enemy_turn=first_turn, second_enemy_turn=board.turn_number,
                      first_two_parries_blocked_attack_and_skill=True, response_reset_on_other_enemy=True)

    def parry_stops_actual_gale_damage_and_push_to_self_only(self):
        outcomes = []
        for block in (False, True):
            owner, enemy, ally = (create_hero(code, player) for code, player in (
                ('excel_r209', 1), ('excel_r052', 2), ('bard', 1)))
            board = self.arena([(owner, (11, 5)), (enemy, (12, 5)), (ally, (11, 6))],
                               (enemy, owner, ally))
            owner.current_hp = owner.max_health = ally.current_hp = ally.max_health = 10
            owner.base_stats.defense = ally.base_stats.defense = 3
            enemy.base_stats.attack = 4
            owner.current_mana = enemy.current_mana = ally.current_mana = 0
            gale = enemy.get_skill('black_flame_gale')
            cells = next(cells for cells in gale.patterns(board, enemy)
                         if owner.position in cells and ally.position in cells)
            command = self.skill(enemy, gale.code, cells=[cell.to_dict() for cell in cells])
            queued = board.build_queued_action(command)
            self.assertCountEqual(queued.target_unit_ids, (owner.unit_id, ally.unit_id))
            board.perform_action(command)
            self.assertIn('kotaro_parry', self.options(board, owner))
            if block:
                self.parry(board, owner)
            else:
                self.settle(board)
            self.assertEqual(gale.uses_this_turn, 1)
            self.assertEqual((owner.current_hp, owner.position), (10, Position(11, 5)) if block
                             else (9, Position(8, 5)))
            self.assertEqual((ally.current_hp, ally.position), (9, Position(8, 6)))
            outcomes.append(dict(parry=block, owner_hp=owner.current_hp, owner_pos=owner.position.to_dict(),
                                 ally_hp=ally.current_hp, ally_pos=ally.position.to_dict()))
        self.evidence(branches=outcomes)

    def fully_piercing_active_skill_can_be_parried_and_still_lands_when_skipped(self):
        outcomes = []
        for choose in (False, True):
            owner, enemy = create_hero('excel_r209', 1), create_hero('excel_r199', 2)
            board = self.arena([(owner, (6, 5)), (enemy, (5, 5))], (enemy, owner))
            owner.current_hp = owner.max_health = 10
            owner.current_mana = 0
            owner.shields = 1
            action = self.skill(enemy, 'ogre_tripwire', target_unit_id=owner.unit_id)
            self.assertTrue(board.build_queued_action(action).payload['ignore_shield'])
            board.perform_action(action)
            offered = 'kotaro_parry' in self.options(board, owner)
            if offered and choose:
                self.parry(board, owner)
            self.settle(board)
            outcomes.append(dict(offered=offered, hp=owner.current_hp, shields=owner.total_shields(),
                                 movement_lock=owner.has_status('绊马索禁移'),
                                 uses=owner.get_skill('kotaro_parry').uses_in_enemy_turn))
        self.evidence(active_skill='ogre_tripwire', skipped=outcomes[0], parried=outcomes[1])
        self.assertEqual(outcomes, [dict(offered=True, hp=10, shields=0, movement_lock=True, uses=0),
                                    dict(offered=True, hp=10, shields=1, movement_lock=False, uses=1)])

    def one_heart_hits_real_stealth_and_real_dual_immunity_then_waits_four_own_turns(self):
        outcomes = []
        for kind, donor_code, native in (('true_hidden', 'excel_r145', 'stealth'),
                                         ('dual_immunity', 'excel_r381', 'dart_rift')):
            owner, target, reserve = (create_hero(code, side) for code, side in (
                ('excel_r209', 1), (donor_code, 2), ('bard', 2)))
            board = self.arena([(owner, (5, 5)), (target, (6, 5)), (reserve, (12, 9))],
                               (target, owner, reserve))
            owner.current_mana = reserve.current_mana = 0
            target.current_hp = target.max_health = 20
            target.base_stats.mana = target.current_mana = 3
            target.base_stats.defense, owner.base_stats.attack = 3, 4
            self.play(board, self.skill(target, native))
            self.advance(board, owner)
            if kind == 'true_hidden':
                self.assertTrue(target.is_stealthed())
                self.assertFalse(board.unit_can_be_selected(target, actor=owner)[0])
            else:
                self.assertTrue(target.magic_immunity)
                self.assertTrue(target.physical_immunity)
            target.shields = 1
            blade = owner.get_skill('kotaro_one_heart_blade')
            command = self.skill(owner, blade.code, target_unit_id=target.unit_id)
            self.assertIn(target.unit_id, blade.preview(board, owner)['target_unit_ids'])
            board.perform_action(command)
            self.assertIsNone(board.pending_chain)
            self.assertEqual((target.current_hp, target.total_shields(), owner.current_mana,
                              blade.cooldown_remaining), (19, 0, 0, 4))
            if kind == 'dual_immunity':
                self.assertTrue(target.magic_immunity)
                self.assertTrue(target.physical_immunity)
            cooldowns = [4]
            for step in range(4):
                if step:
                    self.advance(board, owner)
                    cooldowns.append(blade.cooldown_remaining)
                with self.assertRaises(ActionError):
                    board.perform_action(command)
                self.assertEqual(target.current_hp, 19)
            self.advance(board, owner)
            cooldowns.append(blade.cooldown_remaining)
            self.assertEqual(cooldowns, [4, 3, 2, 1, 0])
            self.play(board, command)
            self.assertEqual(target.current_hp, 18)
            outcomes.append(dict(native_state=kind, first_hp=19, second_hp=18,
                                 visible_as_blade_target=True, cooldown=cooldowns,
                                 real_shield_consumed=True))
        self.evidence(branches=outcomes)

