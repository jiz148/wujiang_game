"""R197 edge cases for the shared actions and its two passive generations."""

import json
from pathlib import Path
import random

from hero_audit_big_stone_ai import BigStoneChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.common import PassiveEvasionSkill
from wujiang.tactical.heroes.mechanics.stone_people import MediumStoneSummon, stone_summon_anchors
from wujiang.tactical.heroes.registry import create_hero


class BigStoneEdges(BigStoneChoices):
    def knockback_grants_shield_when_blocked_and_expires_at_turn_end(self):
        owner, rival = create_hero('excel_r197', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (rival, 8, 5)], (rival, owner))
        owner.current_mana = 1
        board.blocked_cells.update({(9, 4), (9, 5), (9, 6)})
        before = owner.current_hp
        board.perform_action(self.attack(rival, owner) | dict(x=7, y=5))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        owner.physical_immunity = True
        self.play(board, dict(type='chain_react', unit_id=owner.unit_id, action_code='knockback'))
        self.assertEqual((rival.position, owner.total_shields(), owner.current_mana, owner.current_hp),
                         (Position(8, 5), 1, 0, before))
        self.assertFalse(self.spawned(board, owner, 'medium_stone'))
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), owner)
        self.assertEqual(owner.total_shields(), 0)

    def knockback_push_destination_blocks_passive_placement(self):
        owner, rival = create_hero('excel_r197', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (rival, 8, 5)], (rival, owner))
        owner.current_hp, owner.current_mana = 0.25, 1
        rival.base_stats.attack, rival.base_stats.attack_range = 8, 1
        anchor = Position(8, 3)
        open_cells = set(board.unit_cells(owner)) | {rival.position}
        open_cells |= {anchor.offset(dx, dy) for dx in range(2) for dy in range(2)}
        board.blocked_cells.update((x, y) for x in range(2, 11) for y in range(2, 11)
                                   if Position(x, y) not in open_cells)
        self.assertEqual(stone_summon_anchors(board, owner, MediumStoneSummon(1)), [anchor])
        board.perform_action(self.attack(rival, owner))
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.play(board, dict(type='chain_react', unit_id=owner.unit_id, action_code='knockback'))
        self.assertEqual(rival.position, Position(9, 4))
        self.assertEqual((owner.current_hp, owner.total_shields(), owner.current_mana), (0.25, 0, 0))
        self.assertFalse(self.spawned(board, owner, 'medium_stone'))
        self.assertFalse(stone_summon_anchors(board, owner, MediumStoneSummon(1)))

    def independent_attacks_count_and_cancelled_attack_does_not(self):
        owner, rival = create_hero('excel_r197', 1), create_hero('bard', 2)
        owner.skills.append(PassiveEvasionSkill().bind(owner))
        board = self.board([(owner, 5, 5), (rival, 8, 5)], (rival, owner))
        owner.current_hp = owner.max_health = 10
        owner.current_mana = 2
        rival.base_stats.attack, rival.base_attack_actions_per_turn = 5, 3
        action = self.attack(rival, owner) | dict(x=7, y=5)
        board.perform_action(action)
        self.assertIsNotNone(board.pending_chain)
        rival.cannot_attack = True
        self.settle(board)
        self.assertEqual((rival.attacks_used, owner.current_hp), (1, 10))
        self.assertFalse(self.spawned(board, owner, 'medium_stone'))
        rival.cannot_attack = False
        for count in (1, 2):
            self.play(board, action)
            self.assertEqual((len(self.spawned(board, owner, 'medium_stone')), owner.current_hp),
                             (count, 10 - count * 0.5))

    def settled_hits_split_both_generations_after_reflected_attacker_death(self):
        branches = []
        for seed, destroyed in ((1, True), (0, False)):
            with self.subTest(seed=seed):
                large = create_hero('excel_r197', 1)
                knight = create_hero('excel_r236', 1)
                rival = create_hero('excel_r105', 2)
                reserve = create_hero('bard', 2)
                board = self.board(
                    [(large, 5, 3), (knight, 7, 6), (rival, 6, 6), (reserve, 12, 8)],
                    (large, rival, knight, reserve), reserved=2, background_side=2,
                )
                mount = board.mounted_unit_for(knight)
                self.assertIsNotNone(mount)
                self.assertEqual(mount.mount_owner_id, knight.unit_id)
                medium_cell = Position(4, 6)
                self.assertIn(medium_cell, large.get_skill('summon_medium_stone').available_cells(board, large))
                self.play(board, self.cast_stone(large, medium_cell))
                medium, = self.spawned(board, large, 'medium_stone')
                self.assertFalse(self.spawned(board, medium, 'small_stone'))
                self.advance(board, rival)

                for unit in (large, medium, mount):
                    unit.current_hp = unit.max_health = 10
                for unit in (large, medium, knight, mount, rival):
                    unit.current_mana = 0
                rival.base_stats.attack, rival.base_stats.defense, rival.base_stats.attack_range = 8, 2, 1
                rival.current_hp, rival.max_health = 0.125, 1
                self.assertEqual(len(board.units), 30)
                self.assertTrue(large.get_skill('summon_medium_stone').available_cells(board, large))
                self.assertTrue(medium.get_skill('summon_small_stone').available_cells(board, medium))

                action = dict(type='attack', unit_id=rival.unit_id)
                target_ids = board.build_queued_action(action).target_unit_ids
                self.assertCountEqual(target_ids, (large.unit_id, medium.unit_id, mount.unit_id))
                random.seed(seed)
                self.play(board, action)

                stone_hps = (large.current_hp, medium.current_hp, mount.current_hp)
                self.assertEqual(stone_hps, (9, 9, 9))
                self.assertEqual(rival.unit_id not in board.units, destroyed)
                self.assertIn(reserve.unit_id, board.units)
                self.assertIsNone(board.winner)
                other_medium, = [child for child in self.spawned(board, large, 'medium_stone') if child is not medium]
                new_small, = self.spawned(board, medium, 'small_stone')
                for stone, child, cells in ((large, other_medium, 4), (medium, new_small, 1)):
                    occupied = board.unit_cells(child)
                    self.assertEqual((child.player_id, child.summoner_id, len(occupied)),
                                     (stone.player_id, stone.unit_id, cells))
                    self.assertTrue(any(a.distance_to(b) == 1
                                        for a in occupied for b in board.unit_cells(stone)))
                branches.append(dict(
                    seed=seed, action=action, targets=target_ids, large_hp=stone_hps[0],
                    medium_hp=stone_hps[1], mount_hp=stone_hps[2], attacker_destroyed=destroyed,
                    reserve_alive=reserve.alive, new_medium_position=other_medium.position.to_dict(),
                    new_small_position=new_small.position.to_dict(),
                    new_medium_parent=other_medium.summoner_id, new_small_parent=new_small.summoner_id,
                ))
        self.outcome(branches=branches)

    def medium_shield_without_space_then_second_hit_with_space(self):
        owner, rival = create_hero('excel_r197', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (rival, 10, 5)], (owner, rival), reserved=1)
        self.play(board, self.cast_stone(owner, Position(8, 5)))
        medium, = self.spawned(board, owner, 'medium_stone')
        self.advance(board, rival)
        body = set(board.unit_cells(medium))
        blocked = {cell.offset(dx, dy) for cell in body for dx in (-1, 0, 1) for dy in (-1, 0, 1)} - body
        walls = {(cell.x, cell.y) for cell in blocked if board.unit_at(cell) is None}
        board.blocked_cells.update(walls)
        medium.shields = 2
        rival.base_attack_actions_per_turn = 2
        action = self.attack(rival, medium) | dict(x=9, y=5)
        self.assertFalse(medium.get_skill('summon_small_stone').available_cells(board, medium))
        self.play(board, action)
        self.assertEqual((medium.current_hp, medium.total_shields()), (medium.max_health, 1))
        self.assertFalse(self.spawned(board, medium, 'small_stone'))
        board.blocked_cells.difference_update(walls)
        self.assertTrue(medium.get_skill('summon_small_stone').available_cells(board, medium))
        self.assertFalse(self.spawned(board, medium, 'small_stone'))
        self.play(board, action)
        self.assertEqual((medium.current_hp, medium.total_shields(), len(self.spawned(board, medium, 'small_stone'))),
                         (medium.max_health, 0, 1))

    def pierce_clipping_native_selection_cost_and_reset(self):
        import quickjs

        owner, edge, inside = create_hero('excel_r197', 1), create_hero('bard', 2), create_hero('bard', 2)
        board = self.board([(owner, 1, 4), (edge, 0, 4), (inside, 4, 4)], (owner, edge, inside))
        owner.current_mana, edge.current_hp, edge.shields = 3, 0.25, 1
        edge.base_stats.defense = 2
        skill = owner.get_skill('pierce')
        snapshot = next(action for action in board.action_snapshot_for(owner)['actions'] if action['code'] == skill.code)
        self.assertEqual(snapshot['preview']['target_unit_ids'], [])
        source = Path(__file__).resolve().parents[1] / 'static' / 'tactical' / 'targeting.js'
        context = quickjs.Context()
        context.eval('const state = {selectedActionCode:"pierce", stagedPayload:null};'
                     + 'const actualAction = ' + json.dumps(snapshot) + ';'
                     + 'const hoveredAction = () => actualAction; const selectedAction = hoveredAction;'
                     + 'const isGameOver = () => false; const isRespawnMode = () => false;'
                     + 'const positionKey = p => p.x + "," + p.y;'
                     + 'const positionsToSet = cells => new Set(cells.map(positionKey));')
        context.eval('\n'.join(line.removeprefix('export ') for line in source.read_text(encoding='utf-8').splitlines()
                               if not line.startswith('import ')))
        clipped = [dict(x=0, y=4)]
        straight = [dict(x=4, y=4), dict(x=5, y=4)]
        for cells, expected in ((straight[:1], False), (straight, True), (clipped, True)):
            context.eval('setStagedPatternCells(' + json.dumps(cells) + ');')
            shown = json.loads(context.eval('JSON.stringify([...currentPreview().secondaryCellKeys])'))
            self.assertCountEqual(shown, [f"{cell['x']},{cell['y']}" for cell in cells])
            self.assertEqual(context.eval('patternSelectionCanComplete(actualAction)'), expected)
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(owner, skill.code, cells=straight[:1]))
        action = self.skill(owner, skill.code, cells=clipped)
        self.play(board, action)
        self.assertEqual((edge.total_shields(), edge.current_hp, owner.current_mana), (0, 0.25, 1.5))
        self.play(board, action)
        self.assertEqual((edge.alive, owner.current_mana, skill.uses_this_turn), (False, 0, 2))
        owner.current_mana = 1.5
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(owner, skill.code, cells=straight))
        self.advance(board, owner)
        self.assertEqual(skill.uses_this_turn, 0)
        owner.current_mana = 1
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(owner, skill.code, cells=straight))
        owner.current_mana = 1.5
        hp = inside.current_hp
        self.play(board, self.skill(owner, skill.code, cells=straight))
        self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 1))
        self.assertLess(inside.current_hp, hp)

    def harden_can_be_recast_only_after_its_defense_expires(self):
        owner, rival = create_hero('excel_r197', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (rival, 9, 5)], (owner, rival))
        owner.current_mana = 3
        skill = owner.get_skill('harden')
        cast = self.skill(owner, skill.code)
        self.play(board, cast)
        with self.assertRaises(ActionError):
            board.perform_action(cast)
        self.assertEqual((owner.current_mana, owner.stat('defense'), skill.uses_this_turn), (2, 6, 1))
        self.advance(board, owner)
        self.assertEqual(skill.uses_this_turn, 0)
        with self.assertRaises(ActionError):
            board.perform_action(cast)
        self.assertEqual(owner.stat('defense'), 6)
        self.advance(board, owner)
        self.assertEqual(owner.stat('defense'), 5)
        self.play(board, cast)
        self.assertEqual((owner.stat('defense'), skill.uses_this_turn), (6, 1))
