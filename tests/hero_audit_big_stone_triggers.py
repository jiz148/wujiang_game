"""Timed production triggers for the two summons in R197's lineage."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_big_stone_ai import BigStoneChoices, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class BigStoneTriggers(BigStoneChoices):
    def actual_medium_hit_triggers_small_at_thirty_units(self):
        owner, enemy = create_hero('excel_r197', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (enemy, 10, 5)], (owner, enemy), reserved=1)
        self.play(board, self.cast_stone(owner, Position(8, 5)))
        medium, = self.spawned(board, owner, 'medium_stone')
        self.advance(board, enemy)
        owner.current_mana = enemy.current_mana = 0
        medium.current_hp = medium.max_health = 1
        enemy.base_stats.attack, enemy.base_stats.attack_range = 3, 1
        attack = self.attack(enemy, medium)
        before = len(board.all_units())
        targets = board.basic_attack_target_ids_for_payload(enemy)
        self.assertEqual(before, 30)
        self.assertIn(medium.unit_id, targets)
        self.assertNotIn(owner.unit_id, targets)
        self.assertFalse(self.spawned(board, medium, 'small_stone'))
        self.save_board(board, medium, '大石已正式召出中石，敌将相邻且可普通攻击中石')
        started_wall, started_cpu = perf_counter(), process_time()
        self.play(board, attack)
        sample = [(perf_counter() - started_wall) * 1000, (process_time() - started_cpu) * 1000]
        small, = self.spawned(board, medium, 'small_stone')
        self.assertEqual((medium.current_hp, medium.alive, owner.current_hp), (0.875, True, owner.max_health))
        self.assertEqual((small.position, small.player_id, small.summoner_id, small.turn_ready),
                         (Position(9, 4), owner.player_id, medium.unit_id, False))
        self.assertEqual(len(board.all_units()), 31)
        self.outcome(action=attack, medium_hp=medium.current_hp, small=small.position.to_dict(),
                     small_owner=small.player_id, small_ready=small.turn_ready)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=before,
                    candidates=len(targets), seed=self.audit_spec['seed'], choice=attack,
                    samples_wall_cpu_ms=[sample], verified_components=['medium_stone/StoneOnEnemyAttackTrait'],
                    selection='敌方真实普攻扣中石血量，生成一名归属大石根回合的小石'))

    def actual_small_pursuit_at_thirty_units(self):
        owner, enemy = create_hero('excel_r197', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (enemy, 12, 5)], (owner, enemy), reserved=2)
        self.play(board, self.cast_stone(owner, Position(8, 5)))
        medium, = self.spawned(board, owner, 'medium_stone')
        self.advance(board, owner)
        self.play(board, self.cast_stone(medium, Position(10, 5), small=True))
        small, = self.spawned(board, medium, 'small_stone')
        self.assertFalse(small.turn_ready)
        self.advance(board, owner)
        self.assertTrue(small.turn_ready)
        self.assertEqual((len(board.all_units()), board.distance_between_units(small, enemy)), (30, 2))
        self.assertFalse(board.unit_target_in_range_and_line(small, enemy, small.targeting_range()))
        self.save_board(board, small, '正式两层召唤，初生小石已经进入下一根轮，距残血目标两格')
        started_wall, started_cpu = perf_counter(), process_time()
        choice = ai.choose_turn_action(board, small, 'standard')
        sample = [(perf_counter() - started_wall) * 1000, (process_time() - started_cpu) * 1000]
        self.assertEqual((choice['type'], choice['unit_id']), ('move', small.unit_id))
        self.play(board, choice)
        self.assertTrue(board.unit_target_in_range_and_line(small, enemy, small.targeting_range()))
        self.outcome(action=choice, landing=small.position.to_dict(), after_distance=1)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
                    seed=self.audit_spec['seed'], choice=choice, samples_wall_cpu_ms=[sample],
                    verified_components=['small_stone/SmallStoneAIPolicy'],
                    selection='完整标准AI选择真正小石的第一步，实际移动进入普攻范'))
