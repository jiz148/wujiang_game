"""Signed R181 Eye play and a ready but already-satisfied opportunity."""

from pathlib import Path

from hero_audit_iro_eye import IroEyeAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class IroEyeChoices(IroEyeAudit):
    def allied_board(self, source, pieces, turn_order):
        background = [(create_hero('bard', source.player_id), 1 + i % 13, 12 + i // 13)
                      for i in range(30 - len(pieces))]
        return self.make_board([*pieces, *background], turn_order)

    def eye_choice_locks_real_movement_for_three_target_turns(self):
        actor, victim, ally, alternate = (create_hero(code, side) for code, side in (
            ('excel_r181', 1), ('excel_r174', 2), ('bard', 1), ('bard', 2)))
        board = self.allied_board(actor, [(actor, 1, 4), (victim, 13, 4), (ally, 12, 4), (alternate, 1, 10)],
                                  (actor, victim, ally, alternate))
        actor.current_mana, victim.current_mana = 0, 3
        ally.current_hp = ally.max_health = 10
        self.assertEqual(board.distance_between_units(actor, victim), 12)
        self.assertCountEqual(actor.get_skill(self.code).preview(board, actor)['target_unit_ids'],
                              [victim.unit_id, alternate.unit_id])
        self.save_board(board, actor, '范12高位移受体和另一较近普通敌人均可选；真实锁住飞跃，保留现有攻击与变硬。')
        comparison = self.restore()
        free_target = comparison.get_unit(victim.unit_id)
        self.advance(comparison, free_target)
        self.play(comparison, dict(type='move', unit_id=free_target.unit_id, x=13, y=5))
        self.play(comparison, self.skill(free_target, 'fly_leap', x=13, y=8))
        self.assertEqual(free_target.position, core.Position(13, 8))

        observed = {}
        for mode in ('manual', 'standard'):
            world = board if mode == 'manual' else self.restore()
            source, target, friend, other = (world.get_unit(unit.unit_id) for unit in (actor, victim, ally, alternate))
            eye = source.get_skill(self.code)
            choice = self.eye(source, target) if mode == 'manual' else ai.choose_turn_bundle_action(
                world, world.current_turn_bundle_units(), 'standard')[0]
            records = dict(choice=choice, turns=[])
            observed[mode] = records
            atomic_json(Path('outcome.json'), observed)
            self.assertEqual((choice.get('skill_code'), choice.get('target_unit_id')), (self.code, target.unit_id))
            hp = target.current_hp
            self.play(world, choice)
            self.assertEqual((target.current_hp, source.current_mana, eye.cooldown_remaining,
                              target.get_status(self.bind).duration), (hp, 0, 3, 3))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.eye(source, other))
            normal = dict(type='move', unit_id=target.unit_id, x=13, y=5)
            for remaining in (2, 1, 0):
                self.advance(world, target)
                status = target.get_status(self.bind)
                records['turns'].append(dict(target_duration=status.duration, caster_cooldown=eye.cooldown_remaining))
                self.assertEqual((status.duration, eye.cooldown_remaining), (remaining + 1, remaining))
                mana = target.current_mana
                for illegal in (normal, self.skill(target, 'fly_leap', x=13, y=7)):
                    with self.assertRaises(core.ActionError):
                        world.perform_action(illegal)
                self.assertEqual((target.position, target.current_mana, target.normal_move_actions_used),
                                 (core.Position(13, 4), mana, 0))
                if remaining == 2:
                    before_defense, before_hp = target.stat('defense'), friend.current_hp
                    self.play(world, self.skill(target, 'harden'))
                    self.assertEqual((target.current_mana, target.stat('defense')), (mana - 1, before_defense + 1))
                    self.play(world, dict(type='attack', unit_id=target.unit_id, target_unit_id=friend.unit_id))
                    self.assertEqual(target.attacks_used, 1)
                    self.assertLess(friend.current_hp, before_hp)
                for bystander in (friend, other):
                    self.advance(world, bystander)
                    status = target.get_status(self.bind)
                    self.assertEqual((status.duration if status else 0, eye.cooldown_remaining), (remaining, remaining))
                self.advance(world, source)
                self.assertEqual(eye.cooldown_remaining, remaining)
                if remaining:
                    with self.assertRaises(core.ActionError):
                        world.perform_action(self.eye(source, other))
            self.assertFalse(target.has_status(self.bind))
            recast = self.eye(source, other)
            self.play(world, recast)
            self.assertEqual((eye.uses_this_battle, eye.cooldown_remaining, other.get_status(self.bind).duration), (2, 3, 3))
            self.advance(world, target)
            self.play(world, normal)
            self.play(world, self.skill(target, 'fly_leap', x=13, y=8))
            self.assertEqual(target.position, core.Position(13, 8))
            records.update(recast=recast, restored_movement=target.position.to_dict())
            atomic_json(Path('outcome.json'), observed)

    def standard_keeps_eye_ready_when_only_effective_target_is_already_bound(self):
        prior, actor, victim, immune = (create_hero(code, side) for code, side in (
            ('excel_r181', 1), ('excel_r181', 1), ('excel_r174', 2), ('bard', 2)))
        board = self.allied_board(actor, [(prior, 3, 5), (actor, 1, 5), (victim, 13, 5), (immune, 2, 5)],
                                  (prior, actor, victim, immune))
        actor.current_mana = prior.current_mana = 0
        immune.magic_immunity, immune.current_hp = True, 0.125
        self.play(board, self.eye(prior, victim))
        self.advance(board, actor)
        self.assertEqual((victim.get_status(self.bind).duration, actor.get_skill(self.code).cooldown_remaining), (3, 0))
        self.save_board(board, actor, '先前伊郎已实际束缚远方受体，剩完整三轮。近处残血敌人魔免，普攻可击破。')
        self.play(board, self.eye(actor, victim))
        self.assertEqual((victim.get_status(self.bind).duration, actor.get_skill(self.code).cooldown_remaining,
                          immune.current_hp), (3, 3, 0.125))
        manual = self.restore()
        hand, hand_target = (manual.get_unit(unit.unit_id) for unit in (actor, immune))
        strike = dict(type='attack', unit_id=hand.unit_id, target_unit_id=hand_target.unit_id)
        self.play(manual, strike)
        self.assertNotIn(hand_target.unit_id, manual.units)
        trial = self.restore()
        source, target = (trial.get_unit(unit.unit_id) for unit in (actor, victim))
        chosen, _ = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')
        evidence = dict(redundant_cast=self.eye(actor, victim), duration_after_redundant_cast=3,
                        manual_attack=strike, standard_choice=chosen)
        atomic_json(Path('outcome.json'), evidence)
        self.assertEqual((chosen.get('type'), chosen.get('target_unit_id')), ('attack', immune.unit_id))
        self.play(trial, chosen)
        self.assertNotIn(immune.unit_id, trial.units)
        self.assertEqual((target.get_status(self.bind).duration, source.get_skill(self.code).cooldown_remaining,
                          source.get_skill(self.code).uses_this_battle), (3, 0, 0))
        atomic_json(Path('outcome.json'), evidence | dict(standard_destroyed=immune.unit_id, eye_preserved=True))
