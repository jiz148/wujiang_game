"""R187's weather stays through temporary absence and respects direct-effect immunity."""

from pathlib import Path

from hero_audit_demon_weather import DemonWeatherAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.foundation import GuardianFinaleStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DemonWeatherEdges(DemonWeatherAudit):
    def weather_survives_temporary_absence_and_respects_direct_effect_immunity(self):
        actor, immune, ordinary, ward = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('excel_r187', 2), ('excel_r187', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 4, 5), (immune, 8, 5), (ordinary, 11, 5), (ward, 8, 6)],
                                (actor, immune, ordinary, ward))
        immune.add_status(GuardianFinaleStatus(), source=immune)
        self.assertTrue(immune.direct_effects_blocked())
        ordinary.magic_immunity = True
        self.assertFalse(ordinary.direct_effects_blocked())
        start = self.stats(immune), self.stats(ordinary)
        self.play(board, self.skill(actor, 'pandemonium'))
        self.assertTrue(board.unit_in_weather('万魔殿', immune))
        self.assertEqual((self.stats(immune), self.stats(ordinary)), (start[0], (start[1][0] + 1, start[1][1] + 3)))
        origin = actor.position
        board.banish_unit(actor, 2)
        self.assertTrue(actor.alive and actor.banished)
        self.assertTrue(board.has_weather('万魔殿'))
        self.assertEqual(self.stats(ordinary), (start[1][0] + 1, start[1][1] + 3))
        board.restore_banished_unit(actor, origin)
        self.assertEqual((actor.position, actor.banished, actor.stat('speed')), (origin, False, 6))
        atomic_json(Path('outcome.json'), dict(immune_no_weather_change=True, magic_immune_applies=True,
                    retained_during_banish=True, origin=core.Position(origin.x, origin.y).to_dict()))
