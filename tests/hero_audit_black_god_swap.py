"""两名黑神的同名分身随机换位与本体被破坏后的归属清理。"""

import random
from pathlib import Path
from unittest.mock import patch

from hero_audit_black_god_refund import BlackGodRefundAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BlackGodSwapAudit(BlackGodRefundAudit):
    def swap_can_choose_an_older_allied_clone_and_death_cleans_only_own_group(self):
        first, second = (create_hero('excel_r164', 1) for _ in range(2))
        enemy = create_hero('bard', 2)
        enemy.base_stats.attack = 10
        second.current_hp, second.current_mana = 0.25, 1.5
        battle = self.refund_board(first, second, enemy)

        first_origin = first.position
        first_cells = [(7, 4), (6, 5), (7, 6), (5, 3), (5, 7), (4, 8)]
        older = self.summon(battle, first, first_cells)
        self.assertEqual(first.position, first_origin)
        self.assertEqual(set(older), set(first_cells))
        previous = older[7, 4]
        previous_position = previous.position
        other_origins = {clone.unit_id: clone.position for clone in older.values() if clone is not previous}

        self.advance(battle, second)
        second_origin = second.position
        second_cells = [(8, 5), (9, 4), (9, 6), (10, 3), (11, 4), (11, 6)]
        split = dict(type='skill', unit_id=second.unit_id, skill_code='black_god_split',
                     cells=[dict(x=x, y=y) for x, y in second_cells])
        lottery = {}

        def draw_previous_clone(candidates, *, action_name, **kwargs):
            self.assertEqual(action_name, '分身制造换位对象')
            candidate_ids = [unit.unit_id for unit in candidates]
            self.assertEqual((len(candidate_ids), len(set(candidate_ids))), (12, 12))
            self.assertNotIn(first.unit_id, candidate_ids)
            self.assertTrue({clone.unit_id for clone in older.values()} <= set(candidate_ids))
            selected_index = candidate_ids.index(previous.unit_id)
            lottery.update(candidates=candidate_ids, selected_index=selected_index, selected=previous.unit_id)
            return candidates[selected_index]

        random.seed(1)
        battle.chess_rng.seed(1)
        with patch.object(battle, 'choose_random', side_effect=draw_previous_clone) as choose:
            battle.perform_action(split)
            self.settle(battle)
        self.assertEqual(choose.call_count, 1)
        newest = [unit for unit in battle.all_units() if getattr(unit, 'black_god_source_id', None) == second.unit_id]
        self.assertEqual(len(newest), 6)
        self.assertEqual({unit.position for unit in newest}, {core.Position(*cell) for cell in second_cells})
        self.assertEqual((first.position, second.position, previous.position),
                         (first_origin, previous_position, second_origin))
        self.assertEqual({unit.unit_id: unit.position for unit in older.values() if unit is not previous}, other_origins)
        for owner, group in ((first, older.values()), (second, newest)):
            self.assertTrue(all(unit.summoner_id == unit.black_god_source_id == owner.unit_id
                                and battle.controlling_hero_id(unit) == owner.unit_id for unit in group))
        self.assertEqual((len(battle.all_units()), second.current_mana), (30, 0))

        self.advance(battle, enemy)
        self.assertEqual(battle.units_at(previous_position), [second])
        self.assertTrue(battle.unit_target_in_range_and_line(enemy, second, enemy.targeting_range()))
        surviving_before = {unit.unit_id: (unit.position, unit.current_hp) for unit in (first, *older.values())}
        attack = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=second.unit_id)
        declaration = battle.build_queued_action(attack)
        self.assertEqual(declaration.target_unit_ids, [second.unit_id])
        battle.perform_action(attack)
        self.settle(battle)
        destroyed = {unit.unit_id for unit in battle.destroyed_units}
        lost = {second.unit_id, *(unit.unit_id for unit in newest)}
        self.assertTrue(lost <= destroyed)
        self.assertTrue(lost.isdisjoint(battle.units))
        self.assertTrue(all(unit.alive and unit.unit_id in battle.units for unit in (first, *older.values())))
        self.assertEqual({unit.unit_id: (unit.position, unit.current_hp) for unit in (first, *older.values())},
                         surviving_before)
        self.assertEqual((battle.controlling_hero_id(previous), len(battle.all_units()), battle.winner),
                         (first.unit_id, 23, None))
        atomic_json(Path('outcome.json'), dict(
            no_swap_seed=2, swap_seed=1, first_source=first.unit_id, second_source=second.unit_id,
            first_cells=first_cells, second_split=split, lottery=lottery, attack=attack,
            switched=dict(old_clone=previous.unit_id, old_position=previous_position.to_dict(),
                          surviving_position=previous.position.to_dict(), controller=first.unit_id),
            destroyed=sorted(lost), survivors=sorted(surviving_before), final_unit_count=len(battle.all_units())))
