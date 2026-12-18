"""Formal R150 defensive effects, replenishment, and turn timing."""

import gzip
import time
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_mana_messenger import ManaMessengerAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ManaGuardAudit(ManaMessengerAudit):
    @staticmethod
    def strike(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    def hostile_guard_separates_real_actions(self):
        actor = create_hero('excel_r150', 1)
        enemy = create_hero('excel_r145', 2)
        ally = create_hero('bard', 1)
        battle = self.make_board([(actor, 5, 5), (enemy, 6, 5), (ally, 5, 6)],
                                 (enemy, ally, actor))
        actor.current_hp = actor.max_health = 12
        actor.current_mana = 3
        enemy.base_stats.attack = 10
        attack = self.strike(enemy, actor)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(attack)
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual((actor.current_hp, enemy.attacks_used), (12, 1))
        drain = dict(type='skill', unit_id=enemy.unit_id, skill_code='drain_mana', target_unit_id=actor.unit_id)
        battle.perform_action(drain)
        self.settle(battle)
        self.assertEqual(actor.current_mana, 3)
        damage = dict(type='skill', unit_id=enemy.unit_id, skill_code='raider_dust_claw',
                      cells=[{'x': 5, 'y': 5}, {'x': 4, 'y': 5}])
        battle.perform_action(damage)
        self.settle(battle)
        self.assertEqual(actor.current_hp, 11)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.perform_action(dict(type='skill', unit_id=ally.unit_id, skill_code='defend_twice',
                                   target_unit_id=actor.unit_id))
        self.settle(battle)
        self.assertEqual(actor.stat('defense'), 6)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            verified_components=['MessengerEnemyEffectGuard'], samples_wall_cpu_ms=[sample],
            selection='敌方正式普攻受到免疫，后续对照吸魔、固定伤害技能、友方守增益',
            before=12, after=12, action=attack))

    def harden_blocks_lethal_skill_then_expires(self):
        actor = create_hero('excel_r150', 1)
        enemy = create_hero('excel_r102', 2)
        allies = [(create_hero('elite_soldier', 1), x, y)
                  for x in range(4, 7) for y in range(4, 7) if (x, y) != (5, 5)]
        battle = self.make_board([(actor, 5, 5), (enemy, 7, 5), *allies], (actor, enemy))
        for ally, x, y in allies:
            ally.current_mana = ally.max_mana()
            ally.current_hp = ally.max_health = 12
        actor.current_hp = 0.5
        actor.current_mana = 0
        enemy.base_stats.attack = 5
        incoming = dict(type='skill', unit_id=enemy.unit_id, skill_code='pierce',
                        cells=[{'x': 6, 'y': 5}, {'x': 5, 'y': 5}])
        control = dict(type='skill', unit_id=actor.unit_id, skill_code='super_harden')

        def play(board, action):
            if board is battle:
                unchecked = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
                unchecked.perform_action({'type': 'end_turn'})
                unchecked.perform_action(incoming)
                self.settle(unchecked)
                self.assertNotIn(actor.unit_id, unchecked.units)
            source = board.get_unit(actor.unit_id)
            skill = source.get_skill('super_harden')
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.current_hp, source.current_mana, source.stat('defense')), (0.5, 0, 7))
            self.assertEqual((skill.cooldown_remaining, source.get_status('超硬化').duration), (5, 3))
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            board.perform_action(incoming)
            self.settle(board)
            self.assertEqual(source.current_hp, 0.375)
            for count in range(1, 6):
                wall, cpu = time.perf_counter(), time.process_time()
                self.advance(board, source)
                sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
                self.assertEqual(skill.cooldown_remaining, 5 - count)
                self.assertEqual(skill.can_use(board, source)[0], count == 5)
                self.assertEqual(source.stat('defense'), 7 if count <= 2 else 4)
                self.assertEqual(source.current_hp, 0.375 + 0.25 * min(count, 2))
                if board is battle and count == 1:
                    atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                        verified_components=['SuperHardenStatus'], samples_wall_cpu_ms=[sample],
                        selection='超硬化中的本人实际轮初自动回血，当前轮冷却和持续期分别推进',
                        before=0.375, after=source.current_hp, action={'type': 'end_turn'}))
                board.perform_action({'type': 'end_turn'})
                self.settle(board)
            return dict(hit_survived=True, hp=source.current_hp)

        self.compare(battle, actor, '低血被围不可普通移动，敌人下一次正式技能穿刺会致命，免费超硬化可存活', control, play)

    def positive_adjacent_payments_expire_on_the_next_enemy_end(self):
        actor = create_hero('excel_r150', 1)
        near, far = (create_hero('bard', 1) for _ in range(2))
        paid = create_hero('excel_r102', 2)
        free = create_hero('excel_r145', 2)
        battle = self.make_board([(actor, 5, 5), (near, 5, 6), (far, 9, 8), (paid, 6, 5), (free, 5, 4)],
                                 (near, paid, free, far, actor))
        actor.current_hp = actor.max_health = 12
        base = actor.stat('defense')
        near.current_mana = 2
        paid.current_mana = 3
        action = dict(type='skill', unit_id=near.unit_id, skill_code='defend_twice', target_unit_id=near.unit_id)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(action)
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual((near.current_mana, actor.stat('defense')), (1, base + 1))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertEqual(actor.stat('defense'), base + 1)
        cast = dict(type='skill', unit_id=paid.unit_id, skill_code='pierce',
                    cells=[{'x': 5, 'y': 5}, {'x': 4, 'y': 5}])
        for count in (1, 2):
            battle.perform_action(cast)
            self.settle(battle)
            self.assertEqual((paid.current_mana, actor.stat('defense')), (3 - count * 1.5, base + 1 + count))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertEqual(actor.stat('defense'), base + 2)
        free_before = free.current_mana
        battle.perform_action(dict(type='skill', unit_id=free.unit_id, skill_code='raider_dust_claw',
                                   cells=[{'x': 5, 'y': 5}, {'x': 4, 'y': 5}]))
        self.settle(battle)
        self.assertEqual((free.current_mana, actor.stat('defense')), (free_before, base + 2))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertEqual(actor.stat('defense'), base)
        far.current_mana = 2
        battle.perform_action(action | {'unit_id': far.unit_id, 'target_unit_id': far.unit_id})
        self.settle(battle)
        self.assertEqual((far.current_mana, actor.stat('defense')), (1, base))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        actor.current_mana = 1
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='fly_leap', x=8, y=5))
        self.settle(battle)
        self.assertEqual((actor.current_mana, actor.stat('defense')), (0, base))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            verified_components=['MessengerSpellDefenseTrait'], samples_wall_cpu_ms=[sample],
            selection='外邻友方正式付魔技能同步触发近魔守+1，实际交班区分三次叠层到期',
            before=base, after=base + 1, action=action))
