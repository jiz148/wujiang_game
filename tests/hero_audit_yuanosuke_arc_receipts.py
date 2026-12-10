"""R214 equal declared areas and native Standard arc risk."""
from pathlib import Path
import random

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero
from wujiang.tactical.engine.core import Trait
from wujiang.tools.ai_stress import atomic_json


class ReplaceAfterRealEvasion(Trait):
    def __init__(self, evader, entrant):
        super().__init__('猿之助原格现场见证')
        self.evader = evader
        self.entrant = entrant
        self.moves = []
        self.hits = []

    def on_chain_reaction_resolved(self, battle, declared, response):
        if (declared.actor_id != self.owner.unit_id or response.actor_id != self.evader.unit_id
                or response.payload.get('action_code') != 'evasion'):
            return
        # The incoming unit's move is controlled. Native Evasion has already
        # vacated the cell, and this uses production forced movement.
        forced = battle.move_unit(self.entrant, Position(11, 1), via_skill=True,
                                  forced=True, triggered_by_reaction=True, max_distance=1)
        self.moves.append(dict(evader=self.evader.position.to_dict(),
                               start=forced.start.to_dict(), end=forced.end.to_dict(),
                               cancelled=forced.cancelled,
                               queued_area=[cell.to_dict() for cell in declared.target_cells],
                               real_occupants=[unit.unit_id for unit in
                                               battle.effect_units_at_cells(declared.target_cells)]))

    def on_battle_damage(self, battle, context):
        if context.source is self.owner:
            self.hits.append(dict(target=context.target.unit_id, amount=context.actual_damage,
                                  is_skill=context.is_skill, owner=context.source.player_id))


class YuanosukeArcReceipts(LucunChoices):
    @staticmethod
    def arc(actor, target, direction):
        return dict(type='attack', unit_id=actor.unit_id, choice_code=direction,
                    target_unit_id=target.unit_id, **target.position.to_dict())

    def identical_clipped_area_hits_late_enemy_only_with_actual_ordinary_arc(self):
        evidence = {}
        for mode in ('arc', 'lily'):
            source = create_hero('excel_r214', 1)
            evader = create_hero('excel_r168', 2)
            stayer, entrant = [create_hero('bard', 2) for _ in range(2)]
            units = ((source, (10, 0)), (evader, (11, 1)), (stayer, (11, 0)), (entrant, (10, 2)))
            seed = self.audit_spec['seed']
            random.seed(seed)
            battle = core.Battle(width=12, height=12)
            battle.fast_ai_simulation = False
            battle.record_live_visual_events = False
            battle.chess_rng = random.Random(seed)
            for unit, xy in units:
                battle.add_unit(unit, Position(*xy))
                unit.current_mana = 0
                unit.current_hp = unit.max_health = 8
                unit.base_stats.defense = 4
            battle.configure_turn_order([unit.unit_id for unit, _ in units])
            battle.start_battle()
            evader.current_mana, entrant.current_mana = 0.5, 1
            witness = ReplaceAfterRealEvasion(evader, entrant).bind(source)
            source.traits.append(witness)
            cells = [Position(11, 0), Position(11, 1)]
            command = (self.arc(source, evader, 'right') if mode == 'arc'
                       else self.skill(source, 'lily_cut', cells=[cell.to_dict() for cell in cells]))
            battle.perform_action(command)
            window = battle.pending_chain
            self.assertIsNotNone(window)
            action = window.queued_action
            row = dict(command=command, area_before=[cell.to_dict() for cell in action.target_cells],
                       original_target_ids=list(action.target_unit_ids),
                       evader=evader.unit_id, stayer=stayer.unit_id, late_enemy=entrant.unit_id)
            evidence[mode] = row
            self.evidence(contrasts=evidence)
            self.assertCountEqual(action.target_cells, cells)
            self.assertCountEqual(action.target_unit_ids, [evader.unit_id, stayer.unit_id])
            self.assertEqual(window.current_unit_id(), evader.unit_id)
            self.assertIn('evasion', {option.action_code for option in window.options_by_unit[evader.unit_id]})
            self.assertNotIn(entrant.unit_id, window.options_by_unit)
            battle.perform_action(dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=11, y=2))
            self.settle(battle)
            row.update(area_after=[cell.to_dict() for cell in action.target_cells],
                       moves=witness.moves, hits=witness.hits,
                       hp=[unit.current_hp for unit in (evader, stayer, entrant)],
                       actual_evasion_mana=evader.current_mana, late_enemy_mana=entrant.current_mana,
                       basic_attack_slots_used=source.attacks_used)
            self.evidence(contrasts=evidence, controlled_intervention='实际回避后调用正式强制位移，让另一敌军进入原格。')
            self.assertCountEqual(action.target_cells, cells)
            self.assertEqual((evader.position, entrant.position), (Position(11, 2), Position(11, 1)))
            self.assertEqual((evader.current_hp, evader.current_mana, entrant.current_mana), (8, 0, 1))
            self.assertEqual(len(witness.moves), 1)
            moved = witness.moves[0]
            self.assertFalse(moved['cancelled'])
            self.assertCountEqual(moved['queued_area'], [cell.to_dict() for cell in cells])
            self.assertCountEqual(moved['real_occupants'], [stayer.unit_id, entrant.unit_id])
            expected_targets = [stayer.unit_id, entrant.unit_id] if mode == 'arc' else [stayer.unit_id]
            self.assertCountEqual([hit['target'] for hit in witness.hits], expected_targets)
            self.assertTrue(all(hit['is_skill'] == (mode == 'lily') and hit['owner'] == 1 for hit in witness.hits))
            self.assertEqual(row['hp'], [8, 7.5, 7.5] if mode == 'arc' else [8, 7.75, 8])
            self.assertEqual(source.attacks_used, int(mode == 'arc'))
        self.assertCountEqual(evidence['arc']['area_before'], evidence['lily']['area_before'])
        self.assertCountEqual(evidence['arc']['area_after'], evidence['lily']['area_after'])

    def standard_arc_chooses_two_enemy_kills_and_avoids_other_legal_friendly_kill(self):
        source = create_hero('excel_r214', 1)
        north, south, reserve = [create_hero('bard', 2) for _ in range(3)]
        ally = create_hero('bard', 1)
        board = self.board([(source, 5, 5), (north, 6, 4), (south, 6, 6), (ally, 5, 6), (reserve, 15, 10)],
                           (source, north, ally, south, reserve))
        source.current_mana = 0
        for unit in (north, south, ally):
            unit.current_hp, unit.base_stats.defense, unit.current_mana = 0.5, 4, 0
        occupied = {unit.position for unit in (north, south, ally)}
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(source.position) if cell not in occupied)
        good = self.arc(source, north, 'right')
        bad = self.arc(source, south, 'down_right')
        self.assertCountEqual(board.build_queued_action(good).target_unit_ids, [north.unit_id, south.unit_id])
        self.assertCountEqual(board.build_queued_action(bad).target_unit_ids, [south.unit_id, ally.unit_id])
        self.save_board(board, source, '向右弧形杀两个敌军；右下也是合法弧面，但会同时击破己方半血单位。')

        def settle(world, action):
            actor = world.get_unit(source.unit_id)
            queued = world.build_queued_action(action)
            self.play(world, action)
            return dict(directions=action.get('choice_code'), actual_targets=sorted(queued.target_unit_ids),
                        defeated=sorted(unit.unit_id for unit in (north, south, ally) if unit.unit_id not in world.units),
                        actual_ordinary_attacks=actor.attacks_used)

        manual_good = settle(board, good)
        manual_bad = settle(self.restore(), bad)
        standard_board = self.restore()
        choice, candidates = self.standard(standard_board, standard_board.get_unit(source.unit_id))
        self.evidence(manual_good=manual_good, manual_bad=manual_bad, standard=choice, candidates=candidates)
        self.assertEqual(manual_good['defeated'], sorted([north.unit_id, south.unit_id]))
        self.assertEqual(manual_bad['defeated'], sorted([ally.unit_id, south.unit_id]))
        self.assertEqual(choice.get('type'), 'attack')
        actual = settle(standard_board, choice)
        self.evidence(manual_good=manual_good, manual_bad=manual_bad, standard=choice, standard_result=actual,
                      candidates=candidates)
        self.assertEqual(actual, manual_good)
