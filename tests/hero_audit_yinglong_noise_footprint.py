"""Formal Scale Noise comparison for one and two occupied cells."""

from pathlib import Path

from hero_audit_yinglong_special import YinglongSpecialAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class YinglongNoiseFootprintAudit(YinglongSpecialAudit):
    def noise_counts_occupied_cells_once_per_recipient(self):
        dragon = create_hero('excel_r161', 1)
        wide, single, partial, outside = (create_hero('elite_soldier', 2) for _ in range(4))
        for unit in (wide, partial):
            unit.set_footprint_offsets([(0, 0), (1, 0)])
        enemies = (wide, single, partial, outside)
        battle = self.make_board([(dragon, 5, 5), (wide, 3, 3), (single, 5, 3),
                                  (partial, 7, 5), (outside, 8, 7)], (dragon, wide))
        for unit in enemies:
            unit.max_health = unit.current_hp = 20
            unit.base_stats.defense = 3
        self.assertEqual(dragon.stat('attack'), 3)
        action = self.skill(dragon, self.noise)
        declared = battle.build_queued_action(action)
        self.assertCountEqual(declared.target_unit_ids, [unit.unit_id for unit in enemies[:-1]])
        occupied = [len(set(declared.target_cells).intersection(battle.unit_cells(unit))) for unit in enemies]
        self.assertEqual(occupied, [2, 1, 1, 0])
        self.play(battle, action)
        remaining = [unit.current_hp for unit in enemies]
        self.assertEqual(remaining, [19, 19.5, 19.5, 20])
        self.assertEqual((dragon.get_skill(self.noise).uses_this_battle, dragon.attacks_used), (1, 0))
        atomic_json(Path('outcome.json'), dict(action=action, declared=list(declared.target_unit_ids),
                    occupied_cells=occupied, remaining_health=remaining,
                    geometry=[core.Position(cell.x, cell.y).to_dict() for cell in declared.target_cells]))
