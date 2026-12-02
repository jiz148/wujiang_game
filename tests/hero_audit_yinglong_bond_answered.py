"""应龙以正式分身验证 SEM-COMMON-SPLIT-BOND=A。"""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_yinglong_common import YinglongCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyStatus
from wujiang.tools.ai_stress import atomic_json


class YinglongBondAnsweredAudit(YinglongCommonAudit):
    def split_receives_archer_range_once(self):
        self.check_split_formation('弓箭', ('excel_r107', 'excel_r141'), expected_count=3, expected_stats=(5, 4))

    def split_receives_assassin_speed_once(self):
        self.check_split_formation('刺客', ('excel_r044', 'excel_r053', 'excel_r117'),
                                   expected_count=3, expected_stats=(4, 5))

    def split_does_not_activate_below_threshold_archer_formation(self):
        self.check_split_formation('弓箭', ('excel_r107',), expected_count=2, expected_stats=(4, 4))

    def check_split_formation(self, role, extra_codes, *, expected_count, expected_stats):
        actor = create_hero('excel_r161', 1)
        enemy = create_hero('bard', 2)
        swords = ('excel_r041', 'excel_r047', 'excel_r055')
        contributors = [create_hero(code, 1) for code in (*extra_codes, *swords)]
        places = [(actor, 5, 5), (enemy, 8, 6)]
        places.extend((unit, 2 + index * 2, 9) for index, unit in enumerate(contributors))
        battle = self.make_board(places, (actor, enemy))
        self.assertEqual(len(battle.all_units()), 30)
        # The audit board's other units are battlefield background. Only the
        # declared chess pieces participate in the pre-battle formation count.
        formation = [actor, *contributors]
        pieces = [SimpleNamespace(code=unit.hero_code) for unit in formation]
        catalog = {unit.hero_code: dict(role=unit.role, race=unit.race, attribute=unit.attribute)
                   for unit in formation}
        counts = {entry['name']: entry for entry in synergy_counts(pieces, catalog)
                  if entry['category'] == 'role'}
        self.assertEqual((counts[role]['count'], counts[role]['tier']), (expected_count, int(expected_count >= 3)))
        self.assertEqual((counts['剑士']['count'], counts['剑士']['tier']), (3, 1))

        def board_stats(unit):
            return unit.targeting_range(), unit.normal_move_distance()

        printed = board_stats(actor)
        self.assertEqual(printed, (4, 4))
        enemy_before = board_stats(enemy)
        bond = SynergyField({1: [entry for entry in counts.values() if entry['tier']]})
        battle.add_field_effect(bond)
        bond.apply_initial(battle)
        self.assertEqual(board_stats(actor), expected_stats)
        self.assertEqual(board_stats(enemy), enemy_before)
        self.assertIn('chess_synergy_pierce', actor.skill_map())

        chosen_cells = [core.Position(4, 5), core.Position(5, 4), core.Position(6, 5)]
        footprint = {actor.position, *chosen_cells}
        mana_before = actor.current_mana
        split = self.skill(actor, 'split', cells=[cell.to_dict() for cell in chosen_cells])
        self.play(battle, split)
        copies = self.clones(battle, actor)
        self.assertEqual(len(copies), 3)
        self.assertEqual({actor.position, *(clone.position for clone in copies)}, footprint)
        self.assertEqual((actor.current_mana, board_stats(actor)), (mana_before - 1.5, expected_stats))
        observed = [dict(unit=clone.unit_id, position=clone.position.to_dict(),
                         base_range=clone.base_stats.attack_range, base_speed=clone.base_stats.speed,
                         effective=board_stats(clone), skills=sorted(clone.skill_map())) for clone in copies]
        record = dict(decision='SEM-COMMON-SPLIT-BOND', role=role, count=counts[role]['count'],
                      tier=counts[role]['tier'], printed=printed, source=board_stats(actor),
                      split=split, copies=observed)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual([board_stats(clone) for clone in copies], [expected_stats] * 3)
        for clone in copies:
            self.assertEqual((clone.base_stats.attack_range, clone.base_stats.speed), printed)
            applied = [status for status in clone.statuses if isinstance(status, SynergyStatus)
                       and (status.sponsor_side, status.category, status.key) == (actor.player_id, 'role', role)]
            self.assertEqual(len(applied), counts[role]['tier'])
        self.assertTrue(all(clone.cannot_attack and clone.cannot_use_skills and not clone.turn_ready for clone in copies))
        self.assertTrue(all(not clone.skill_map() and not clone.action_skills() for clone in copies))

        self.advance(battle, enemy)
        self.advance(battle, actor)
        walks = []
        speed_control = next(clone for clone in copies if clone.position.y == 4 or clone.position.x == 6)
        for clone in (speed_control, *(unit for unit in copies if unit is not speed_control)):
            self.assertTrue(clone.can_take_turn_actions(battle))
            with self.assertRaises(core.ActionError):
                battle.perform_action(dict(type='attack', unit_id=clone.unit_id, target_unit_id=enemy.unit_id))
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.skill(clone, 'chess_synergy_pierce', cells=[enemy.position.to_dict()]))
            if clone is speed_control and role == '刺客':
                origin = clone.position
                route = [core.Position(origin.x + step, origin.y) for step in range(1, 7)]
                self.assertTrue(all(battle.can_place_unit(clone, cell, mover=clone, ignore=clone) for cell in route))
                too_far = dict(type='move', unit_id=clone.unit_id, path=[cell.to_dict() for cell in route])
                with self.assertRaises(core.ActionError):
                    battle.perform_action(too_far)
                self.assertEqual((clone.position, clone.normal_move_actions_used), (origin, 0))
                record['six_step_rejected'] = too_far
                landing = route[-2]
                move = dict(type='move', unit_id=clone.unit_id, path=[cell.to_dict() for cell in route[:-1]])
            else:
                neighbors = battle.reachable_positions(clone, max_distance=1, use_movement_cost=True)
                landing = min((cell for cell in neighbors if cell != clone.position), key=lambda cell: (cell.y, cell.x))
                move = self.move(clone, landing)
            self.play(battle, move)
            self.assertEqual((clone.position, clone.normal_move_actions_used), (landing, 1))
            walks.append(dict(action=move, destination=landing.to_dict(), attack_rejected=True, pierce_rejected=True))
        record['moves'] = walks
        atomic_json(Path('outcome.json'), record)
