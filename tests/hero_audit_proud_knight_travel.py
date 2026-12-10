"""R200 with the real ally-granted travel skill and a mounted rider."""

import random

from hero_audit_big_stone_ai import BigStoneChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai


class ProudKnightTravelAudit(BigStoneChoices):
    def allied_travel_dismounts_the_knight_and_expires_after_the_donor_is_lost(self):
        code = 'companion_travel'
        knight, donor, other, victim, hunter = (create_hero(name, side) for name, side in (
            ('excel_r200', 1), ('excel_r061', 1), ('excel_r061', 2), ('bard', 2), ('bard', 2)))
        self.assertNotIn(code, knight.skill_map())
        board = self.board([(knight, 1, 4), (donor, 7, 4), (other, 1, 0), (victim, 9, 5), (hunter, 7, 1)],
                           (knight, hunter, donor, other), reserved=1, background_side=2)
        board.fast_ai_simulation = False
        mount = board.mounted_unit_for(knight)
        self.assertIsNotNone(mount)
        self.assertIn(code, knight.skill_map())
        self.assertIsNot(knight.get_skill(code), mount.get_skill(code))
        self.assertNotIn(code, donor.skill_map())

        knight.current_mana = 0
        random.seed(0)
        paid = self.skill(knight, 'proud_holy_warhorse', choice_code='mana', cells=[Position(2, 4).to_dict()])
        self.play(board, paid)
        self.assertEqual(knight.get_skill('proud_holy_warhorse').uses_this_turn, 1)
        self.assertFalse(self.spawned(board, knight, 'proud_knight_holy_warhorse'))
        mount.cannot_move = True
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(knight.position)
                                   if cell not in board.unit_cells(mount))
        board.blocked_cells.add((1, 1))
        outside = other.position
        self.play(board, self.skill(knight, 'proud_heaven_conquest', target_unit_id=other.unit_id))
        self.assertEqual(other.position, outside)
        self.assertFalse(knight.get_skill('proud_heaven_conquest').can_use(board, knight)[0])
        front, rear = Position(8, 4), Position(6, 4)
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(donor.position)
                                   if cell not in (front, rear))
        victim.current_hp, victim.current_mana, victim.base_stats.defense = .25, 0, 1
        donor.current_hp, donor.current_mana = .25, 0
        hunter.current_mana, hunter.base_stats.attack = 0, 12
        travel = knight.get_skill(code)
        self.assertEqual(board.distance_between_units(knight, donor), 6)
        self.assertCountEqual(travel.choices(board, knight)[donor.unit_id], [front, rear])
        self.assertNotIn(other.unit_id, travel.choices(board, knight))
        self.assertEqual(len(board.all_units()), 30)
        self.save_board(board, knight, '骑士真的乘钢铁马，只有己方豹头人前格的结伴而行可在本轮击破残血敌将')

        def travel_to(cell):
            return self.skill(knight, code, target_unit_id=donor.unit_id, dest_x=cell.x, dest_y=cell.y)

        inferior = self.restore()
        self.play(inferior, travel_to(rear))
        source, target = inferior.get_unit(knight.unit_id), inferior.get_unit(victim.unit_id)
        with self.assertRaises(ActionError):
            inferior.perform_action(self.attack(source, target))
        self.assertEqual(source.position, rear)

        def complete(world, action):
            source, anchor, target, chaser, body = (world.get_unit(unit.unit_id)
                                                   for unit in (knight, donor, victim, hunter, mount))
            self.assertEqual((action.get('skill_code'), action.get('target_unit_id'),
                              action.get('dest_x'), action.get('dest_y')),
                             (code, anchor.unit_id, front.x, front.y))
            self.play(world, action)
            self.assertEqual((source.position, source.normal_move_actions_used, source.current_mana),
                             (front, 0, 0))
            self.assertEqual(body.position, Position(1, 4))
            self.assertIsNone(world.mounted_unit_for(source))
            self.assertIsNone(world.rider_for(body))
            self.assertEqual(source.get_skill(code).uses_this_turn, 1)
            with self.assertRaises(ActionError):
                world.perform_action(travel_to(rear))
            self.play(world, self.attack(source, target))
            self.assertNotIn(target.unit_id, world.units)
            self.advance(world, chaser)
            self.play(world, self.attack(chaser, anchor))
            self.assertNotIn(anchor.unit_id, world.units)
            self.play(world, {'type': 'end_turn'})
            self.assertNotIn(code, source.skill_map())
            self.assertNotIn(code, body.skill_map())
            self.assertIn(other.unit_id, world.units)
            return dict(landing=source.position.to_dict(), dismounted=True, victory=True, grant_expired=True)

        manual = travel_to(front)
        expected = complete(board, manual)
        trial = self.restore()
        decision = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')[0]
        self.outcome(manual=manual, expected=expected, inferior_landing=rear.to_dict(), standard=decision)
        actual = complete(trial, decision)
        self.assertEqual(actual, expected)
        self.outcome(manual=manual, expected=expected, inferior_landing=rear.to_dict(),
                     standard=decision, standard_result=actual)
