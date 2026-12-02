"""R189 official Corn Bomb guard and exact cooldown recast witness."""
import random
from pathlib import Path
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import FlagStatus
from wujiang.tactical.heroes.mechanics.foundation import GuardianFinaleStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class StrawCornGuards(MirrorCommonAudit):
    def corn_respects_both_immunities_holds_for_no_gain_and_recasts_when_due(self):
        actor, magic, direct, locked, ally = (create_hero(code, side) for code, side in (
            ('excel_r189', 1), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.make_board([(actor, 5, 5), (magic, 7, 5), (direct, 8, 5), (locked, 7, 6), (ally, 8, 6)],
                                (actor, locked, ally))
        corn = actor.get_skill('corn_bomb')
        actor.current_mana, actor.cannot_move = 0, True
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.get_skill('harvest_autumn').uses_this_battle = 1
        for unit in (magic, direct, locked, ally):
            unit.current_mana = 0
        magic.magic_immunity = True
        direct.add_status(GuardianFinaleStatus(), source=direct)
        magic.shields = direct.shields = 1
        earlier = FlagStatus('独立的普通禁移', 'cannot_normal_move', duration=2)
        locked.add_status(earlier, source=locked)
        name = '玉米炸弹禁移'
        health = [unit.current_hp for unit in (magic, direct, locked, ally)]
        cast = self.skill(actor, corn.code, cells=[dict(x=x,y=y) for x in (7,8) for y in (5,6)])
        self.assertEqual(len(board.all_units()), 30)
        self.assertTrue(corn.can_use(board, actor, cast)[0])
        self.assertCountEqual(board.build_queued_action(cast).target_unit_ids,
                              [unit.unit_id for unit in (magic, direct, locked, ally)])
        self.assertEqual((magic.magic_immunity, direct.direct_effects_blocked(), locked.cannot_normal_move),
                         (True, True, True))
        self.save_board(board, actor, '30单位。合法同一区域含魔免敌、直接免疫敌、已有普通禁移敌及一名可被误封的友军。')
        standard = self.restore()
        standard_actor = standard.get_unit(actor.unit_id)
        saved_rng = random.getstate(), standard.chess_rng.getstate()
        choice = ai.choose_turn_bundle_action(standard, standard.current_turn_bundle_units(), 'standard')[0]
        outcome = dict(standard_choice=choice)
        atomic_json(Path('outcome.json'), outcome)
        self.assertIn((choice or {}).get('type'), (None, 'end_turn', 'pass_unit'))
        self.assertEqual((random.getstate(), standard.chess_rng.getstate()), saved_rng)
        self.assertEqual((standard_actor.get_skill(corn.code).uses_this_battle,
                          standard_actor.get_skill(corn.code).cooldown_remaining, standard_actor.current_mana), (0, 0, 0))

        with patch('wujiang.tactical.prediction.random.randint', side_effect=(1, 2)) as die:
            self.play(board, cast)
            outcome.update(initial_friend_lock=getattr(ally.get_status(name), 'duration', None),
                           initial_shields=[unit.total_shields() for unit in (magic, direct)],
                           initial_immunities=[magic.get_status(name) is None, direct.get_status(name) is None])
            atomic_json(Path('outcome.json'), outcome)
            self.assertEqual((magic.get_status(name), direct.get_status(name),
                              magic.total_shields(), direct.total_shields()), (None, None, 1, 1))
            self.assertEqual([unit.current_hp for unit in (magic, direct, locked, ally)], health)
            self.assertEqual((ally.get_status(name).duration, ally.cannot_normal_move, ally.cannot_move), (2, True, False))
            self.assertIs(locked.get_status(earlier.name), earlier)
            self.assertEqual((actor.current_mana, corn.uses_this_battle), (0, 1))
            observed_cooldown = []
            for remaining in (3, 2, 1):
                self.assertEqual(corn.cooldown_remaining, remaining)
                with self.assertRaises(core.ActionError):
                    board.perform_action(cast)
                observed_cooldown.append(corn.cooldown_remaining)
                self.advance(board, actor)
            self.assertEqual((corn.cooldown_remaining, corn.uses_this_battle, die.call_count), (0, 1, 1))
            self.assertEqual((locked.cannot_normal_move, ally.cannot_normal_move, locked.get_status(earlier.name)),
                             (False, False, None))
            self.play(board, cast)
            self.assertEqual((corn.cooldown_remaining, corn.uses_this_battle, actor.current_mana), (3, 2, 0))
            self.assertEqual((locked.get_status(name).duration, ally.get_status(name).duration), (4, 4))
            self.assertEqual((magic.get_status(name), direct.get_status(name)), (None, None))
            self.assertEqual([call.args for call in die.call_args_list], [(1, 6), (1, 6)])
            self.assertEqual([sum(f'【玉米炸弹】公开掷得{face}' in line for line in board.logs) for face in (1, 2)], [1, 1])
        outcome.update(cast=cast, cooldown=observed_cooldown+[0, corn.cooldown_remaining], reuses=corn.uses_this_battle,
                       recast_lock=locked.get_status(name).duration, allied_recast_lock=ally.get_status(name).duration)
        atomic_json(Path('outcome.json'), outcome)
