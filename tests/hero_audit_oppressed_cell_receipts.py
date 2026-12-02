"""A paid cell attack cannot take away a different cell's unused action."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.oppressed_people import CellularPeopleTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OppressedCellReceipts(MirrorCommonAudit):
    def removing_a_spent_cell_keeps_other_attack_rights(self):
        outcomes = []
        for remove_spent in (False, True):
            with self.subTest(remove_spent=remove_spent):
                actor, enemy = create_hero('excel_r171', 1), create_hero('elite_soldier', 2)
                board = self.make_board([(actor, 5, 5), (enemy, 7, 5)], (actor, enemy))
                enemy.max_health = enemy.current_hp = 3
                enemy.base_stats.defense, enemy.current_mana = 4, 0
                body = next(item for item in actor.traits if isinstance(item, CellularPeopleTrait))
                body.add_cell(core.Position(6, 5))
                attack = dict(type='attack', unit_id=actor.unit_id, target_unit_id=enemy.unit_id, x=7, y=5)
                self.play(board, attack | dict(cell_origin_offset=[1, 0]))
                self.assertEqual((body.used_attack_offsets, enemy.current_hp), ({(1, 0)}, 2.75))
                sacrificed, remaining = ((6, 5), (5, 5)) if remove_spent else ((5, 5), (6, 5))
                redemption = self.skill(actor, 'oppressed_redemption', choice_code=f'{sacrificed[0]},{sacrificed[1]}',
                                        cells=[dict(x=x, y=y) for x in (9, 10) for y in (4, 5)])
                self.play(board, redemption)
                self.assertEqual(board.unit_cells(actor), [core.Position(*remaining)])
                remaining_attack = attack | dict(cell_origin_offset=list(body.offset_for(core.Position(*remaining))))
                if remove_spent:
                    self.play(board, remaining_attack)
                    self.assertEqual(enemy.current_hp, 2.5)
                else:
                    with self.assertRaises(core.ActionError):
                        board.perform_action(remaining_attack)
                    self.assertEqual(enemy.current_hp, 2.75)
                outcomes.append(dict(removed_spent_cell=remove_spent, remaining=remaining, enemy_health=enemy.current_hp))
        atomic_json(Path('outcome.json'), dict(cases=outcomes))
