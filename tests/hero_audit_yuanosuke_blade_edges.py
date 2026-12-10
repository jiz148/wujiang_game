"""R214 shielded slash effects and malformed geometry at the formal action boundary."""

import random

from hero_audit_lucun_wall_choices import LucunChoices, core, create_hero


class YuanosukeBladeEdges(LucunChoices):
    @staticmethod
    def cells(*coordinates):
        return [dict(x=x, y=y) for x, y in coordinates]

    def shields_cancel_rose_and_thorn_secondary_effects_and_bad_shapes_do_not_commit(self):
        owner = create_hero('excel_r214', 1)
        defender, rose_control, thorn_control, reserve = [create_hero('bard', 2) for _ in range(4)]
        board = self.board([(owner, 5, 5), (defender, 6, 5), (rose_control, 5, 4),
                            (thorn_control, 8, 5), (reserve, 14, 9)],
                           (owner, defender, rose_control, thorn_control, reserve))
        for opponent in (defender, rose_control, thorn_control):
            opponent.current_hp, opponent.max_health, opponent.current_mana, opponent.base_stats.defense = 2, 4, 0, 3
        defender.current_mana = 1
        rose = self.skill(owner, 'rose_cut')
        thorn = self.skill(owner, 'thorn_cut', cells=self.cells((6, 5), (7, 5), (8, 5), (9, 5)))
        bad_thorn = self.skill(owner, 'thorn_cut', cells=self.cells((6, 5), (7, 5), (8, 6), (9, 6)))
        bad_lily = self.skill(owner, 'lily_cut', cells=self.cells((6, 5), (6, 6), (5, 6), (4, 5)))
        valid_lily = self.skill(owner, 'lily_cut', cells=self.cells((3, 5), (4, 5), (3, 6), (4, 6)))
        protection = dict(type='chain_react', unit_id=defender.unit_id, action_code='protection',
                          target_unit_ids=[defender.unit_id])
        self.assertCountEqual(board.build_queued_action(rose).target_unit_ids, [defender.unit_id, rose_control.unit_id])
        self.assertCountEqual(board.build_queued_action(thorn).target_unit_ids, [defender.unit_id, thorn_control.unit_id])
        self.assertEqual(board.build_queued_action(valid_lily).target_unit_ids, [])
        self.save_board(board, owner, '同一名敌方吟游诗人分别在玫瑰、蔷薇的真实连锁里用保护挡伤。各有一名同步命中的无盾敌作对照。本盘还提交蔷薇折线和百合非矩形。')

        def state(world):
            actor = world.get_unit(owner.unit_id)
            return (actor.current_hp, actor.current_mana,
                    tuple(actor.get_skill(code).uses_this_turn for code in ('rose_cut', 'thorn_cut', 'lily_cut')),
                    random.getstate(), world.chess_rng.getstate())

        bad = self.restore()
        corrections = [(bad_thorn, thorn), (bad_lily, valid_lily)]
        for illegal, valid in corrections:
            before = state(bad)
            with self.assertRaises(core.ActionError):
                bad.perform_action(illegal)
            self.assertEqual(state(bad), before)
            self.assertIsNone(bad.pending_chain)
            self.assertTrue(bad.get_unit(owner.unit_id).get_skill(valid['skill_code']).can_use(
                bad, bad.get_unit(owner.unit_id), valid)[0])

        def shielded(world, action, unshielded, effect):
            guarded, control = [world.get_unit(unit.unit_id) for unit in (defender, unshielded)]
            world.perform_action(action)
            window = world.pending_chain
            self.assertIsNotNone(window)
            self.assertEqual(window.current_unit_id(), guarded.unit_id)
            self.assertIn(('protection', 2), {(option.action_code, option.chain_speed)
                                               for option in window.options_by_unit[guarded.unit_id]})
            self.play(world, protection)
            self.assertEqual((guarded.current_hp, guarded.current_mana, guarded.total_shields()), (2, 0, 1))
            self.assertFalse(guarded.has_status(effect))
            self.assertEqual(control.current_hp, 1.5)
            self.assertTrue(control.has_status(effect))
            return dict(real_protection=protection, guarded_hp=guarded.current_hp, guarded_shield=guarded.total_shields(),
                        guarded_has_status=guarded.has_status(effect), unshielded_hp=control.current_hp,
                        unshielded_status=effect)

        rose_result = shielded(board, rose, rose_control, '玫瑰封技')
        thorn_result = shielded(self.restore(), thorn, thorn_control, '蔷薇禁回')
        self.evidence(actual_units=30, rose=rose_result, thorn=thorn_result, actual_bad_thorn=bad_thorn,
                      actual_bad_lily=bad_lily, thorn_non_line_rejected=True, lily_non_rectangle_rejected=True,
                      both_rng_streams_unchanged=True, no_mana_or_cadence_spent=True)
