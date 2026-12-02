"""R184 uses the skill granted by a real allied Leopard Man."""

from pathlib import Path

from hero_audit_yaichi_fence import YaichiFenceAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AshigaruCompanionAudit(YaichiFenceAudit):
    code = 'companion_travel'

    def standard_travels_to_the_unique_landing_for_a_real_kill(self):
        actor, donor, opponent_donor, victim, hunter = (create_hero(code, side) for code, side in (
            ('excel_r184', 1), ('excel_r061', 1), ('excel_r061', 2), ('elite_soldier', 2), ('bard', 2)))
        self.assertNotIn(self.code, actor.skill_map())
        board = self.board([(actor, 0, 4), (donor, 7, 4), (opponent_donor, 1, 0), (victim, 10, 4), (hunter, 7, 1)],
                           (actor, hunter, donor, opponent_donor), width=12, height=10, thirty=True)
        good, bad = core.Position(8, 4), core.Position(6, 4)
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(donor.position)
                                   if cell not in (good, bad))
        victim.current_hp, victim.current_mana, victim.base_stats.defense = 0.125, 0, 0
        donor.current_hp, donor.current_mana = 0.125, 0
        hunter.base_stats.attack, hunter.base_stats.attack_range, hunter.current_mana = 12, 3, 0
        actor.get_skill('ashigaru_six_clones').cooldown_remaining = 2
        self.assertIn(self.code, actor.skill_map())
        self.assertNotIn(self.code, donor.skill_map())
        skill = actor.get_skill(self.code)

        def travel(pole, cell):
            return self.skill(actor, self.code, target_unit_id=pole.unit_id, dest_x=cell.x, dest_y=cell.y)

        forward, alternate = travel(donor, good), travel(donor, bad)
        attack = self.attack(actor, victim)
        self.assertEqual(board.distance_between_units(actor, donor), 7)
        with self.assertRaises(core.ActionError):
            board.perform_action(forward)
        self.assertEqual((actor.position, skill.uses_this_turn), (core.Position(0, 4), 0))
        self.play(board, self.walk(actor, 1, 4))
        self.assertEqual((len(board.all_units()), actor.normal_move_actions_used,
                          board.distance_between_units(actor, donor)), (30, 1, 6))
        self.assertTrue(board.unit_target_in_range_and_line(actor, opponent_donor, 6))
        preview = next(item['preview'] for item in board.action_snapshot_for(actor)['actions'] if item['code'] == self.code)
        self.assertEqual((preview['selection']['mode'], preview['target_unit_ids']),
                         ('unit_then_destination', [donor.unit_id]))
        self.assertCountEqual(preview['destinations_by_target'][donor.unit_id], [good.to_dict(), bad.to_dict()])
        for invalid in (travel(opponent_donor, core.Position(2, 0)), travel(donor, donor.position),
                        travel(donor, core.Position(7, 3)), travel(donor, core.Position(9, 4))):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        with self.assertRaises(core.ActionError):
            board.perform_action(attack)
        self.save_board(board, actor, '30单位，已经步行，范6内只有真实己方豹头人可同行。近侧两个合法落点中只有东侧可普攻击破。')

        decoy = self.restore()
        self.play(decoy, alternate)
        self.assertEqual(decoy.get_unit(actor.unit_id).position, bad)
        with self.assertRaises(core.ActionError):
            decoy.perform_action(attack)
        self.assertEqual(decoy.get_unit(victim.unit_id).current_hp, 0.125)

        def settle(world, action, *, autonomous):
            owner, anchor, enemy = (world.get_unit(unit.unit_id) for unit in (actor, donor, hunter))
            granted = owner.get_skill(self.code)
            mana = owner.current_mana
            self.assertEqual((action.get('skill_code'), action.get('target_unit_id'),
                              action.get('dest_x'), action.get('dest_y')), (self.code, anchor.unit_id, good.x, good.y))
            self.play(world, action)
            self.assertEqual((owner.position, owner.normal_move_actions_used, owner.current_mana, granted.uses_this_turn),
                             (good, 1, mana, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(alternate)
            self.assertIn(victim.unit_id, world.basic_attack_target_ids_for_payload(owner))
            finish = (ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), 'standard')[0]
                      if autonomous else attack)
            self.assertEqual((finish.get('type'), finish.get('target_unit_id')), ('attack', victim.unit_id))
            self.play(world, finish)
            self.assertNotIn(victim.unit_id, world.units)

            self.advance(world, owner)
            self.assertEqual(granted.uses_this_turn, 0)
            self.play(world, alternate)
            self.assertEqual((owner.position, granted.uses_this_turn), (bad, 1))
            self.advance(world, enemy)
            self.play(world, self.attack(enemy, anchor))
            self.assertNotIn(anchor.unit_id, world.units)
            self.assertEqual(granted.choices(world, owner), {})
            self.play(world, dict(type='end_turn'))
            self.assertNotIn(self.code, owner.skill_map())
            return dict(landing=good.to_dict(), attack=finish, victim_defeated=True, grant_expired=True)

        expected = settle(board, forward, autonomous=False)
        restored = self.restore()
        selected, _ = ai.choose_turn_bundle_action(restored, restored.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=forward, control=expected, standard_choice=selected))
        observed = settle(restored, selected, autonomous=True)
        self.assertEqual({key: value for key, value in observed.items() if key != 'attack'},
                         {key: value for key, value in expected.items() if key != 'attack'})
        atomic_json(Path('outcome.json'), dict(manual=forward, control=expected, standard_choice=selected, standard=observed))
