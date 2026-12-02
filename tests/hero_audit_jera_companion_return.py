"""R188 temporarily loses a companion target and can travel when he returns."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_jera_travel import JeraTravelAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class JeraCompanionReturnAudit(JeraTravelAudit):
    def allied_leopard_formally_returns_from_banishment_and_reenables_travel(self):
        actor, donor, kicker = [create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('excel_r061', 1), ('dark_human', 2))]
        board = self.make_board([(actor, 2, 5), (donor, 6, 5), (kicker, 10, 5)],
                                (kicker, actor, donor))
        self.isolate(board, actor, [actor, donor, kicker])
        origin, landing = core.Position(6, 5), core.Position(5, 5)
        travel = self.skill(actor, self.travel_code, target_unit_id=donor.unit_id, dest_x=landing.x, dest_y=landing.y)
        self.assertIn(self.travel_code, actor.skill_map())
        kick = self.skill(kicker, 'fate_kick', x=7, y=5)
        draws = []
        native_roll = core.Battle.roll_chance

        def fixed_tail(world, probability, *, action_name, **kwargs):
            if action_name != '命运飞踢掷币':
                return native_roll(world, probability, action_name=action_name, **kwargs)
            with patch('wujiang.tactical.prediction.random.random', return_value=0.9):
                result = native_roll(world, probability, action_name=action_name, **kwargs)
            draws.append(result)
            return result

        with patch.object(core.Battle, 'roll_chance', fixed_tail):
            self.play(board, kick)
        self.assertEqual((draws, donor.alive, donor.banished, kicker.position),
                         ([False], True, True, core.Position(7, 5)))

        self.advance(board, actor)
        self.assertTrue(donor.banished)
        self.assertNotIn(donor, board.units_at(origin))
        with self.assertRaises(core.ActionError):
            board.perform_action(travel)
        self.assertEqual((actor.position, actor.normal_move_actions_used, actor.current_mana),
                         (core.Position(2, 5), 0, 0))
        elapsed = []
        for _ in range(3):
            self.advance(board, actor)
            elapsed.append(dict(turn=board.turn_number, donor_banished=donor.banished))
            if not donor.banished:
                break
        self.assertEqual((donor.alive, donor.banished, donor.player_id, donor.position), (True, False, 1, origin))
        self.assertIn(donor, board.units_at(origin))
        restored = self.travel_code in actor.skill_map()
        record = dict(kick=kick, draws=draws, absence_rejected=True, owner_slots=elapsed,
                      donor=donor.unit_id, donor_final=donor.position.to_dict(), skill_restored=restored)
        atomic_json(Path('outcome.json'), record)
        self.assertTrue(restored, "同行豹头人恢复活体、阵营及原占格，下一实际本人轮未恢复洁拉的结伴而行。")
        self.play(board, travel)
        self.assertEqual((actor.position, actor.normal_move_actions_used, actor.current_mana,
                          actor.get_skill(self.travel_code).uses_this_turn), (landing, 0, 0, 1))
        atomic_json(Path('outcome.json'), record | dict(travel=travel, actor_final=actor.position.to_dict()))
