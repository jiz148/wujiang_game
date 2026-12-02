"""Wall Ghost's shared skills through formal combat and standard AI decisions."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class WallGhostCommon(GoldHornAudit):
    compare = GreatGodChoices.compare

    def small_chamber(self, positions, *, actions_spent=False):
        actor = create_hero('excel_r153', 1)
        enemies = [create_hero('elite_soldier', 2) for _ in positions]
        battle = self.make_board([(actor, 1, 5), *((enemy, *cell) for enemy, cell in zip(enemies, positions))],
                                 (actor, *enemies))
        # A narrow entrance leaves insufficient unoccupied floor for 12 new walls.
        cells = {(x, 5) for x in range(8)} | {(2, 4), (3, 4), (4, 4)}
        occupied = {(cell.x, cell.y) for unit in battle.all_units() for cell in battle.unit_cells(unit)}
        battle.blocked_cells.update((x, y) for x in range(10) for y in range(14)
                                    if (x, y) not in cells and (x, y) not in occupied)
        self.assertFalse(actor.get_skill('wall_ghost_maze').can_use(battle, actor)[0])
        actor.get_skill('wall_ghost_form').uses_this_battle = 1
        if actions_spent:
            actor.attacks_used = actor.attack_actions_per_turn()
            actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        return battle, actor, enemies

    def pierce_free_choice(self):
        battle, actor, (first, second, edge) = self.small_chamber([(2, 5), (3, 5), (0, 5)], actions_spent=True)
        actor.current_mana = 4.5
        first.current_hp = second.current_hp = 0.125
        edge.max_health = edge.current_hp = 12
        edge.shields = 1
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'pierce',
                'cells': [core.Position(x, 5).to_dict() for x in (2, 3)]}
        clipped = cast | {'cells': [core.Position(0, 5).to_dict()]}
        for bad in ([2], [3, 4]):
            with self.assertRaises(core.ActionError):
                battle.perform_action(cast | {'cells': [core.Position(x, 5).to_dict() for x in bad]})
        self.assertEqual(actor.current_mana, 4.5)

        def play(board, action):
            source, shielded = board.get_unit(actor.unit_id), board.get_unit(edge.unit_id)
            skill = source.get_skill('pierce')
            board.perform_action(action)
            self.settle(board)
            self.assertNotIn(first.unit_id, board.units)
            self.assertNotIn(second.unit_id, board.units)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (3, 1))
            board.perform_action(clipped)
            self.settle(board)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1.5, 2))
            self.assertEqual((shielded.current_hp, shielded.total_shields()), (12, 0))
            with self.assertRaises(core.ActionError):
                board.perform_action(clipped)
            self.assertEqual(source.current_mana, 1.5)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            board.perform_action(clipped)
            self.settle(board)
            self.assertLess(shielded.current_hp, 12)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 1))
            return dict(defeated=[first.unit_id, second.unit_id], edge_hp=shielded.current_hp, mana=source.current_mana)

        self.compare(battle, actor, '相邻的两格均有残血敌将，边缘另有一名戴盾敌将', cast, play)

    def drain_free_choice(self):
        battle, actor, (charged, empty) = self.small_chamber([(2, 5), (2, 4)], actions_spent=True)
        charged.current_mana, empty.current_mana, actor.current_mana = 3, 0, 0
        hp = charged.current_hp
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'drain_mana',
                'target_unit_id': charged.unit_id}

        def play(board, action):
            source, target, decoy = (board.get_unit(unit.unit_id) for unit in (actor, charged, empty))
            self.assertEqual(action['target_unit_id'], target.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.current_mana, target.current_mana, target.current_hp, decoy.current_mana),
                             (1, 2, hp, 0))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            self.assertEqual((source.current_mana, target.current_mana), (1, 2))
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            source.current_mana, target.current_mana = source.max_mana() - 0.25, 0.5
            board.perform_action(cast)
            self.settle(board)
            self.assertEqual((source.current_mana, target.current_mana, target.current_hp), (source.max_mana(), 0, hp))
            return dict(target=target.unit_id, former_mana=2, capped_mana=source.current_mana, hp=target.current_hp)

        self.compare(battle, actor, '攻动已用且本人零魔，两名范内敌将分别有三魔及零魔', cast, play)

    def stealth_free_choice(self):
        battle, actor, (enemy,) = self.small_chamber([(4, 5)])
        actor.current_hp, actor.current_mana = 0.125, 1.5
        enemy.base_stats.attack, enemy.base_stats.attack_range = 10, 3
        enemy.current_hp = enemy.max_health = 12
        battle.blocked_cells.add((0, 5))
        landings = battle.reachable_positions(actor, max_distance=actor.normal_move_distance(), use_movement_cost=True)
        self.assertTrue(landings)
        self.assertTrue(all(enemy.position.distance_to(cell) <= enemy.targeting_range() for cell in landings))
        self.assertIn(actor.unit_id, battle.basic_attack_target_ids_for_payload(enemy))
        self.assertNotIn(enemy.unit_id, battle.basic_attack_target_ids_for_payload(actor))
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'stealth'}
        walk = {'type': 'move', 'unit_id': actor.unit_id, 'x': 2, 'y': 5}
        attack = {'type': 'attack', 'unit_id': enemy.unit_id, 'target_unit_id': actor.unit_id}

        def play(board, action):
            source, threat = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual(source.current_mana, 0)
            self.assertTrue(source.is_stealthed())
            board.perform_action(walk)
            self.settle(board)
            self.assertTrue(source.is_stealthed())
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertNotIn(source.unit_id, board.basic_attack_target_ids_for_payload(threat))
            with self.assertRaises(core.ActionError):
                board.perform_action(attack)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            board.perform_action({'type': 'attack', 'unit_id': actor.unit_id, 'target_unit_id': enemy.unit_id})
            self.settle(board)
            self.assertFalse(source.is_stealthed())
            return dict(mana=source.current_mana, living=source.alive, visible_after_attack=not source.is_stealthed())

        self.compare(battle, actor, '残血，弓敌三格外可致死；移动到两格后仍不暴露，首次普攻才解除', cast, play)
        visible = self.restore_board()
        visible.perform_action({'type': 'end_turn'})
        self.settle(visible)
        visible.perform_action(attack)
        self.settle(visible)
        self.assertNotIn(actor.unit_id, visible.units)

        via_skill = self.restore_board()
        for action in (cast, walk, {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'drain_mana',
                                    'target_unit_id': enemy.unit_id}):
            via_skill.perform_action(action)
            self.settle(via_skill)
        self.assertFalse(via_skill.get_unit(actor.unit_id).is_stealthed())

        via_area = self.restore_board()
        for action in (cast, {'type': 'end_turn'}, {'type': 'skill', 'unit_id': enemy.unit_id, 'skill_code': 'machine_gun',
                                                  'cells': [core.Position(x, 5).to_dict() for x in range(1, 4)]}):
            via_area.perform_action(action)
            self.settle(via_area)
        self.assertNotIn(actor.unit_id, via_area.units)

    @staticmethod
    def restore_board():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    def protection_free_choice(self):
        actor = create_hero('excel_r153', 1)
        first, second = (create_hero('elite_soldier', 2) for _ in range(2))
        battle = self.make_board([(actor, 4, 4), (first, 7, 4), (second, 4, 7)], (first, second, actor))
        actor.current_hp, actor.current_mana = 0.125, 2
        first.base_stats.attack = second.base_stats.attack = 10
        attack = {'type': 'attack', 'unit_id': first.unit_id, 'target_unit_id': actor.unit_id}
        self.assertEqual(actor.get_skill('protection').chain_speed, 2)
        battle.perform_action(attack)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.save_board(battle, actor, '来袭普攻已声明，三格外残血墙鬼只需一魔可保护')
        self.settle(battle)
        self.assertNotIn(actor.unit_id, battle.units)
        cast = {'type': 'chain_react', 'unit_id': actor.unit_id, 'action_code': 'protection'}
        record = {'manual': cast}
        for mode in ('manual', 'standard'):
            branch = self.restore_board()
            source = branch.get_unit(actor.unit_id)
            shield = source.get_skill('protection')
            queued = branch.pending_chain.queued_action
            if mode == 'standard':
                record[mode] = ai.choose_chain_reaction(branch, source, branch.reaction_snapshot_for(source)['actions'], 'standard')
            choice = record[mode]
            atomic_json(Path('outcome.json'), record)
            self.assertEqual(choice['action_code'], 'protection')
            branch.perform_action(choice)
            self.settle(branch)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields), (0.125, 1, 1))
            self.assertEqual(shield.uses_this_turn, 1)
            self.assertFalse(shield.can_react_to(branch, source, queued)[0])
            branch.perform_action({'type': 'end_turn'})
            self.settle(branch)
            self.assertEqual(source.protection_shields, 0)
            self.assertEqual(branch.current_turn_unit().unit_id, second.unit_id)
            branch.perform_action(attack | {'unit_id': second.unit_id})
            branch.perform_action(cast)
            self.settle(branch)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields), (0.125, 0, 1))
            record[f'{mode}_result'] = dict(hp=source.current_hp, paid=2, shields=source.protection_shields)
        atomic_json(Path('outcome.json'), record)
