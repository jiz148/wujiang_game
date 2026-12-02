"""R193's native Water Wave and Mana Return through formal declarations."""

from hero_audit_strawman_haste_harden import StrawmanHasteHardenAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class SektoruActiveAudit(StrawmanHasteHardenAudit):
    @staticmethod
    def cells(*points):
        return [dict(x=x, y=y) for x, y in points]

    def use_empty_soul(self, board, actor):
        cast = self.skill(actor, 'gladiator_soul')
        self.assertEqual(board.build_queued_action(cast).target_unit_ids, [])
        self.play(board, cast)
        self.assertEqual(actor.get_skill('gladiator_soul').uses_this_battle, 1)

    def standard_wave_chooses_two_kills_over_a_shield_and_friendly_fire(self):
        owner, first, second, shielded, ally = [create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 1))]
        board = self.make_board([(owner, 12, 5), (first, 15, 8), (second, 15, 9),
                                (shielded, 15, 2), (ally, 15, 3)], (owner, shielded))
        owner.current_mana, owner.cannot_move = 5, True
        for unit in (first, second, shielded, ally):
            unit.current_mana, unit.base_stats.defense = 0, 2
        ally.current_mana = ally.max_mana()
        first.current_hp = second.current_hp = 0.25
        ally.current_hp = ally.max_health = 2
        shielded.current_hp, shielded.max_health, shielded.shields = 4, 4, 1
        self.use_empty_soul(board, owner)
        wave = owner.get_skill('water_wave_cannon')
        self.assertEqual((owner.targeting_range(), owner.stat('attack'), wave.mana_cost, wave.max_uses_per_turn),
                         (3, 2, 2, 2))
        control = self.skill(owner, wave.code, cells=self.cells((14, 8), (14, 9), (15, 8), (15, 9)))
        clipped = self.skill(owner, wave.code, cells=self.cells((15, 2), (15, 3)))
        self.assertTrue(board.unit_target_in_range_and_line(owner, first, owner.targeting_range()))
        self.assertFalse(board.unit_target_in_range_and_line(owner, second, owner.targeting_range()))
        for points in (((10, 9), (10, 10), (11, 9), (11, 10)), ((14, 8), (14, 9), (15, 8))):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(owner, wave.code, cells=self.cells(*points)))
        self.assertEqual((owner.current_mana, wave.uses_this_turn), (5, 0))

        def bad_area(world):
            source, enemy, friend = [world.get_unit(unit.unit_id) for unit in (owner, shielded, ally)]
            queued = world.build_queued_action(clipped)
            self.assertCountEqual(queued.target_cells, [core.Position(15, 2), core.Position(15, 3)])
            self.assertCountEqual(queued.target_unit_ids, [enemy.unit_id, friend.unit_id])
            self.play(world, clipped)
            self.assertEqual((source.current_mana, enemy.current_hp, enemy.total_shields(), friend.current_hp),
                             (3, 4, 0, 1.5))
            self.assertEqual([world.get_unit(unit.unit_id).current_hp for unit in (first, second)], [0.25, 0.25])
            return dict(enemy_damage=0, enemy_shield_removed=True, ally_loss=0.5, both_enemies_alive=True)

        def settle(world, action, *, automatic):
            source, enemy, friend = [world.get_unit(unit.unit_id) for unit in (owner, shielded, ally)]
            skill = source.get_skill(wave.code)
            self.assertEqual(action.get('skill_code'), wave.code)
            queued = world.build_queued_action(action)
            self.assertCountEqual(queued.target_unit_ids, [first.unit_id, second.unit_id])
            self.assertFalse(queued.payload['ignore_shield'])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((source.current_mana, skill.uses_this_turn, enemy.total_shields(), friend.current_hp),
                             (3, 1, 1, 2))
            self.play(world, clipped)
            self.assertEqual((source.current_mana, skill.uses_this_turn, enemy.current_hp,
                              enemy.total_shields(), friend.current_hp), (1, 2, 4, 0, 1.5))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(clipped)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (2, 2))
            self.advance(world, source)
            source.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(clipped)
            source.gain_mana(1)
            self.play(world, clipped)
            self.assertEqual((source.current_mana, skill.uses_this_turn, enemy.current_hp, friend.current_hp),
                             (0, 1, 3.5, 1))
            return dict(two_defeated=True, clipped=True, friendly_damage=0.5, same_turn_rejected=True,
                        next_turn_repeat_paid=True)

        self.compare_buff(board, owner, '30单位。远程水波炮同时击破两敌。另一合法棋边区只破敌盾且会伤友。',
                          control, settle, bad_area)

    def standard_mana_return_funds_a_real_followup_while_enemy_funding_does_not(self):
        owner, ally, enemy, near_full, off_line, first, second = [create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('excel_r192', 1), ('bard', 2), ('bard', 1), ('bard', 1),
            ('bard', 2), ('bard', 2))]
        board = self.make_board([(owner, 4, 5), (ally, 7, 5), (enemy, 1, 5), (near_full, 1, 2),
                                (off_line, 6, 6), (first, 8, 5), (second, 9, 5)], (owner, ally, enemy))
        owner.current_mana, owner.cannot_move = 1, True
        ally.current_mana, enemy.current_mana, enemy.base_stats.defense = 0.5, 0, 12
        near_full.current_mana, off_line.current_mana = near_full.max_mana() - 0.25, 0
        for target in (first, second):
            target.current_mana, target.current_hp, target.base_stats.defense = 0, 0.25, 4
        self.use_empty_soul(board, owner)
        recover = owner.get_skill('recover_mana')
        self.assertEqual((recover.mana_cost, recover.max_uses_per_turn, owner.targeting_range()), (1, None, 3))
        control = self.skill(owner, recover.code, target_unit_id=ally.unit_id)
        bad = self.skill(owner, recover.code, target_unit_id=enemy.unit_id)
        cap = self.skill(owner, recover.code, target_unit_id=near_full.unit_id)
        self_refund = self.skill(owner, recover.code, target_unit_id=owner.unit_id)
        reply = self.skill(ally, 'pierce', cells=self.cells((8, 5), (9, 5)))
        for invalid in (off_line, first):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(owner, recover.code, target_unit_id=invalid.unit_id))
        self.assertEqual((owner.current_mana, recover.uses_this_turn), (1, 0))
        self.assertEqual(board.build_queued_action(cap).target_unit_ids, [near_full.unit_id])

        def fund_enemy(world):
            source, friendly, hostile = [world.get_unit(unit.unit_id) for unit in (owner, ally, enemy)]
            self.play(world, bad)
            self.assertEqual((source.current_mana, friendly.current_mana, hostile.current_mana), (0, 0.5, 1))
            self.advance(world, friendly)
            with self.assertRaises(core.ActionError):
                world.perform_action(reply)
            self.assertEqual([world.get_unit(unit.unit_id).current_hp for unit in (first, second)], [0.25, 0.25])
            return dict(enemy_gained=1, ally_pierce_rejected=True)

        def settle(world, action, *, automatic):
            source, friendly, hostile, almost_full = [world.get_unit(unit.unit_id) for unit in
                                                     (owner, ally, enemy, near_full)]
            skill = source.get_skill(recover.code)
            if automatic and action.get('type') == 'attack':
                self.assertEqual(action.get('target_unit_id'), enemy.unit_id)
                self.play(world, action)
                self.assertIs(world.current_turn_unit(), source)
                self.assertEqual(source.current_mana, 1)
                action, _, _ = self.choose(world, source)
                print('同回合普攻后的标准选择', action, flush=True)
            self.assertEqual((action.get('skill_code'), action.get('target_unit_id')), (recover.code, ally.unit_id))
            self.assertEqual(world.build_queued_action(action).target_unit_ids, [ally.unit_id])
            self.play(world, action)
            self.assertEqual((source.current_mana, friendly.current_mana, hostile.current_mana, skill.uses_this_turn),
                             (0, 1.5, 0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(cap)
            source.gain_mana(2)
            self.play(world, cap)
            self.assertEqual((almost_full.current_mana, source.current_mana, skill.uses_this_turn),
                             (almost_full.max_mana(), 1, 2))
            self.play(world, self_refund)
            self.assertEqual((source.current_mana, friendly.current_mana, skill.uses_this_turn), (1, 1.5, 3))
            self.advance(world, friendly)
            self.play(world, reply)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual(friendly.current_mana, 0)
            return dict(funded_ally=True, capped_gain=0.25, third_same_turn=True, self_net_mana=0, followup_defeated_two=True)

        self.compare_buff(board, owner, '30单位。同盘可给敌军回魔，但标准给0.5魔友军回到1.5魔并实际接力穿刺双杀。',
                          control, settle, fund_enemy)
