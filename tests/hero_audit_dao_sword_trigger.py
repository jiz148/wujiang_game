"""Time both passive sword effects through formal actions on one full board."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DaoSwordTrigger(GreatGodChoices):
    def movement_and_attack_trigger(self):
        dao, enemy = create_hero('excel_r162', 1), create_hero('bard', 2)
        battle = self.make_board([(dao, 4, 5), (enemy, 9, 5)], (dao, enemy))
        battle.remove_unit(next(unit for unit in battle.all_units() if unit.hero_code == 'elite_soldier'))
        battle.perform_action(dict(type='skill', unit_id=dao.unit_id, skill_code='dao_sword_summon', x=5, y=5))
        self.settle(battle)
        sword, = (unit for unit in battle.player_units(1) if unit.hero_code == 'dao_sword')
        self.advance(battle, dao)
        self.assertEqual(len(battle.all_units()), 30)
        self.assertTrue(dao.turn_ready and sword.turn_ready)
        enemy.max_health = enemy.current_hp = 2
        enemy.base_stats.defense = 2
        start_wall, start_cpu = perf_counter(), process_time()
        battle.perform_action(dict(type='move', unit_id=sword.unit_id, x=7, y=5))
        self.settle(battle)
        moved = (sword.normal_move_actions_used, dao.turn_ready)
        attack = dict(type='attack', unit_id=sword.unit_id, cells=[dict(x=8, y=5), dict(x=9, y=5)])
        battle.perform_action(attack)
        self.settle(battle)
        elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        renewed = (sword.attacks_used, sword.normal_move_actions_used, dao.turn_ready, enemy.current_hp)
        self.assertEqual(moved, (1, False))
        self.assertEqual(renewed, (1, 0, False, 1))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    verified_components=['DaoSwordActionLock', 'DaoSwordAttackRenewal'],
                    selection='正式剑移动及普攻，合计触发耗时', samples_wall_cpu_ms=[elapsed],
                    action=attack, after_move=moved, after_attack=renewed))
