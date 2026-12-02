"""R188's approved forecast limit and lasting actual field effects."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_jela_sanctuary import JelaSanctuaryAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai_weather_scoring
from wujiang.tools.ai_stress import atomic_json


class JelaWeatherWindowAudit(JelaSanctuaryAudit):
    def limited_forecast_leaves_late_sanctuary_supply_and_pierce_immunity_intact(self):
        actor, early_angel, early, late_angel, striker = (create_hero(code, player) for code, player in (
            ('excel_r188', 1), ('excel_r188', 1), ('bard', 2), ('excel_r188', 2), ('excel_r138', 1)))
        board = self.make_board([(actor, 2, 1), (early_angel, 2, 9), (early, 9, 2),
                                 (late_angel, 14, 5), (striker, 12, 5)],
                                (actor, early_angel, early, late_angel, striker))
        actor.current_mana, actor.cannot_move = 0, True
        for angel in (early_angel, late_angel):
            angel.current_hp, angel.current_mana = 0.25, 0
        striker.current_mana, striker.base_stats.attack = 1.5, 8
        cast = self.skill(actor, self.sky)
        strike = self.skill(striker, 'pierce', cells=[dict(x=x, y=5) for x in (13, 14)])
        self.assertEqual(board.projected_action_slots(5),
                         [(u.unit_id, False) for u in (actor, early_angel, early, late_angel, striker)])
        self.save_board(board, actor, '30单位，第二槽有受伤友方天使，第四槽敌方天使随后面临真实破魔。')
        model = ai_weather_scoring._require_service()
        full, light = model.r20_weather_combat_value, model.racial_weather_late_value
        with patch.object(model, 'r20_weather_combat_value', wraps=full) as complete:
            with patch.object(model, 'racial_weather_late_value', wraps=light) as coarse:
                command = self.standard(board)
        self.assertIsNotNone(command)
        self.assertFalse(board.has_weather(self.weather))
        scheduled = {actor.unit_id: 0, early_angel.unit_id: 1, early.unit_id: 2}
        self.assertGreaterEqual(complete.call_count, 2)
        for call in complete.call_args_list:
            self.assertEqual(call.kwargs['scheduled_slots'], scheduled)
            self.assertEqual(call.kwargs['unit_ids'], set(scheduled))
        self.assertTrue(any(call.kwargs['sanctuary'] is not None for call in complete.call_args_list))
        late = [call.args[3] is not None for call in coarse.call_args_list if call.args[1] is late_angel]
        self.assertIn(False, late)
        self.assertIn(True, late)

        def finish(world):
            earlier, later, ally = (world.get_unit(unit.unit_id) for unit in (early_angel, late_angel, striker))
            self.advance(world, earlier)
            early_supply = earlier.current_hp, earlier.current_mana
            self.advance(world, later)
            late_supply = later.current_hp, later.current_mana
            self.advance(world, ally)
            self.assertTrue(world.build_queued_action(strike).payload['ignore_shield'])
            self.play(world, strike)
            survivor = world.units.get(later.unit_id)
            return dict(early=early_supply, late=late_supply, hp=survivor.current_hp if survivor else 0,
                        destroyed=survivor is None)

        dry = finish(self.restore())
        self.assert_sky(board, actor, cast)
        wet = finish(board)
        atomic_json(Path('outcome.json'), dict(scheduled=scheduled, late_angel=late_angel.unit_id,
                    estimates=len(late), standard=command, no_weather=dry, with_weather=wet))
        self.assertEqual(dry, dict(early=(0.25, 0), late=(0.25, 0), hp=0, destroyed=True))
        self.assertEqual(wet, dict(early=(0.5, 1), late=(0.5, 1), hp=0.5, destroyed=False))
