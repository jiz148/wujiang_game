"""R214 real Wind Demon move, arc, child chains and successive receipts."""
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Position, Trait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.yuanosuke_blades import BladeCadence
from wujiang.tools.ai_stress import atomic_json


class WindReceipts(Trait):
    def __init__(self, evader=None, entrant=None):
        super().__init__('风魔规则现场见证')
        self.evader = evader
        self.entrant = entrant
        self.replacement = None
        self.moves = []

    def on_unit_moved(self, battle, context):
        if context.unit is self.owner and not context.cancelled:
            self.moves.append(dict(
                start=context.start.to_dict(), end=context.end.to_dict(),
                path=[cell.to_dict() for cell in context.path],
                via_skill=context.via_skill,
            ))

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (self.evader is None or declared.payload.get('origin_skill_code') != 'wind_demon_cut'
                or declared.payload.get('segment_index') != 1
                or reaction.actor_id != self.evader.unit_id
                or reaction.payload.get('action_code') != 'evasion'):
            return
        # Only the entrant timing is fixture-controlled. Native 回避 already
        # resolved. Swap no position directly; use formal forced movement.
        move = battle.move_unit(self.entrant, Position(8, 4), via_skill=True,
                                forced=True, triggered_by_reaction=True, max_distance=1)
        self.replacement = dict(start=move.start.to_dict(), end=move.end.to_dict(), cancelled=move.cancelled)


class CancelWindMovement(Trait):
    def __init__(self):
        super().__init__('实际位移取消见证')
        self.attempts = []

    def on_before_move(self, battle, context):
        if context.unit is self.owner and 'wind_demon_cut' in context.tags:
            self.attempts.append([cell.to_dict() for cell in context.path])
            context.cancelled = True


class YuanosukeWindAudit(MirrorCommonAudit):
    code = 'wind_demon_cut'

    def wind_board(self, *occupants):
        actor = create_hero('excel_r214', 1)
        # Keep the board small; the supported 4-cell route is entirely on it.
        battle = self.make_board([(actor, 3, 4), *((unit, x, y) for unit, x, y in occupants)],
                                 (actor, *(unit for unit, _, _ in occupants)))
        battle.fast_ai_simulation = False
        for unit, _, _ in occupants:
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense = 3
            unit.current_mana = 0
        actor.current_mana = 3
        return battle, actor

    @staticmethod
    def cadence(actor):
        return next(trait for trait in actor.traits if isinstance(trait, BladeCadence))

    @staticmethod
    def expected_cells():
        return {Position(8, 3), Position(8, 4), Position(8, 5)}

    @staticmethod
    def window_summary(window):
        if window is None:
            return None
        action = window.queued_action
        return dict(action_type=action.action_type, actor=action.actor_id, player=action.source_player_id,
                    segment=action.payload.get('segment_index'), count=action.payload.get('segment_count'),
                    origin=action.payload.get('origin_skill_code'),
                    cells=[cell.to_dict() for cell in action.target_cells],
                    target_ids=list(action.target_unit_ids), reactors=list(window.options_by_unit))

    def skip_segment(self, battle, segment):
        for _ in range(10):
            window = battle.pending_chain
            if window is None or window.queued_action.payload.get('segment_index') != segment:
                return
            battle.perform_action({'type': 'chain_skip'})
        self.fail('同一风魔攻段反应窗未结束')

    def wind_does_not_attack_after_a_rejected_or_interrupted_four_step_move(self):
        defender = create_hero('bard', 2)
        battle, actor = self.wind_board((defender, 8, 4))
        defender.current_mana = 1
        wind = actor.get_skill(self.code)
        legal = self.skill(actor, self.code, x=7, y=4)
        too_short = self.skill(actor, self.code, x=6, y=4, path=[{'x': x, 'y': 4} for x in range(4, 7)])
        initial = battle.skill_action_entry(actor, wind)['preview']['cells']
        self.assertIn({'x': 7, 'y': 4}, initial)
        self.assertIn({'x': 6, 'y': 4}, initial)
        detour = wind.routes(battle, actor)[Position(6, 4)]
        self.assertEqual((len(detour), detour[-1]), (4, Position(6, 4)))
        self.assertTrue(wind.can_use(battle, actor, self.skill(actor, self.code, x=6, y=4))[0])
        with self.assertRaises(ActionError):
            battle.perform_action(too_short)
        battle.blocked_cells.add((5, 4))
        with self.assertRaises(ActionError):
            battle.perform_action({**legal, 'path': [{'x': x, 'y': 4} for x in range(4, 8)]})
        self.assertEqual((actor.position, actor.current_mana, wind.uses_this_turn, defender.current_hp),
                         (Position(3, 4), 3, 0, 8))
        battle.blocked_cells.remove((5, 4))
        witness = CancelWindMovement().bind(actor)
        actor.traits.append(witness)
        self.play(battle, legal)
        self.assertEqual(witness.attempts, [[{'x': x, 'y': 4} for x in range(3, 8)]])
        self.assertIsNone(battle.pending_chain)
        self.assertEqual((actor.position, actor.normal_move_actions_used, actor.attacks_used, defender.current_hp),
                         (Position(3, 4), 0, 0, 8))
        loop_target = create_hero('bard', 2)
        loop_board, loop_owner = self.wind_board((loop_target, 3, 3))
        loop_witness = WindReceipts().bind(loop_owner)
        loop_owner.traits.append(loop_witness)
        loop = [{'x': x, 'y': 4} for x in (2, 3, 2, 3)]
        command = self.skill(loop_owner, self.code, x=3, y=4, path=loop, choice_code='up')
        self.assertIn({'x': 3, 'y': 4}, loop_owner.get_skill(self.code).preview(loop_board, loop_owner)['cells'])
        self.play(loop_board, command)
        self.assertEqual((loop_owner.position, loop_target.current_hp), (Position(3, 4), 7))
        self.assertEqual(loop_witness.moves[0]['path'][1:], loop)
        atomic_json(Path('outcome.json'), dict(initial_offered_landings=initial, shorter_rejected=True,
                    blocked_rejected=True, canceled_real_move=witness.attempts, owner=actor.position.to_dict(),
                    damage_after_cancel=8 - defender.current_hp,
                    four_step_route_to_nearer_landing=[cell.to_dict() for cell in detour],
                    real_four_step_return=loop, returning_hit_hp=loop_target.current_hp))

    def wind_four_steps_then_same_three_cell_arc_twice(self):
        center = create_hero('bard', 2)
        shoulder = create_hero('bard', 2)
        friendly = create_hero('bard', 1)
        outside = create_hero('bard', 2)
        battle, actor = self.wind_board((center, 8, 4), (shoulder, 8, 5),
                                        (friendly, 8, 3), (outside, 9, 4))
        center.current_mana = 2
        witness = WindReceipts().bind(actor)
        actor.traits.append(witness)
        command = self.skill(actor, self.code, x=7, y=4)
        damage = battle.damage_rule.calculate_damage(actor.stat('attack') - 1, 3)
        battle.perform_action(command)
        first = battle.pending_chain
        evidence = dict(command=command, actor_cell=actor.position.to_dict(), movement=witness.moves,
                        first=self.window_summary(first), free_damage_per_segment=damage)
        atomic_json(Path('outcome.json'), evidence)
        self.assertEqual(actor.position, Position(7, 4))
        self.assertEqual(witness.moves, [dict(start={'x': 3, 'y': 4}, end={'x': 7, 'y': 4},
                                               path=[{'x': x, 'y': 4} for x in range(3, 8)], via_skill=True)])
        self.assertIsNotNone(first)
        self.assertEqual(set(first.queued_action.target_cells), self.expected_cells())
        expected_targets = [center.unit_id, shoulder.unit_id, friendly.unit_id]
        self.assertCountEqual(first.queued_action.target_unit_ids, expected_targets)
        self.assertIn(center.unit_id, first.options_by_unit)
        self.assertEqual(first.queued_action.payload['segment_index'], 1)
        self.skip_segment(battle, 1)
        second = battle.pending_chain
        evidence['second'] = self.window_summary(second)
        evidence['after_first'] = [unit.current_hp for unit in (center, shoulder, friendly, outside)]
        atomic_json(Path('outcome.json'), evidence)
        self.assertIsNotNone(second)
        self.assertIsNot(first.queued_action, second.queued_action)
        self.assertEqual((second.queued_action.payload['segment_index'],
                          second.queued_action.payload['segment_count']), (2, 2))
        self.assertEqual(set(second.queued_action.target_cells), self.expected_cells())
        self.assertCountEqual(second.queued_action.target_unit_ids, expected_targets)
        self.assertIn(center.unit_id, second.options_by_unit)
        self.assertEqual(evidence['after_first'], [8 - damage, 8 - damage, 8 - damage, 8])
        self.settle(battle)
        evidence.update(after_second=[unit.current_hp for unit in (center, shoulder, friendly, outside)],
                        normal_move_actions=actor.normal_move_actions_used, ordinary_attacks=actor.attacks_used,
                        mana=actor.current_mana, delayed_evades=self.cadence(actor).pending_evades)
        atomic_json(Path('outcome.json'), evidence)
        self.assertEqual(evidence['after_second'], [8 - 2 * damage, 8 - 2 * damage, 8 - 2 * damage, 8])
        self.assertEqual((actor.normal_move_actions_used, actor.attacks_used, actor.current_mana), (0, 0, 3))
        self.assertEqual(self.cadence(actor).pending_evades, 0)

    def wind_evasion_keeps_original_cells_next_segment_adds_entrant_and_grants_delayed_credit(self):
        evader = create_hero('excel_r168', 2)
        stayer = create_hero('bard', 2)
        entrant = create_hero('bard', 2)
        battle, actor = self.wind_board((evader, 8, 4), (stayer, 8, 5), (entrant, 9, 3))
        evader.current_mana, entrant.current_mana = 0.5, 1
        cadence = self.cadence(actor)
        witness = WindReceipts(evader, entrant).bind(actor)
        actor.traits.append(witness)
        battle.perform_action(self.skill(actor, self.code, x=7, y=4))
        first = battle.pending_chain
        self.assertIsNotNone(first)
        self.assertEqual((first.queued_action.payload['segment_index'], first.current_unit_id()),
                         (1, evader.unit_id))
        self.assertIn('evasion', {option.action_code for option in first.options_by_unit[evader.unit_id]})
        self.assertNotIn(entrant.unit_id, first.queued_action.target_unit_ids)
        battle.perform_action(dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=9, y=4))
        self.skip_segment(battle, 1)
        second = battle.pending_chain
        evidence = dict(first=self.window_summary(first), second=self.window_summary(second),
                        replacement=witness.replacement, evader_cell=evader.position.to_dict(),
                        after_first=[unit.current_hp for unit in (evader, stayer, entrant)],
                        delayed_evades=cadence.pending_evades, current_evades=cadence.evades_this_turn)
        atomic_json(Path('outcome.json'), evidence)
        self.assertEqual((evader.position, evader.current_mana), (Position(9, 4), 0))
        self.assertEqual(witness.replacement, dict(start={'x': 9, 'y': 3}, end={'x': 8, 'y': 4}, cancelled=False))
        self.assertEqual(evader.current_hp, 8)
        self.assertLess(entrant.current_hp, 8)
        self.assertLess(stayer.current_hp, 8)
        self.assertEqual(set(first.queued_action.target_cells), self.expected_cells())
        self.assertCountEqual(first.queued_action.target_unit_ids, [evader.unit_id, stayer.unit_id])
        self.assertIsNotNone(second)
        self.assertEqual(second.queued_action.payload['segment_index'], 2)
        self.assertEqual(set(second.queued_action.target_cells), self.expected_cells())
        self.assertCountEqual(second.queued_action.target_unit_ids, [entrant.unit_id, stayer.unit_id])
        self.assertIn(entrant.unit_id, second.options_by_unit)
        self.settle(battle)
        self.assertEqual(evader.current_hp, 8)
        self.assertLess(entrant.current_hp, 8)
        self.assertAlmostEqual(8 - stayer.current_hp, 8 - entrant.current_hp)
        self.assertEqual((cadence.pending_evades, cadence.evades_this_turn), (1, 0))
        self.advance(battle, actor)
        evidence.update(after_second=[unit.current_hp for unit in (evader, stayer, entrant)],
                        next_owner_credits=cadence.evades_this_turn, next_pending=cadence.pending_evades)
        atomic_json(Path('outcome.json'), evidence)
        self.assertEqual((cadence.pending_evades, cadence.evades_this_turn), (0, 1))
        self.assertEqual(actor.get_skill('evasion').mana_cost_for_payload(battle, actor, {}), 0)
