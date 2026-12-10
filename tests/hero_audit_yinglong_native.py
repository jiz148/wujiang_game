"""R161 browser pattern controls and real cross-source Split resolution."""

import json
from pathlib import Path
import random
import unittest
from unittest.mock import patch

from hero_audit_lev_native import LevNativeGrids
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class YinglongNativeGrids(unittest.TestCase):
    @staticmethod
    def board(placements, order, *, width=12, height=11):
        battle = core.Battle(width=width, height=height)
        battle.chess_rng = random.Random(2)
        for unit, x, y in placements:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        return battle

    @staticmethod
    def payload(actor, code, cells):
        if code == 'attack':
            return dict(type='attack', unit_id=actor.unit_id, cells=cells)
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code, cells=cells)

    def settle(self, battle, action):
        battle.perform_action(action)
        for _ in range(8):
            if battle.pending_chain is None:
                break
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNone(battle.pending_chain)
        self.assertIsNone(battle.pending_damage_choice)

    def select(self, view, battle, actor, code):
        entry = next(action for action in battle.action_snapshot_for(actor)['actions'] if action['code'] == code)
        self.assertTrue(entry['available'])
        self.assertEqual(entry['preview']['selection']['mode'], 'pattern_cells')
        view.eval('selectAction(' + json.dumps(entry) + ')')

    def click(self, view, stages, name, position, highlights, *, ready, occupant=None):
        args = [*position, {'id': occupant.unit_id} if occupant is not None else None]
        view.eval('onBoardClick(...' + json.dumps(args) + ')')
        cells, shown, next_cells, covered, actual_ready = json.loads(view.eval(
            'JSON.stringify([stagedPatternCells(), [...currentPreview().secondaryCellKeys], '
            '[...currentPreview().cellKeys], [...currentPreview().destinationCellKeys], '
            'canCompleteTargetSelection()])'))
        self.assertCountEqual(shown, highlights)
        self.assertEqual(actual_ready, ready)
        stages[name] = dict(cells=cells, highlighted=shown, available=next_cells, covered=covered, ready=actual_ready)
        return cells

    def native_twin_rays_and_breath_confirm_only_the_selected_patterns(self):
        dragon = create_hero('excel_r161', 1)
        east, south, edge, outside = (create_hero('elite_soldier', 2) for _ in range(4))
        battle = self.board([(dragon, 3, 5), (east, 7, 5), (south, 3, 9), (edge, 0, 5), (outside, 1, 5)],
                            (dragon, east))
        dragon.current_mana = 0
        for unit in (east, south, edge, outside):
            unit.max_health = unit.current_hp = 8
            unit.current_mana, unit.base_stats.defense = 0, 1
        self.assertEqual(dragon.targeting_range(), 4)
        view, hashes = LevNativeGrids.native_browser()
        stages = {}

        self.select(view, battle, dragon, 'attack')
        self.click(view, stages, 'east-direction', (4, 5), ['4,5'], ready=False)
        self.assertIn('7,5', stages['east-direction']['covered'])
        self.assertNotIn('7,5', stages['east-direction']['available'])
        self.click(view, stages, 'far-target-is-not-direction', (7, 5), ['4,5'], ready=False, occupant=east)
        markers = self.click(view, stages, 'south-direction', (3, 6), ['4,5', '3,6'], ready=True)
        rays = {core.Position(x, 5) for x in range(4, 8)} | {core.Position(3, y) for y in range(6, 10)}
        self.assertCountEqual(stages['south-direction']['covered'], [f'{cell.x},{cell.y}' for cell in rays])
        attack = self.payload(dragon, 'attack', markers)
        declared = battle.build_queued_action(attack)
        self.assertCountEqual(declared.target_cells, rays)
        self.assertCountEqual(declared.target_unit_ids, (east.unit_id, south.unit_id))
        self.settle(battle, attack)
        self.assertEqual((east.current_hp, south.current_hp, edge.current_hp, outside.current_hp,
                          dragon.attacks_used, dragon.current_mana), (7, 7, 8, 8, 1, 0))

        code = 'remote_dragon_breath'
        self.select(view, battle, dragon, code)
        self.click(view, stages, 'breath-first', (4, 5), ['4,5'], ready=False)
        self.click(view, stages, 'breath-interior-half', (4, 6), ['4,5', '4,6'], ready=False)
        self.click(view, stages, 'breath-three', (5, 5), ['4,5', '4,6', '5,5'], ready=False)
        self.click(view, stages, 'breath-interior-full', (5, 6), ['4,5', '4,6', '5,5', '5,6'], ready=True)
        self.select(view, battle, dragon, code)
        self.click(view, stages, 'breath-edge-first', (0, 5), ['0,5'], ready=False, occupant=edge)
        clipped = self.click(view, stages, 'breath-edge-pair', (0, 6), ['0,5', '0,6'], ready=True)
        self.assertEqual(view.eval('unconfirmedSubmissions'), 0)
        breath = self.payload(dragon, code, clipped)
        area = battle.build_queued_action(breath)
        self.assertCountEqual(area.target_cells, [core.Position(0, 5), core.Position(0, 6)])
        self.assertEqual(area.target_unit_ids, [edge.unit_id])
        self.settle(battle, breath)
        self.assertEqual((edge.current_hp, outside.current_hp, dragon.current_mana,
                          dragon.get_skill(code).uses_this_turn), (7, 8, 0, 1))
        atomic_json(Path('outcome.json'), dict(source_sha256=hashes, stages=stages, attack=attack,
                    rays=sorted((cell.x, cell.y) for cell in rays), attack_targets=declared.target_unit_ids,
                    breath=breath, breath_targets=area.target_unit_ids, hp=[east.current_hp, south.current_hp,
                                                                          edge.current_hp, outside.current_hp]))

    @staticmethod
    def clones(battle, source):
        return [unit for unit in battle.all_units() if unit.is_clone and unit.summoner_id == source.unit_id]

    def native_split_swaps_with_a_live_same_name_clone_from_another_ally(self):
        older_source, hostile, actor = (create_hero('excel_r161', side) for side in (1, 2, 1))
        battle = self.board([(older_source, 3, 4), (hostile, 14, 4), (actor, 9, 4)],
                            (older_source, hostile, actor), width=18, height=10)
        for source, hp in ((older_source, 1.75), (hostile, 1.5), (actor, 1.25)):
            source.max_health, source.current_hp, source.current_mana = 2, hp, 1.5
        earlier = ((2, 3), (4, 4), (3, 5))
        opposing = ((13, 3), (15, 4), (14, 5))
        selected = ((8, 4), (9, 3), (9, 5))
        code = 'split'

        def next_turn(source):
            for _ in range(5):
                if battle.current_turn_unit() is source:
                    return
                self.settle(battle, {'type': 'end_turn'})
            self.fail(f'未进入 {source.unit_id} 的本人轮')

        def summon(source, positions):
            start = source.position
            random.seed(2)
            battle.chess_rng.seed(2)
            self.settle(battle, self.payload(source, code, [dict(x=x, y=y) for x, y in positions]))
            self.assertEqual(source.position, start)
            copies = self.clones(battle, source)
            self.assertCountEqual([unit.position for unit in copies], [core.Position(*xy) for xy in positions])
            return copies

        saved_rng = random.getstate()
        try:
            old_group = summon(older_source, earlier)
            next_turn(hostile)
            opposing_group = summon(hostile, opposing)
            next_turn(actor)
            old = next(copy for copy in old_group if copy.position == core.Position(*earlier[0]))
            old_pos, origin = old.position, actor.position
            self.assertGreater(battle.distance_between_units(actor, old), actor.targeting_range())
            self.assertTrue(all(copy.name == actor.name for copy in (*old_group, *opposing_group)))
            unchanged = {unit.unit_id: unit.position for unit in (*old_group, *opposing_group) if unit is not old}

            view, hashes = LevNativeGrids.native_browser()
            stages = {}
            self.select(view, battle, actor, code)
            self.click(view, stages, 'split-first', selected[0], ['8,4'], ready=False)
            self.click(view, stages, 'split-other-sources-occupied', earlier[0], ['8,4'], ready=False, occupant=old)
            self.click(view, stages, 'split-second', selected[1], ['8,4', '9,3'], ready=False)
            chosen = self.click(view, stages, 'split-third', selected[2], ['8,4', '9,3', '9,5'], ready=True)
            self.assertEqual(view.eval('unconfirmedSubmissions'), 0)
            action = self.payload(actor, code, chosen)
            draw = {}

            def draw_earlier_copy(candidates, *, action_name, **kwargs):
                self.assertEqual(action_name, '分身制造换位对象')
                fresh = self.clones(battle, actor)
                self.assertEqual(len(fresh), 3)
                ids = [unit.unit_id for unit in candidates]
                self.assertCountEqual(ids, [unit.unit_id for unit in (*old_group, *fresh)])
                self.assertTrue(set(ids).isdisjoint(unit.unit_id for unit in opposing_group))
                draw.update(candidates=ids, selected=old.unit_id, controlled_index=ids.index(old.unit_id))
                return candidates[draw['controlled_index']]

            random.seed(1)
            battle.chess_rng.seed(1)
            with patch.object(battle, 'roll_chance', wraps=battle.roll_chance) as coin, \
                    patch.object(battle, 'choose_random', side_effect=draw_earlier_copy) as lottery:
                self.settle(battle, action)
            self.assertEqual(coin.call_count, 1)
            self.assertEqual(coin.call_args.args, (0.5,))
            self.assertEqual(lottery.call_count, 1)
            self.assertEqual((actor.position, old.position, old.summoner_id, battle.controlling_hero_id(old),
                              old.current_hp, actor.current_hp, actor.current_mana, actor.turn_ready),
                             (old_pos, origin, older_source.unit_id, older_source.unit_id, 1.75, 1.25, 0, False))
            self.assertEqual({unit.unit_id: unit.position for unit in (*old_group, *opposing_group)
                              if unit is not old}, unchanged)
            fresh = self.clones(battle, actor)
            self.assertCountEqual([unit.position for unit in fresh], [core.Position(*xy) for xy in selected])
            self.assertTrue(all(unit.current_hp == 1.25 and battle.controlling_hero_id(unit) == actor.unit_id
                                for unit in fresh))
            atomic_json(Path('outcome.json'), dict(source_sha256=hashes, stages=stages, action=action,
                        old_source=older_source.unit_id, opposing_source=hostile.unit_id, draw=draw,
                        actor_from=origin.to_dict(), actor_to=actor.position.to_dict(),
                        old_clone_to=old.position.to_dict(), old_clone_controller=battle.controlling_hero_id(old),
                        old_hp=old.current_hp, actor_hp=actor.current_hp, mana=actor.current_mana,
                        no_swap_seed=2, swap_coin_seed=1, controlled_recipient=old.unit_id))
        finally:
            random.setstate(saved_rng)
