"""The movement reset can only be useful if a real movement route exists."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class DeadSoulResetPaths(GreatGodAudit):
    def uses_reset_when_route_is_open(self):
        actor, enemy = create_hero('excel_r160', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 3, 5), (enemy, 9, 5)], (actor, enemy))
        actor.current_mana = enemy.current_mana = 0
        walk = dict(type='move', unit_id=actor.unit_id)
        battle.perform_action(walk | dict(x=4, y=5))
        self.assertEqual(actor.normal_move_actions_used, 1)
        self.save_board(battle, actor, '已实际普移一次，前方连续空路，付出能力后可再走进相距两格的攻击位')
        control = dict(type='skill', unit_id=actor.unit_id, skill_code='forbidden_magus_sin',
                       option_code='speed|move')
        target_cell = dict(x=7, y=5)

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            before = source.stat('speed')
            self.assertEqual((action.get('skill_code'), action.get('option_code')),
                             ('forbidden_magus_sin', 'speed|move'))
            board.perform_action(action)
            self.assertEqual((source.stat('speed'), source.normal_move_actions_used), (before - 1, 0))
            board.perform_action(walk | target_cell)
            self.assertEqual((source.position.to_dict(), source.normal_move_actions_used), (target_cell, 1))
            self.assertTrue(board.attack_target_allowed(source, board.get_unit(enemy.unit_id))[0])
            return dict(speed=source.stat('speed'), position=source.position.to_dict())

        manual = play(battle, control)
        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        record = dict(manual=control, manual_result=manual, standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        record['standard_result'] = play(restored, chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(record['standard_result'], manual)

    def saves_speed_when_only_reverse_route(self):
        actor, enemy = create_hero('excel_r160', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 3, 5), (enemy, 8, 5)], (actor, enemy))
        actor.current_mana = 0
        enemy.current_mana = 0
        open_cells = {unit.position for unit in battle.all_units()}
        open_cells.update(core.Position(x, 5) for x in (3, 4, 6, 7))
        battle.blocked_cells.update((x, y) for x in range(battle.width) for y in range(battle.height)
                                    if core.Position(x, y) not in open_cells)
        battle.perform_action(dict(type='move', unit_id=actor.unit_id, x=4, y=5))
        self.assertEqual(actor.normal_move_actions_used, 1)
        self.save_board(battle, actor, '可站的前方格和敌人被整列地形隔开，刷新后本轮只能原路后退')
        before = actor.stat('speed')
        sacrifice = dict(type='skill', unit_id=actor.unit_id, skill_code='forbidden_magus_sin',
                         option_code='speed|move')
        battle.perform_action(sacrifice)
        self.assertEqual(actor.stat('speed'), before - 1)
        destinations = battle.reachable_positions(actor, max_distance=actor.normal_move_distance(),
                                                  use_movement_cost=True)
        self.assertEqual(destinations, [core.Position(3, 5)])
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=actor.unit_id, x=6, y=5))
        battle.perform_action(dict(type='move', unit_id=actor.unit_id, x=3, y=5))
        self.assertEqual(actor.position, core.Position(3, 5))

        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        source = restored.get_unit(actor.unit_id)
        restored.perform_action(chosen)
        self.settle(restored)
        record = dict(manual=sacrifice, destinations=[cell.to_dict() for cell in destinations],
                      standard_choice=chosen, old_speed=before, standard_speed=source.stat('speed'),
                      standard_sacrifices=source.get_skill('forbidden_magus_sin').uses_this_battle)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((record['standard_speed'], record['standard_sacrifices']), (before, 0))
