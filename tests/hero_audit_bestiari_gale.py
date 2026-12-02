"""R195's empty-line Gale and its mandatory allied swap through formal actions."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BestiariGaleAudit(MirrorCommonAudit):
    def empty_gale_still_swaps_without_granting_self_cooperation(self):
        owner, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('bard', 1), ('bard', 2)))
        board = self.make_board([(owner, 3, 4), (ally, 3, 9), (enemy, 10, 6)], (owner, enemy, ally))
        skill = owner.get_skill('gladiator_gale')
        initial = (owner.max_mana(), enemy.current_hp, ally.current_hp)
        owner.current_mana = 0

        def gale(target):
            return self.skill(owner, 'gladiator_gale', choice_code=f'swap:{target.unit_id}',
                              cells=[dict(x=x, y=owner.position.y) for x in range(4, 9)])

        action = gale(ally)
        with self.assertRaises(core.ActionError):
            board.perform_action(gale(enemy))
        self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 0))
        declared = board.build_queued_action(action)
        self.assertEqual(declared.target_unit_ids, [])
        self.assertEqual([cell.to_dict() for cell in declared.target_cells], action['cells'])
        self.play(board, action)
        self.assertEqual((owner.position, ally.position), (core.Position(3, 9), core.Position(3, 4)))
        self.assertEqual((owner.current_mana, skill.uses_this_turn, owner.normal_move_actions_per_turn()), (0, 1, 1))
        self.assertEqual((owner.max_mana(), enemy.current_hp, ally.current_hp), initial)
        second = gale(ally)
        with self.assertRaises(core.ActionError):
            board.perform_action(second)
        self.advance(board, owner)
        self.play(board, second)
        self.assertEqual((owner.position, ally.position), (core.Position(3, 4), core.Position(3, 9)))
        self.assertEqual((owner.current_mana, skill.uses_this_turn, owner.normal_move_actions_per_turn()), (0, 1, 1))
        self.assertEqual((owner.max_mana(), enemy.current_hp, ally.current_hp), initial)
        self.assertEqual(skill.uses_this_battle, 2)
        atomic_json(Path('outcome.json'), dict(first=action, recast=second, first_targets=declared.target_unit_ids,
                    ends=[owner.position.to_dict(), ally.position.to_dict()], casts=skill.uses_this_battle,
                    mana=owner.current_mana, move_limit=owner.normal_move_actions_per_turn()))
