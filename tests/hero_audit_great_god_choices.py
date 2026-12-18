"""Thirty-unit manual and unrestricted standard-AI comparisons for R147."""

import gzip
import time
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class GreatGodChoices(GreatGodAudit):
    def active_board(self, locations, *, blocked=False):
        god = create_hero('excel_r147', 1)
        enemies = [create_hero('excel_r031', 2) for _ in locations]
        pieces = [(god, 5, 5), *((enemy, x, y) for enemy, (x, y) in zip(enemies, locations))]
        if blocked:
            pieces.append((create_hero('elite_soldier', 1), 5, 6))
        battle = self.make_board(pieces, (god, *enemies))
        self.assertIs(battle.current_turn_unit(), god)
        return battle, god, enemies

    def form(self, battle, god):
        battle.perform_action(dict(type='skill', unit_id=god.unit_id, skill_code='god_form'))
        self.settle(battle)
        self.assertTrue(god.has_status('神化'))

    def advance(self, battle, actor):
        battle.perform_action({'type': 'end_turn'})
        for _ in range(32):
            self.settle(battle)
            if battle.current_turn_unit() is actor:
                return
            battle.perform_action({'type': 'end_turn'})
        self.fail('大神未进入下一本人回合')

    def compare(self, battle, god, label, control, play):
        self.save_board(battle, god, label)
        manual = play(battle, control)
        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        record = dict(manual=control, manual_result=manual, standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), control['skill_code'])
        result = play(restored, chosen)
        record['standard_result'] = result
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(result, manual)

    def piercing_finishes_on_line(self):
        battle, god, enemies = self.active_board([(7, 5), (8, 5)], blocked=True)
        god.current_mana = 2
        for enemy in enemies:
            enemy.current_hp = 0.25
        control = dict(type='skill', unit_id=god.unit_id, skill_code='piercing_strike', direction={'dx': 1, 'dy': 0})

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            source = board.get_unit(god.unit_id)
            for enemy in enemies:
                self.assertNotIn(enemy.unit_id, board.units)
            self.assertEqual(source.position, core.Position(9, 5))
            self.assertEqual(source.current_mana, 0.5)
            return dict(landing=source.position.to_dict(), mana=source.current_mana,
                        destroyed=[enemy.unit_id for enemy in enemies])

        self.compare(battle, god, '神化空间受阻，两名低血敌人直线在穿击区内', control, play)

    def form_under_threat(self):
        battle, god, _ = self.active_board([(9, 5), (5, 9), (9, 9)])
        god.current_hp = 0.5
        god.current_mana = 0
        god.add_status(StatModifierStatus('审计攻守加成', attack_delta=2, defense_delta=2), source=god)
        control = dict(type='skill', unit_id=god.unit_id, skill_code='god_form')

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            source = board.get_unit(god.unit_id)
            self.assertEqual(source.position, core.Position(5, 5))
            self.assertEqual(set(board.unit_cells(source)), {core.Position(x, y) for x in range(4, 7) for y in range(4, 7)})
            self.assertEqual((source.stat('attack'), source.stat('defense'), source.targeting_range()), (8, 8, 4))
            self.assertFalse(board.action_snapshot_for(source)['can_move'])
            self.assertFalse(source.get_skill('piercing_strike').can_use(board, source)[0])
            self.assertIsNotNone(source.get_skill('god_front'))
            self.assertEqual(source.get_skill('god_form').uses_this_battle, 1)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            return dict(position=source.position.to_dict(), stats=[source.stat('attack'), source.stat('defense'),
                         source.targeting_range()], size=len(board.unit_cells(source)), hp=source.current_hp)

        self.compare(battle, god, '自身半血、零魔，三个方向敌将近迫且3×3可展开', control, play)

    def front_hits_enemy_pair(self):
        battle, god, (east, southeast, decoy) = self.active_board([(7, 5), (8, 6), (3, 5)])
        self.form(battle, god)
        front = god.get_skill('god_front')
        decoy.max_health = decoy.current_hp = 12
        battle.perform_action(dict(type='attack', unit_id=god.unit_id, target_unit_id=decoy.unit_id))
        self.settle(battle)
        self.assertEqual(god.attacks_used, 1)
        god.current_mana = 0
        enemies = (east, southeast)
        for target in enemies:
            target.current_hp = 0.25
        cells = next(cells for cells in front.patterns(battle, god) if enemies[0].position in cells)
        control = dict(type='skill', unit_id=god.unit_id, skill_code=front.code,
                       cells=[cell.to_dict() for cell in cells])

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            source = board.get_unit(god.unit_id)
            for target in enemies:
                self.assertNotIn(target.unit_id, board.units)
            self.assertEqual(source.current_mana, 0)
            self.assertEqual(source.get_skill('god_front').uses_this_turn, 1)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            self.advance(board, source)
            self.assertTrue(source.get_skill('god_front').can_use(board, source, control)[0])
            return dict(destroyed=[enemy.unit_id for enemy in enemies], regained=source.current_mana)

        self.compare(battle, god, '已神化并已普攻，身前4×4可同时终结两名残血敌将', control, play)

    def descend_approaches_distant_enemy(self):
        battle, god, _ = self.active_board([(12, 5)])
        self.form(battle, god)
        god.current_mana = 3
        control = dict(type='skill', unit_id=god.unit_id, skill_code='god_descend')

        def play(board, action):
            source = board.get_unit(god.unit_id)
            normal_speed = source.stat('speed')
            self.assertFalse(board.action_snapshot_for(source)['can_move'])
            self.assertFalse(source.get_skill('piercing_strike').can_use(board, source)[0])
            board.perform_action(action)
            self.settle(board)
            self.assertEqual(source.stat('speed'), normal_speed + 4)
            self.assertTrue(source.get_skill('piercing_strike').can_use(board, source)[0])
            board.perform_action(dict(type='move', unit_id=source.unit_id, x=8, y=5))
            self.settle(board)
            self.assertEqual(source.position, core.Position(8, 5))
            source.current_mana = 0
            wall_start, cpu_start = time.perf_counter(), time.process_time()
            self.advance(board, source)
            if board is battle:
                atomic_json(Path('trigger.json'), dict(
                    requested_units=30, actual_units=len(board.all_units()), before=0, after=source.current_mana,
                    selection='正式交班进入大神本人进攻轮，神化回复魔',
                    samples_wall_cpu_ms=[[(time.perf_counter() - wall_start) * 1000,
                                          (time.process_time() - cpu_start) * 1000]],
                    verified_components=['GodFormManaRecovery'], action={'type': 'end_turn'},
                ))
            self.assertTrue(source.has_status('神化'))
            self.assertFalse(source.has_status('降临'))
            self.assertFalse(board.action_snapshot_for(source)['can_move'])
            self.assertEqual(source.stat('speed'), normal_speed)
            self.assertEqual(source.current_mana, 1)
            self.assertFalse(source.get_skill('god_descend').can_use(board, source)[0])
            self.advance(board, source)
            self.assertTrue(source.get_skill('god_descend').can_use(board, source)[0])
            self.assertEqual(source.current_mana, 2)
            return dict(landing=source.position.to_dict(), mana=source.current_mana, unlocked_again=True)

        self.compare(battle, god, '神化锁移动，敌人超出身前伤害范围，降临能改变触达局面', control, play)

    def shensu_reaches_exposed_enemy(self):
        battle, god, enemies = self.active_board([(11, 5)], blocked=True)
        enemy = enemies[0]
        enemy.current_hp = 0.25
        god.current_mana = 1
        base_distance = god.normal_move_distance()
        destination = core.Position(enemy.position.x - god.targeting_range(), enemy.position.y)
        self.assertGreater(destination.x - god.position.x, base_distance)
        self.assertLessEqual(destination.x - god.position.x, base_distance + 3)
        control = dict(type='skill', unit_id=god.unit_id, skill_code='shensu')

        def play(board, action):
            source = board.get_unit(god.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual(source.current_mana, 0)
            self.assertEqual(source.normal_move_distance(), base_distance + 3)
            board.perform_action(dict(type='move', unit_id=source.unit_id, x=destination.x, y=destination.y))
            self.settle(board)
            self.assertFalse(source.has_status('神速'))
            self.assertEqual(source.position, destination)
            board.perform_action(dict(type='attack', unit_id=source.unit_id, target_unit_id=enemy.unit_id))
            self.settle(board)
            self.assertNotIn(enemy.unit_id, board.units)
            return dict(landing=source.position.to_dict(), destroyed=enemy.unit_id)

        self.compare(battle, god, '只有1魔且不能神化，神速加普通移动后本轮可普攻击破残血敌人', control, play)

    def fixed_lethal_damage_spends_form(self):
        god = create_hero('excel_r147', 1)
        enemy = create_hero('excel_r145', 2)
        enemy.base_stats.attack_range = 3
        enemy.base_stats.attack = 9
        battle = self.make_board([(god, 4, 4), (enemy, 7, 4)], (enemy, god))
        god.current_hp = 0.5
        self.assertTrue(god.get_skill('god_form').can_transform(battle, god))
        battle.perform_action(dict(type='skill', unit_id=enemy.unit_id, skill_code='raider_dust_claw',
                                   cells=[{'x': 4, 'y': 4}, {'x': 3, 'y': 4}]))
        self.settle(battle)
        self.assertFalse(god.alive)
        self.assertEqual(god.get_skill('god_form').uses_this_battle, 1)
