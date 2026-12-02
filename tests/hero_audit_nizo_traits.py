"""R183's native double attack, permanent immunity, and local Castle healing."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_spear_left_traits import SpearLeftTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class NizoTraitsAudit(SpearLeftTraitsAudit):
    castle = '紫炎的霞城'

    def second_baseline_attack_is_real_and_standard_uses_it_to_finish(self):
        actor, target, other = [create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('bard', 2), ('bard', 2))]
        board = self.make_board([(actor, 5, 5), (target, 6, 5), (other, 4, 5)], (actor, target, other))
        actor.current_mana, actor.cannot_move = 0, True
        for code in ('nizo_burst', 'nizo_justice'):
            actor.get_skill(code).cooldown_remaining = 2
        target.base_stats.defense, target.current_mana, target.current_hp = 2, 0, 1.25
        other.base_stats.defense, other.current_mana, other.shields = 4, 0, 1
        mark = self.attack(actor, target)
        spare = self.attack(actor, other)
        self.assertEqual((actor.attack_actions_per_turn(), actor.attacks_used), (2, 0))
        self.assertFalse(actor.has_status('六武冢的正义执行'))
        self.play(board, mark)
        self.assertEqual((actor.attacks_used, target.current_hp), (1, 0.25))
        self.save_board(board, actor, '30单位，已实用第一发普攻，二藏无战技增益，第二发可击破残敌')

        def finish(world, action):
            owner = world.get_unit(actor.unit_id)
            self.assertEqual((action.get('type'), action.get('target_unit_id')), ('attack', target.unit_id))
            self.play(world, action)
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual((owner.attacks_used, world.get_unit(other.unit_id).total_shields()), (2, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(spare)

        finish(board, mark)
        trial = self.restore()
        owner = trial.get_unit(actor.unit_id)
        units = len(trial.all_units())
        wall, cpu = perf_counter(), process_time()
        chosen, candidates = self.standard_turn(trial, owner)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(hand=mark, standard=chosen, after_first_hp=0.25))
        self.assertGreaterEqual(candidates, 2)
        finish(trial, chosen)
        self.advance(board, actor)
        self.assertEqual((actor.attacks_used, actor.attack_actions_per_turn()), (0, 2))
        other.current_mana = 0
        self.play(board, spare)
        self.assertEqual((actor.attacks_used, other.total_shields()), (1, 0))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units, candidates=candidates,
                    seed=self.audit_spec['seed'], verified_components=['AttackCountTrait'], choice=chosen,
                    samples_wall_cpu_ms=[elapsed], selection='无战技增益，标准AI兑现基础第二次普攻击破'))
        atomic_json(Path('outcome.json'), dict(hand=mark, standard=chosen, defeated=target.unit_id,
                    attacks_spent=2, third_attack_rejected=True, next_turn_attack=spare))

    def native_magic_immunity_blocks_paid_skill_damage_and_control_but_not_a_basic(self):
        actor, peer, enemy, locker = [create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('bard', 1), ('excel_r164', 2), ('excel_r181', 2))]
        board = self.make_board([(actor, 5, 5), (peer, 5, 7), (enemy, 4, 5), (locker, 5, 15)],
                                (enemy, locker, actor, peer))
        actor.max_health = actor.current_hp = 3
        enemy.base_stats.attack, enemy.current_mana = 6, 2
        self.assertFalse(board.unit_in_weather(self.castle, actor))
        self.assertTrue(actor.magic_immunity)
        self.assertFalse(peer.magic_immunity)
        spell = self.skill(enemy, 'pierce', cells=[dict(x=x, y=5) for x in (5, 6)])
        self.assertIn(actor.unit_id, board.build_queued_action(spell).target_unit_ids)
        self.save_board(board, actor, '30单位，城外二藏被真实敌方穿刺的声明覆盖')
        wall, cpu = perf_counter(), process_time()
        self.play(board, spell)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((actor.current_hp, enemy.current_mana), (3, 0.5))
        strike = self.attack(enemy, actor)
        self.play(board, strike)
        self.assertEqual(actor.current_hp, 2)
        self.advance(board, locker)
        bind = self.skill(locker, 'iro_eye', target_unit_id=actor.unit_id)
        self.assertIn(actor.unit_id, board.build_queued_action(bind).target_unit_ids)
        self.play(board, bind)
        self.assertFalse(actor.has_status('六武冢之眼束缚'))
        for _ in range(3):
            self.advance(board, locker)
        bind_peer = self.skill(locker, 'iro_eye', target_unit_id=peer.unit_id)
        self.play(board, bind_peer)
        self.assertTrue(peer.has_status('六武冢之眼束缚'))
        self.assertEqual(actor.current_hp, 2)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], choice=spell, verified_components=['PermanentMagicImmunityTrait'],
                    samples_wall_cpu_ms=[elapsed], selection='城外常驻魔免自动拦截正式付费技能伤害'))
        atomic_json(Path('outcome.json'), dict(spell=spell, hp_after_spell=3, ordinary=strike, hp_after_basic=2,
                    control=bind, immune_not_controlled=True, same_control_applied_to_peer=bind_peer))

    def local_castle_heals_only_nizo_on_own_turn_with_a_real_weather_exit(self):
        actor, friend, enemy, castle = [create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('elite_soldier', 1), ('bard', 2), ('excel_r177', 1))]
        friend.name = '六武冢同伴'
        board = self.make_board([(actor, 5, 5), (friend, 7, 8), (enemy, 4, 5), (castle, 10, 5)],
                                (actor, friend, enemy, castle))
        self.trim_background(board)
        actor.max_health = friend.max_health = 2
        actor.current_hp = friend.current_hp = 1.5
        self.assertTrue(board.unit_in_weather(self.castle, actor))
        self.assertTrue(board.unit_in_weather(self.castle, friend))
        self.advance(board, friend)
        self.assertEqual((actor.current_hp, friend.current_hp), (1.5, 1.5))
        self.advance(board, enemy)
        self.assertEqual((actor.current_hp, friend.current_hp), (1.5, 1.5))
        self.advance(board, castle)
        self.assertEqual(actor.current_hp, 1.5)
        self.save_board(board, actor, '30单位，霞城内已正式经过其他行动槽，二藏未到本人回血窗口')
        wall, cpu = perf_counter(), process_time()
        self.advance(board, actor)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((actor.current_hp, friend.current_hp), (1.75, 1.5))
        self.advance(board, actor)
        self.assertEqual((actor.current_hp, friend.current_hp), (2, 1.5))
        self.advance(board, actor)
        self.assertEqual((actor.current_hp, friend.current_hp), (2, 1.5))
        self.advance(board, castle)
        mount = board.mounted_unit_for(castle)
        self.assertIsNotNone(mount)
        movement = self.move(mount, 11, 5)
        self.play(board, movement)
        self.assertEqual(castle.position, core.Position(11, 5))
        self.assertFalse(board.unit_in_weather(self.castle, actor))
        self.assertTrue(board.unit_in_weather(self.castle, friend))
        self.assertEqual((actor.stat('defense'), actor.magic_immunity, actor.attack_actions_per_turn()), (5, True, 2))
        self.advance(board, enemy)
        enemy.base_stats.attack = 5
        self.play(board, self.attack(enemy, actor))
        self.assertEqual(actor.current_hp, 1.5)
        self.advance(board, actor)
        self.assertEqual((actor.current_hp, friend.current_hp), (1.5, 1.5))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], verified_components=['NizoClanGuardTrait'],
                    samples_wall_cpu_ms=[elapsed], selection='真实霞城内二藏本人行动槽开始，自动回血', before=1.5, after=1.75))
        atomic_json(Path('outcome.json'), dict(weather_moved=movement, hp_inside=[1.5, 1.75, 2, 2],
                    hp_after_outside_hit_then_own_turn=1.5, friend_hp=friend.current_hp))
