"""Approved racial weather lookahead, with a formal late-slot contrast."""

from pathlib import Path
import random
from unittest.mock import patch

from hero_audit_pandemonium_ai import PandemoniumChoiceAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai, ai_weather_scoring
from wujiang.tools.ai_stress import atomic_json


class RacialWeatherWindowAudit(PandemoniumChoiceAudit):
    def pandemonium_scores_the_first_three_slots_without_removing_late_fight_effects(self):
        actor, early, victim, late = (create_hero(code, player) for code, player in (
            ('excel_r187', 1), ('bard', 2), ('elite_soldier', 1), ('excel_r132', 2)))
        board = self.make_board([(actor, 2, 2), (early, 13, 2), (victim, 11, 6), (late, 15, 6)],
                                (actor, early, victim, late))
        actor.current_mana = early.current_mana = late.current_mana = victim.current_mana = 0
        victim.current_hp, victim.shields, victim.base_stats.defense = 0.75, 0, 3
        attack = self.attack(late, victim)
        move = dict(type='move', unit_id=late.unit_id, x=13, y=6)
        cast = self.skill(actor, self.code)
        self.assertEqual(board.projected_action_slots(4),
                         [(unit.unit_id, False) for unit in (actor, early, victim, late)])
        self.assertFalse(board.unit_target_in_range_and_line(late, victim, late.targeting_range()))
        self.save_board(board, actor, '30单位，第四行动槽才轮到敌方恶魔，必须先走两格才打得到0.75血友军。')

        model = ai_weather_scoring._require_service()
        forecast, cheap = model.r20_weather_combat_value, model.racial_weather_late_value
        rng = random.getstate(), board.chess_rng.getstate()
        with patch.object(model, 'r20_weather_combat_value', wraps=forecast) as complete:
            with patch.object(model, 'racial_weather_late_value', wraps=cheap) as approximate:
                command, _ = ai.choose_turn_bundle_action(board, board.current_turn_bundle_units(), 'standard')
        self.assertEqual((random.getstate(), board.chess_rng.getstate()), rng)
        self.assertIsNotNone(command)
        self.assertGreaterEqual(complete.call_count, 2)
        scheduled = {actor.unit_id: 0, early.unit_id: 1, victim.unit_id: 2}
        for call in complete.call_args_list:
            self.assertEqual(call.kwargs['scheduled_slots'], scheduled)
            self.assertEqual(call.kwargs['unit_ids'], set(scheduled))
        late_calls = [call.args[3] is not None for call in approximate.call_args_list if call.args[1] is late]
        self.assertIn(False, late_calls)
        self.assertIn(True, late_calls)
        self.assertFalse(board.has_weather(self.weather))
        self.assertEqual(actor.get_skill(self.code).uses_this_battle, 0)

        def resolve(world):
            attacker = world.get_unit(late.unit_id)
            self.advance(world, attacker)
            self.play(world, move)
            self.play(world, attack)
            body = world.units.get(victim.unit_id)
            return (attacker.stat('attack'), body.current_hp if body else 0)

        dry = resolve(self.restore())
        self.cast_and_check(board, actor, cast)
        wet = resolve(board)
        atomic_json(Path('outcome.json'), dict(scheduled=scheduled, late=late.unit_id,
                    late_projection_calls=len(late_calls), standard=command, no_weather=dry,
                    with_weather=wet, manual_cast=cast, fourth_slot_move=move, fourth_slot_attack=attack))
        self.assertEqual(dry, (3, 0.25))
        self.assertEqual(wet, (4, 0))
