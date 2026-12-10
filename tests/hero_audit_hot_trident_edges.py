"""R210 actual Flame Charge, 5×5 basic attacks and pursuit receipts."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position, Trait
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.hot_blood_trident import TridentPursuitMark
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FlameChargeEntrant(Trait):
    def __init__(self, evader, entrant):
        super().__init__('冲刺声明区域见证')
        self.evader, self.entrant = evader, entrant
        self.old_cell = evader.position

    def on_chain_reaction_resolved(self, battle, declared, response):
        if (declared.payload.get('skill_code') == 'flame_charge'
                and response.actor_id == self.evader.unit_id and response.payload.get('action_code') == 'evasion'):
            battle.move_unit(self.entrant, self.old_cell, via_skill=True, forced=True,
                             triggered_by_reaction=True, max_distance=1)


class HotTridentEdges(MirrorCommonAudit):
    def arena(self, pieces, order, *, width=16, height=16):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=width, height=height)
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

    def charge(self, owner, dx=1, dy=0):
        return self.skill(owner, 'flame_charge', direction=dict(dx=dx, dy=dy))

    def respond(self, board, actor, code, **target):
        for _ in range(len(board.all_units()) + 1):
            window = board.pending_chain
            self.assertIsNotNone(window)
            if window.current_unit_id() == actor.unit_id:
                self.assertIn(code, {option.action_code for option in window.options_by_unit[actor.unit_id]})
                self.play(board, dict(type='chain_react', unit_id=actor.unit_id, action_code=code, **target))
                return
            board.perform_action({'type': 'chain_skip'})
        self.fail('未进入指定单位的真实连锁窗口')

    @staticmethod
    def marks(target, owner):
        return [status for status in target.statuses
                if isinstance(status, TridentPursuitMark) and status.source_unit_id == owner.unit_id]

    def flame_charge_freezes_five_cells_attack_and_recipients_before_real_evasion_into_sixth(self):
        branches = []
        for evade in (False, True):
            owner, evader, ally, guard, entrant = (create_hero(code, team) for code, team in (
                ('excel_r210', 1), ('excel_r168', 2), ('bard', 1), ('bard', 2), ('bard', 2)))
            origin, destination = Position(3, 5), Position(9, 5)
            board = self.arena([(owner, (3, 5)), (evader, (8, 5)), (ally, (7, 5)),
                                (guard, (6, 5)), (entrant, (8, 6))],
                               (owner, evader, guard, ally, entrant))
            for body in (evader, ally, guard, entrant):
                body.current_hp = body.max_health = 10
                body.current_mana = 0
                body.base_stats.defense = 5
            owner.current_mana, evader.current_mana, guard.shields = 2, 0.5, 1
            owner.current_hp, owner.max_health = 2, 4
            owner.add_status(StatModifierStatus('声明前攻+1', attack_delta=1), source=owner)
            owner.traits.append(FlameChargeEntrant(evader, entrant).bind(owner))
            charge = self.charge(owner)
            with self.assertRaises(ActionError):
                board.perform_action(self.charge(owner, dx=-1))
            self.assertEqual(owner.current_mana, 2)
            board.perform_action(charge)
            pending = board.pending_chain.queued_action
            self.assertEqual(pending.payload['declared_source_attack'], 5)
            self.assertEqual(pending.target_cells, [Position(x, 5) for x in range(4, 9)])
            self.assertEqual(pending.payload['charge_destination'], destination.to_dict())
            self.assertCountEqual(pending.target_unit_ids, [evader.unit_id, ally.unit_id, guard.unit_id])
            self.assertEqual((owner.position, owner.current_mana, ally.current_hp), (origin, 1, 10))
            # Change stats only while the real response is pending to distinguish
            # the saved declaration reading from base attack and settlement attack.
            owner.add_status(StatModifierStatus('结算前攻+3', attack_delta=3), source=owner)
            self.assertEqual(owner.stat('attack'), 8)
            if evade:
                self.respond(board, evader, 'evasion', **destination.to_dict())
            else:
                self.settle(board)
            self.assertEqual((owner.current_mana, owner.current_hp, ally.current_hp, guard.current_hp,
                              guard.total_shields(), entrant.current_hp), (1, 2, 9.5, 10, 0, 10))
            self.assertEqual((owner.position, evader.position, evader.current_hp, entrant.position),
                             (origin, destination, 10, Position(8, 5)) if evade
                             else (destination, Position(8, 5), 9.5, Position(8, 6)))
            branches.append(dict(actual_evade=evade, source_end=owner.position.to_dict(),
                                 evader_end=evader.position.to_dict(), ally_hp=ally.current_hp,
                                 shield_target_remaining=guard.total_shields(), late_entrant_hp=entrant.current_hp,
                                 base_atk=4, declared_atk=5, resolution_atk=8, spells_do_not_lifesteal=True))
        self.evidence(branches=branches)

    def clipped_five_by_five_basic_hits_real_large_body_once_and_counts_two_actions(self):
        owner, large, corner, ally, outside = (create_hero(code, team) for code, team in (
            ('excel_r210', 1), ('excel_r232', 2), ('bard', 2), ('bard', 1), ('bard', 2)))
        board = self.arena([(owner, (1, 1)), (large, (2, 1)), (corner, (3, 3)),
                            (ally, (0, 0)), (outside, (4, 1))], (owner, large, outside, ally, corner))
        for body in (large, corner, ally, outside):
            body.current_hp = body.max_health = 10
            body.base_stats.defense = 4
            body.current_mana = 0
        owner.current_hp, owner.max_health, owner.current_mana = 2, 4, 0
        ally.shields = 1
        command = self.strike(owner, large)
        queued = board.build_queued_action(command)
        expected_cells = {Position(x, y) for x in range(4) for y in range(4)} - {owner.position}
        self.assertEqual(set(queued.target_cells), expected_cells)
        self.assertCountEqual(queued.target_unit_ids, [large.unit_id, corner.unit_id, ally.unit_id])
        self.assertEqual(board.unit_hit_count_for_cells(large, queued.target_cells), 4)
        self.play(board, command)
        first = (large.current_hp, corner.current_hp, ally.current_hp, ally.total_shields(),
                 outside.current_hp, owner.current_hp, owner.attacks_used)
        self.assertEqual(first, (9.5, 9.5, 10, 0, 10, 2.5, 1))
        self.assertEqual([self.marks(body, owner)[0].count for body in (large, corner, ally)], [1, 1, 1])
        self.assertFalse(self.marks(outside, owner))
        self.play(board, command)
        second = (large.current_hp, corner.current_hp, ally.current_hp, outside.current_hp, owner.current_hp,
                  owner.attacks_used)
        self.assertEqual(second, (9, 9, 9.5, 10, 3.25, 2))
        self.assertEqual([self.marks(body, owner)[0].count for body in (large, corner, ally)], [2, 2, 2])
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.assertEqual((owner.attacks_used, outside.current_hp), (2, 10))
        self.evidence(first_attack=first, second_attack=second, live_coverage=len(queued.target_cells),
                      large_covered_cells=4, one_hit_per_recipient=True, ally_hits_and_lifesteal=True)

    def pursuit_two_real_declarations_without_damage_ticks_at_recipient_actual_turn_end_and_rearms(self):
        outcomes = []
        for shield in (False, True):
            owner, target, interposed = (create_hero(code, team) for code, team in (
                ('excel_r210', 1), ('excel_r088', 2), ('bard', 2)))
            board = self.arena([(owner, (3, 5)), (target, (8, 5)), (interposed, (14, 5))],
                               (owner, interposed, target))
            owner.current_mana, owner.current_hp, owner.max_health = 1, 2, 4
            target.current_hp, target.max_health, target.current_mana, target.shields = 6, 12, 0, 1
            self.assertTrue(target.magic_immunity)
            self.play(board, self.charge(owner))
            self.assertEqual((target.current_hp, target.total_shields(), self.marks(target, owner)[0].count),
                             (6, 1, 1))
            hit = self.strike(owner, target)
            self.play(board, hit)
            self.assertEqual((target.current_hp, target.total_shields(), self.marks(target, owner)[0].count),
                             (6, 0, 2))
            self.assertEqual(owner.current_hp, 2)
            self.play(board, {'type': 'end_turn'})
            self.assertIs(board.current_turn_unit(), interposed)
            self.assertTrue(self.marks(target, owner))
            self.assertEqual(target.current_hp, 6)
            self.play(board, {'type': 'end_turn'})
            self.assertIs(board.current_turn_unit(), target)
            self.assertEqual((target.current_hp, self.marks(target, owner)[0].count), (6, 2))
            target.current_mana = 1
            board.perform_action({'type': 'end_turn'})
            self.assertEqual(board.pending_chain.queued_action.payload['effect_code'], 'trident_pursuit')
            self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [target.unit_id])
            if shield:
                self.respond(board, target, 'protection', target_unit_ids=[target.unit_id])
            else:
                self.settle(board)
            self.assertEqual(target.current_hp, 6 if shield else 5.75)
            self.assertEqual(owner.current_hp, 2)
            self.assertFalse(self.marks(target, owner))
            resolved_hp = target.current_hp
            if board.current_turn_unit() is not owner:
                self.advance(board, owner)
            self.play(board, hit)
            self.assertEqual([mark.count for mark in self.marks(target, owner)], [1])
            outcomes.append(dict(protected=shield, after_target_end=resolved_hp, no_trigger_on_interposed_end=True,
                                 attacked_twice_without_actual_hp_loss=True, mark_consumed=True,
                                 triggered_even_with_magic_immunity=True, source_not_healed=True,
                                 new_declaration_rearms_from_one=True))
        self.evidence(branches=outcomes)
