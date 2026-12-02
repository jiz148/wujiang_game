"""Original Corn Bomb recipients across an actual response window."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class CornEvasionWitness(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('玉米炸弹连锁后入区对照')
        self.evader_id = evader.unit_id
        self.entrant_id = entrant.unit_id

    def on_unit_moved(self, battle, context):
        reaction = battle.resolving_action
        if (context.unit.unit_id == self.evader_id and 'evasion' in context.tags
                and reaction is not None
                and reaction.payload.get('source_payload', {}).get('skill_code') == 'corn_bomb'):
            entrant = battle.get_unit(self.entrant_id)
            battle.move_unit(entrant, core.Position(7, 6), via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, exact_distance=1)


class StrawCornRecipients(MirrorCommonAudit):
    def corn_rejects_a_normal_move_but_allows_actual_fly_leap(self):
        caster, target = create_hero('excel_r189', 1), create_hero('excel_r189', 2)
        board = self.make_board([(caster, 4, 5), (target, 6, 5)], (caster, target))
        caster.current_mana, target.current_mana = 0, 1
        action = self.skill(caster, 'corn_bomb', cells=[dict(x=x, y=y) for x in (6, 7) for y in (5, 6)])
        self.play(board, action)
        self.advance(board, target)
        lock = target.get_status('玉米炸弹禁移')
        self.assertIsNotNone(lock)
        before = (target.position, target.current_mana, target.normal_move_actions_used)
        step = dict(type='move', unit_id=target.unit_id, x=7, y=5)
        with self.assertRaises(core.ActionError):
            board.perform_action(step)
        self.assertEqual((target.position, target.current_mana, target.normal_move_actions_used), before)
        leap = self.skill(target, 'fly_leap', x=9, y=5)
        atomic_json(Path('outcome.json'), dict(cast=action, rejected_step=step, attempted_leap=leap,
                    duration=lock.duration, initial_mana=before[1]))
        self.play(board, leap)
        self.assertEqual((target.position, target.current_mana, target.normal_move_actions_used),
                         (core.Position(9, 5), before[1] - 1, before[2]))
        self.assertIs(target.get_status('玉米炸弹禁移'), lock)
        remaining = lock.duration
        for _ in range(remaining):
            self.advance(board, target)
        self.assertIsNone(target.get_status('玉米炸弹禁移'))
        self.play(board, dict(type='move', unit_id=target.unit_id, x=10, y=5))
        self.assertEqual((target.position, target.normal_move_actions_used), (core.Position(10, 5), 1))
        atomic_json(Path('outcome.json'), dict(cast=action, rejected_step=step, executed_leap=leap,
                    unlocked_position=target.position.to_dict(), duration=remaining))

    def only_original_recipients_still_in_corn_area_are_locked(self):
        actor, evader, original, entrant = (create_hero(code, side) for code, side in (
            ('excel_r189', 1), ('excel_r164', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 4, 5), (evader, 6, 5), (original, 7, 5), (entrant, 7, 7)],
                                (actor, evader, original, entrant))
        evader.traits.append(CornEvasionWitness(evader, entrant).bind(evader))
        actor.current_mana, evader.current_mana = 0, 0.5
        original.current_mana = entrant.current_mana = 0
        original.shields = entrant.shields = 1
        victims = (evader, original, entrant)
        before_hp = [unit.current_hp for unit in victims]
        ability = actor.get_skill('corn_bomb')
        action = self.skill(actor, ability.code, cells=[dict(x=x, y=y) for x in (6, 7) for y in (5, 6)])
        evade = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=6, y=4)
        dice = []
        roll = board.roll_die

        def observe_die(sides, *, action_name, beneficiary_player_id=None):
            face = roll(sides, action_name=action_name, beneficiary_player_id=beneficiary_player_id)
            dice.append((sides, action_name, beneficiary_player_id, face))
            return face

        with patch.object(board, 'roll_die', side_effect=observe_die):
            board.perform_action(action)
            chain = board.pending_chain
            self.assertEqual(chain.current_unit_id(), evader.unit_id)
            self.assertCountEqual(chain.queued_action.target_unit_ids, [evader.unit_id, original.unit_id])
            self.assertTrue(chain.queued_action.payload['ignore_shield'])
            self.assertIn('evasion', {entry['action_code'] for entry in board.reaction_snapshot_for(evader)['actions']})
            self.assertEqual(dice, [])
            self.play(board, evade)

        self.assertEqual((evader.position, entrant.position), (core.Position(6, 4), core.Position(7, 6)))
        self.assertEqual(len(dice), 1)
        sides, name, owner, face = dice[0]
        self.assertEqual((sides, name, owner), (6, '玉米炸弹六面骰', actor.player_id))
        self.assertIn(face, range(1, 7))
        self.assertTrue(any(f'公开掷得{face}，禁移持续{face * 2}轮' in entry for entry in board.logs))
        lock = original.get_status('玉米炸弹禁移')
        observed = dict(action=action, reaction=evade, die=face,
                        locked=[unit.cannot_move or unit.cannot_normal_move for unit in victims],
                        shield=[unit.total_shields() for unit in victims],
                        hp=[unit.current_hp for unit in victims])
        atomic_json(Path('outcome.json'), observed)
        self.assertEqual((actor.current_mana, ability.cooldown_remaining), (0, 3))
        self.assertEqual(observed['hp'], before_hp)
        self.assertIsNotNone(lock)
        self.assertEqual(lock.duration, face * 2)
        self.assertEqual(observed['locked'], [False, True, False])
        self.assertEqual(observed['shield'], [0, 0, 1])
