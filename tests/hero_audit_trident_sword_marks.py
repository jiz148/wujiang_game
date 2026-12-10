"""R210 marks a true damage target whether native or Sword-bound Pierce is used first."""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_ed_native_edges import EdNativeEdges, create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class TridentSwordMarks(EdNativeEdges):
    def native_and_sword_pierce_build_one_shared_pursuit_mark_in_both_orders(self):
        native, granted = 'pierce', 'chess_synergy_pierce'
        observed = []
        for order in ((native, granted), (granted, native)):
            with self.subTest(order=order):
                owner, sword_first, sword_second, target = (create_hero(code, side) for code, side in (
                    ('excel_r210', 1), ('excel_r041', 1), ('excel_r047', 1), ('bard', 2)))
                board = self.arena([(owner, (5, 5)), (sword_first, (3, 8)),
                                    (sword_second, (5, 8)), (target, (6, 5))],
                                   (owner, target, sword_first, sword_second))
                board.fast_ai_simulation = False
                lineup = [owner, sword_first, sword_second]
                catalog = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                           for unit in lineup}
                counts = synergy_counts([SimpleNamespace(code=unit.hero_code) for unit in lineup], catalog)
                bond = next(row for row in counts if (row['category'], row['name']) == ('role', '剑士'))
                self.assertEqual((bond['count'], bond['tier']), (3, 1))
                self.assertNotIn(granted, owner.skill_map())
                field = SynergyField({owner.player_id: [bond]})
                board.add_field_effect(field)
                field.apply_initial(board)
                self.assertEqual((owner.get_skill(native).mana_cost, owner.get_skill(granted).mana_cost), (1.5, 0))
                self.assertNotIn(granted, target.skill_map())
                owner.current_mana, target.current_mana, target.shields = 1.5, 0, 2
                opening_hp = target.current_hp
                marks, actual_mana = [], []
                cells = [dict(x=6, y=5), dict(x=7, y=5)]
                for index, code in enumerate(order, 1):
                    action = self.skill(owner, code, cells=cells)
                    self.assertEqual(board.build_queued_action(action).target_unit_ids, [target.unit_id])
                    self.play(board, action)
                    marks_for_owner = [status for status in target.statuses
                                       if status.name == '杏村追击记号' and status.source_unit_id == owner.unit_id]
                    self.assertEqual(len(marks_for_owner), 1)
                    self.assertEqual((marks_for_owner[0].count, target.current_hp, target.total_shields()),
                                     (index, opening_hp, 2 - index))
                    marks.append(marks_for_owner[0].count)
                    actual_mana.append(owner.current_mana)
                self.assertEqual((owner.get_skill(native).uses_this_turn, owner.get_skill(granted).uses_this_turn),
                                 (1, 1))
                self.assertEqual(actual_mana, [0, 0] if order[0] == native else [1.5, 0])
                self.assertEqual(marks_for_owner[0].armed_turn, board.turn_number)
                observed.append(dict(order=list(order), marks=marks, mana=actual_mana,
                                     target_health_unchanged=True, target_shields=target.total_shields()))
        atomic_json(Path('outcome.json'), dict(branches=observed,
                    same_source_retains_one_mark=True, independent_skill_counters=True))
