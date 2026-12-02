"""Selected rectangles must match the legal patterns for both storm actions."""

from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.chainsaw_rose import ChainsawStormField
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.registry import create_hero


class RoseGeometry(GreatGodAudit):
    def selected_squares_match_preview(self):
        rose = create_hero('excel_r155', 1)
        giant = create_hero('excel_r154', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(rose, 0, 0), (giant, 7, 7), (enemy, 10, 5)], (rose, enemy))
        first = [core.Position(x, y) for x in range(5) for y in range(5)]
        battle.add_field_effect(ChainsawStormField(rose.unit_id, first), source=rose)
        for skill, actor in ((rose.get_skill('chainsaw_storm'), rose),
                             (rose.get_skill('chainsaw_storm'), giant),
                             (rose.get_skill('storm_shift'), rose)):
            patterns = skill.patterns(battle, actor)
            allowed = {tuple(pattern) for pattern in patterns}
            self.assertTrue(allowed)
            for left in range(-1, battle.width - 3):
                for top in range(-1, battle.height - 3):
                    cells = tuple(core.Position(x, y) for x in range(left, left + 5)
                                  for y in range(top, top + 5))
                    payload = {'cells': positions_to_dict(list(reversed(cells)))}
                    if cells in allowed:
                        self.assertEqual(tuple(skill.chosen_cells(battle, actor, payload)), cells)
                    else:
                        with self.assertRaises(core.ActionError):
                            skill.chosen_cells(battle, actor, payload)
            sample = list(patterns[0])
            for malformed in (sample[:-1], [*sample[:-1], sample[0]],
                              [*sample[:-1], core.Position(-10, -10)]):
                with self.assertRaises(core.ActionError):
                    skill.chosen_cells(battle, actor, {'cells': positions_to_dict(malformed)})
