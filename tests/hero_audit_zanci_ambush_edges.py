"""Real delayed ambushes on a full-sized anchor and across a reaction."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ZanciAmbushEdges(MirrorCommonAudit):
    def reach_ambush_choice(self, board, actor, target):
        self.play(board, self.skill(actor, 'zanci_ambush', target_unit_id=target.unit_id))
        self.assertTrue(actor.has_status('六武冢奇袭预告'))
        board.perform_action({'type': 'end_turn'})
        board.perform_action({'type': 'end_turn'})
        self.assertEqual(board.pending_damage_choice['kind'], 'required_placement')

    def ambush_can_land_on_the_far_side_of_a_two_by_two_anchor(self):
        actor = create_hero('excel_r178', 1)
        enemy = create_hero('excel_r082', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 8, 7)], (actor, enemy))
        actor.current_mana = enemy.current_mana = 0
        enemy.current_hp = enemy.max_health = 8
        self.assertEqual(len(board.unit_cells(enemy)), 4)
        self.reach_ambush_choice(board, actor, enemy)
        expected = Position(10, 8)
        prompt = board.pending_damage_choice
        atomic_json(Path('outcome.json'), dict(anchor=enemy.position.to_dict(), options=prompt['options'],
                    expected=expected.to_dict()))
        self.assertNotIn(expected, board.neighbors(enemy.position))
        self.assertIn('10,8', prompt['options'])
        self.play(board, dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='10,8'))
        self.assertEqual((actor.position, actor.stat('defense')), (expected, 5))
        self.assertLess(enemy.current_hp, 8)

    def knockback_does_not_move_the_already_declared_ambush_ring(self):
        actor = create_hero('excel_r178', 1)
        defender = create_hero('excel_r176', 2)
        witness = create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (defender, 9, 8), (witness, 9, 9)], (actor, defender))
        actor.current_mana, defender.current_mana, witness.current_mana = 0, 1, 0
        defender.current_hp = defender.max_health = 4
        witness.current_hp = witness.max_health = 4
        board.blocked_cells.add((9, 10))
        self.reach_ambush_choice(board, actor, defender)
        board.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='8,8'))
        self.assertEqual((actor.position, board.pending_chain.current_unit_id()), (Position(8, 8), defender.unit_id))
        attack = board.pending_chain.queued_action
        self.assertTrue({defender.unit_id, witness.unit_id} <= set(attack.target_unit_ids))
        self.assertIn(witness.position, attack.target_cells)
        reaction = dict(type='chain_react', unit_id=defender.unit_id, action_code='knockback')
        mana_before = defender.current_mana
        self.play(board, reaction)
        atomic_json(Path('outcome.json'), dict(actor=actor.position.to_dict(), witness=witness.position.to_dict(),
                    hp=witness.current_hp, defender_shields=defender.total_shields()))
        self.assertEqual((actor.position, witness.position, defender.current_mana),
                         (Position(7, 8), Position(9, 9), mana_before - 1))
        self.assertEqual((witness.current_hp, defender.current_hp, defender.total_shields()), (3, 4, 0))
