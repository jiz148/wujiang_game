"""A separate World Tree does not inherit or clear existing Moss wear."""

from pathlib import Path

from hero_audit_tree_moss_world import TreeMossWorldAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class TreeMossIdentity(TreeMossWorldAudit):
    def summoning_preserves_existing_defense_wear_without_transferring_it(self):
        actor, enemy = create_hero('excel_r170', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 9, 5)], (enemy, actor))
        actor.shields = 1
        attack = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=actor.unit_id)
        self.play(board, attack)
        self.assertEqual((actor.stat('defense'), actor.current_hp, actor.total_shields()), (3, 1, 0))
        self.advance(board, actor)
        tree = self.summon(board, actor, 6, 4)
        self.assertEqual((actor.stat('defense'), tree.stat('defense')), (3, 7))
        self.assertEqual((len(board.unit_cells(actor)), len(board.unit_cells(tree))), (1, 9))
        self.assertEqual(tree.summoner_id, actor.unit_id)
        atomic_json(Path('outcome.json'), dict(first_attack=attack, moss_defense=3, tree_defense=7,
                    owner_id=actor.unit_id, tree_id=tree.unit_id))
