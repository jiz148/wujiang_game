"""R205 placement previews cannot consume identities used by real summons."""

import random
from unittest.mock import patch

from hero_audit_big_stone_ai import BigStoneChoices, Position
from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero


class MagicDragonPlacementIdentity(BigStoneChoices):
    def preview_leaves_the_first_real_plush_identity_unchanged(self):
        mage, opponent = create_hero('excel_r205', 1), create_hero('bard', 2)
        board = self.board([(mage, 5, 5), (opponent, 10, 5)], (mage, opponent), background_side=2)
        self.save_board(board, mage, '同一召唤动作对照，多次预览不会改变正式绒偶编号或编号分配顺序。')

        def summon(world):
            owner = world.get_unit(mage.unit_id)
            with patch.object(world, 'roll_die', return_value=1):
                world.perform_action(self.skill(owner, 'dragon_plush'))
                prompt = world.pending_damage_choice
                self.assertIn('6,5', prompt['options'])
                self.play(world, dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id='6,5'))
            child, = [unit for unit in world.units.values() if unit.summoner_id == owner.unit_id]
            return child.unit_id, child.position, base._unit_counter.peek(), core._id_counter.peek()

        with isolated_ids():
            control = summon(self.restore())
        with isolated_ids():
            plush = mage.get_skill('dragon_plush')
            ids = (base._unit_counter.peek(), core._id_counter.peek())
            rng = random.getstate()
            cells = plush.legal_cells(board, mage)
            self.assertIn(Position(6, 5), cells)
            self.assertEqual(plush.preview(board, mage)['cells'], [cell.to_dict() for cell in cells])
            self.assertTrue(plush.can_use(board, mage)[0])
            after_peek = (base._unit_counter.peek(), core._id_counter.peek())
            self.assertEqual(random.getstate(), rng)
            actual = summon(board)
        self.outcome(before=ids, after_preview=after_peek, control_id=control[0], created=actual[0],
                     position=actual[1].to_dict())
        self.assertEqual(after_peek, ids)
        self.assertEqual(actual, control)
