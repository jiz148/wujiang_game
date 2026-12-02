"""R177's sword stance and blood die through formal actions and settlement."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ZiyanStanceAudit(MirrorCommonAudit):
    def switch_to_sword(self, board, actor):
        self.play(board, self.skill(actor, 'red_lion_change'))
        self.assertEqual(actor.role, '剑士')

    def banner_after_an_attack_adds_one_attack_until_the_next_own_turn(self):
        actor = create_hero('excel_r177', 1)
        enemy = create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 6, 5)], (actor, enemy))
        actor.cannot_move = True
        actor.current_mana, enemy.current_mana = 1, 0
        enemy.current_hp = enemy.max_health = 5
        banner = self.skill(actor, 'banner_march')
        attack = dict(type='attack', unit_id=actor.unit_id, choice_code='right', target_unit_id=enemy.unit_id)
        with self.assertRaises(ActionError):
            board.perform_action(banner)
        self.switch_to_sword(board, actor)
        self.play(board, attack)
        self.assertEqual((actor.attacks_used, enemy.current_hp, actor.current_mana), (1, 4, 1))
        with self.assertRaises(ActionError):
            board.perform_action(attack)

        def resolve(world, action):
            source, target = (world.get_unit(unit.unit_id) for unit in (actor, enemy))
            self.play(world, action)
            self.assertEqual((source.current_mana, source.stat('speed'), source.attack_actions_per_turn(),
                              source.attacks_used), (0, 5, 2, 1))
            self.play(world, attack)
            self.assertEqual((source.attacks_used, target.current_hp), (2, 3))
            with self.assertRaises(ActionError):
                world.perform_action(attack)
            self.play(world, dict(type='end_turn'))
            self.assertEqual((world.current_turn_unit(), source.stat('speed')), (target, 5))
            self.play(world, dict(type='end_turn'))
            self.assertEqual((world.current_turn_unit(), source.stat('speed'), source.attack_actions_per_turn(),
                              source.attacks_used, source.has_status('旗鼓堂堂')), (source, 3, 1, 0, False))
            return dict(target_hp=target.current_hp, next_speed=source.stat('speed'), mana=source.current_mana)

        self.compare(board, actor, '已用一次弧形普攻，只有旗鼓堂堂可兑现第二次实际普攻', banner, resolve)

    def shield_saves_one_lethal_hit_after_the_actual_dice_and_recharges(self):
        actor = create_hero('excel_r177', 1)
        enemy = create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 8, 5)], (actor, enemy))
        actor.current_hp, actor.current_mana, actor.cannot_move = .5, 0, True
        enemy.base_stats.attack = 8
        shield = self.skill(actor, 'conspiracy_shield')
        with self.assertRaises(ActionError):
            board.perform_action(shield)
        self.switch_to_sword(board, actor)
        self.save_board(board, actor, '零魔低血剑士将遭敌方攻击，阴谋之盾只挡一个骰后致命伤')

        def enemy_attack(world, source, attacker):
            self.play(world, dict(type='attack', unit_id=attacker.unit_id, target_unit_id=source.unit_id))

        def area_hit(world, source, attacker, seed):
            random.seed(seed)
            started, cpu = perf_counter(), process_time()
            world.queue_area_damage_effect(actor=attacker, display_name='血骰定向来袭', cells=[source.position],
                                           attack_power=8)
            world.advance_followup_actions()
            self.settle(world)
            return [(perf_counter() - started) * 1000, (process_time() - cpu) * 1000]

        def resolve(world, action):
            source, attacker = (world.get_unit(unit.unit_id) for unit in (actor, enemy))
            skill = source.get_skill('conspiracy_shield')
            self.play(world, action)
            self.assertTrue(source.has_status('阴谋之盾'))
            self.assertEqual((skill.cooldown_remaining, source.current_mana), (3, 0))
            with self.assertRaises(ActionError):
                world.perform_action(shield)
            self.play(world, dict(type='end_turn'))
            # Grant the ordinary shield within the hostile turn before the attack.
            source.shields = 1
            random.seed(17)
            before_roll = random.getstate()
            enemy_attack(world, source, attacker)
            self.assertEqual((source.current_hp, source.total_shields(), random.getstate()), (.5, 0, before_roll))
            self.assertTrue(source.has_status('阴谋之盾'))
            sample = area_hit(world, source, attacker, 2)
            self.assertEqual(source.current_hp, .375)
            self.assertTrue(source.has_status('阴谋之盾'))
            area_hit(world, source, attacker, 19)
            self.assertEqual((source.current_hp, source.has_status('阴谋之盾')), (.375, False))
            dice = [line for line in world.logs if '紫炎血骰掷出' in line]
            self.assertEqual(len(dice), 2)
            self.assertIn('掷出 1', dice[0])
            self.assertIn('掷出 6', dice[1])
            self.play(world, dict(type='end_turn'))
            for expected in (2, 1):
                self.assertEqual(skill.cooldown_remaining, expected)
                with self.assertRaises(ActionError):
                    world.perform_action(shield)
                self.advance(world, source)
            self.assertEqual(skill.cooldown_remaining, 0)
            self.play(world, shield)
            self.assertTrue(source.has_status('阴谋之盾'))
            return (source.current_hp, skill.cooldown_remaining), sample

        skipped = self.restore()
        unprotected = skipped.get_unit(actor.unit_id)
        self.play(skipped, dict(type='end_turn'))
        area_hit(skipped, unprotected, skipped.get_unit(enemy.unit_id), 19)
        self.assertNotIn(actor.unit_id, skipped.units)
        control, _ = resolve(board, shield)
        standard = self.restore()
        rng = random.getstate()
        choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=control, standard_choice=choice))
        self.assertEqual(random.getstate(), rng)
        self.assertIsNotNone(choice)
        self.assertEqual(choice.get('skill_code'), 'conspiracy_shield')
        actual, sample = resolve(standard, choice)
        self.assertEqual(actual, control)
        atomic_json(Path('outcome.json'), dict(manual=control, standard_choice=choice, standard_result=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()), seed=2,
                    candidates=1, choice={'type': 'skill_effect', 'unit_id': enemy.unit_id},
                    verified_components=['ZiyanBloodDieTrait'], samples_wall_cpu_ms=[sample],
                    selection='完整标准AI施放盾牌之后，真实技能伤害触发公开血骰'))
