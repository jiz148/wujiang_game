"""R207 formal blocked Pull, paid Pierce limits and Light Wall expiry."""

from hero_audit_kamp_native_edges import KampNativeEdges
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class KampRemainingCommonEdges(KampNativeEdges):
    def chain_can_hit_the_first_unit_without_a_legal_adjacent_landing(self):
        kamp, first, farther = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('bard', 2), ('bard', 2)))
        board = self.arena([(kamp, (5, 5)), (first, (9, 5)), (farther, (10, 5))],
                           (kamp, first, farther))
        self.healthy((kamp, first, farther))
        kamp.current_mana = 0.5
        board.blocked_cells.add((6, 5))
        line = [dict(x=x, y=5) for x in range(6, 11)]
        use = self.skill(kamp, 'chain_pull', cells=line)
        declared = board.build_queued_action(use)
        self.assertEqual(declared.target_unit_ids, [first.unit_id])
        self.assertFalse(board.can_place_unit(first, Position(6, 5), ignore=first))
        self.play(board, use)
        settled = (first.position.to_dict(), farther.position.to_dict(), kamp.current_mana,
                   kamp.get_skill('chain_pull').uses_this_turn, first.current_hp, farther.current_hp)
        no_landing = [line for line in board.logs if '没有合法落点' in line]
        self.outcome(first_declared=first.unit_id, settled=settled, no_landing=no_landing)
        self.assertEqual(settled, (dict(x=9, y=5), dict(x=10, y=5), 0, 1, 16, 16))
        self.assertTrue(no_landing)

    def paid_pierce_spends_twice_blocks_on_ordinary_shield_and_accepts_the_clipped_edge(self):
        kamp = create_hero('excel_r207', 1)
        near, far, edge, outside = [create_hero('bard', 2) for _ in range(4)]
        board = self.arena([(kamp, (1, 5)), (near, (2, 5)), (far, (3, 5)),
                            (edge, (0, 5)), (outside, (5, 6))],
                           (kamp, outside, near, far, edge))
        self.healthy((kamp, near, far, edge, outside))
        kamp.current_mana, near.shields = 5, 1
        pierce = kamp.get_skill('pierce')
        partial = self.skill(kamp, pierce.code, cells=[dict(x=2, y=5)])
        full = self.skill(kamp, pierce.code, cells=[dict(x=2, y=5), dict(x=3, y=5)])
        clipped = self.skill(kamp, pierce.code, cells=[dict(x=0, y=5)])
        with self.assertRaises(ActionError):
            board.perform_action(partial)
        self.assertEqual((kamp.current_mana, pierce.uses_this_turn), (5, 0))
        declaration = board.build_queued_action(full)
        self.assertFalse(declaration.payload.get('ignore_shield'))
        self.assertCountEqual(declaration.target_unit_ids, [near.unit_id, far.unit_id])
        self.play(board, full)
        first = (kamp.current_mana, pierce.uses_this_turn, near.total_shields(),
                 near.current_hp, far.current_hp, edge.current_hp, outside.current_hp)
        # The independent aftershock can still deal one point after the shield consumed the Pierce.
        self.assertEqual(first, (3.5, 1, 0, 15, 14, 15, 16))
        edge_declaration = board.build_queued_action(clipped)
        self.assertEqual(edge_declaration.target_cells, [Position(0, 5)])
        self.assertEqual(edge_declaration.target_unit_ids, [edge.unit_id])
        self.play(board, clipped)
        second = (kamp.current_mana, pierce.uses_this_turn, near.current_hp, far.current_hp,
                  edge.current_hp, outside.current_hp)
        self.assertEqual(second, (2, 2, 14, 13, 13, 16))
        with self.assertRaises(ActionError):
            board.perform_action(clipped)
        self.assertEqual((kamp.current_mana, pierce.uses_this_turn), (2, 2))
        self.advance(board, kamp)
        self.assertEqual(pierce.uses_this_turn, 0)
        before = kamp.current_mana
        health_before = [unit.current_hp for unit in (near, far, edge)]
        self.play(board, full)
        self.outcome(first=first, second_edge=second, outside_still_at_full=outside.current_hp,
                     third_rejected=True, reset_fee=before-kamp.current_mana, reset_uses=pierce.uses_this_turn,
                     reset_hp=[unit.current_hp for unit in (near, far, edge)])
        self.assertEqual((before-kamp.current_mana, pierce.uses_this_turn), (1.5, 1))
        self.assertEqual([hp - unit.current_hp for hp, unit in zip(health_before, (near, far, edge))],
                         [2, 2, 1])
        self.assertEqual(outside.current_hp, 16)

    @staticmethod
    def wall(actor, *targets):
        return dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall',
                    target_unit_ids=[unit.unit_id for unit in targets])

    def real_light_wall_protects_self_and_another_target_at_one_mana_each(self):
        kamp, ally, bystander, enemy = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('bard', 1), ('bard', 1), ('excel_r201', 2)))
        board = self.arena([(kamp, (5, 5)), (ally, (6, 5)), (bystander, (5, 6)), (enemy, (7, 5))],
                           (enemy, kamp, ally, bystander))
        self.healthy((kamp, ally, bystander, enemy))
        kamp.current_mana, enemy.current_mana, enemy.base_stats.attack = 2, 1.5, 8
        action = self.skill(enemy, 'pierce', cells=[dict(x=6, y=5), dict(x=5, y=5)])
        board.perform_action(action)
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        self.assertEqual(pending.current_unit_id(), kamp.unit_id)
        self.assertCountEqual(pending.queued_action.target_unit_ids, [kamp.unit_id, ally.unit_id])
        self.assertEqual(kamp.get_skill('light_wall').chain_speed, 2)
        with self.assertRaises(ActionError):
            board.perform_action(self.wall(kamp, kamp, bystander))
        self.assertEqual(kamp.current_mana, 2)
        self.play(board, self.wall(kamp, kamp, ally))
        shields = [unit.total_shields() for unit in (kamp, ally, bystander)]
        hp = [unit.current_hp for unit in (kamp, ally, bystander)]
        grants = [message for message in board.logs if '获得了 1 层临时护盾' in message]
        self.outcome(kamp_mana=kamp.current_mana, hp=hp, shields=shields, actual_grants=grants,
                     invalid_bystander_rejected_before_payment=True)
        self.assertEqual((kamp.current_mana, shields), (0, [0, 0, 0]))
        self.assertEqual(len(grants), 2)
        self.assertEqual(hp, [16, 15, 15])  # Ally and bystander receive the separate aftershock.

    def real_light_wall_unused_shield_expires_after_ally_evasion(self):
        kamp, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('excel_r164', 1), ('excel_r165', 2)))
        board = self.arena([(kamp, (5, 5)), (ally, (8, 5)), (enemy, (10, 5))],
                           (enemy, kamp, ally))
        self.healthy((kamp, ally, enemy))
        kamp.current_mana, ally.current_mana, enemy.current_mana = 1, 0.5, 2
        ally.base_stats.speed = 6
        incoming = self.skill(enemy, 'remote_dragon_breath',
                              cells=[dict(x=x, y=y) for x in (8, 9) for y in (5, 6)])
        landing = Position(9, 4)
        board.perform_action(incoming)
        # Faster board initiative declares first. Speed-2 responses then resolve last-in first-out,
        # so Light Wall attaches before the earlier-declared Evasion moves this ally.
        self.assertEqual(board.pending_chain.current_unit_id(), ally.unit_id)
        evade = dict(type='chain_react', unit_id=ally.unit_id, action_code='evasion', **landing.to_dict())
        board.perform_action(evade)
        self.assertEqual(board.pending_chain.current_unit_id(), kamp.unit_id)
        self.play(board, self.wall(kamp, ally))
        grants = [message for message in board.logs if f'{ally.name} 获得了 1 层临时护盾' in message]
        self.outcome(ally_position=ally.position.to_dict(), ally_hp=ally.current_hp,
                     payer_mana=kamp.current_mana, evader_mana=ally.current_mana,
                     shield_grant=grants, shield_after=ally.total_shields(),
                     escaped_both_original_skill_and_aftershock=ally.position.distance_to(kamp.position) == 4)
        self.assertTrue(grants)
        self.assertEqual((ally.position, ally.current_hp, kamp.current_mana, ally.current_mana,
                          ally.total_shields()), (landing, 16, 0, 0, 0))

    def light_wall_requires_a_threatened_straight_in_range_affordable_target(self):
        control_results = {}
        for label, x, y, mana in (('off_line', 7, 6, 1), ('outside_range', 9, 5, 1),
                                  ('insufficient_mana', 8, 5, 0.5)):
            kamp, ally, enemy = (create_hero(code, side) for code, side in (
                ('excel_r207', 1), ('bard', 1), ('bard', 2)))
            board = self.arena([(kamp, (4, 5)), (ally, (x, y)), (enemy, (x, y - 1))], (enemy, kamp, ally))
            kamp.current_mana, ally.current_hp, ally.current_mana = mana, 0.25, 0
            enemy.current_mana, enemy.base_stats.attack = 0, 8
            self.assertEqual(board.unit_target_in_range_and_line(kamp, ally, 4), label == 'insufficient_mana')
            board.perform_action(self.strike(enemy, ally))
            offered = {option['action_code'] for option in board.reaction_snapshot_for(kamp)['actions']}
            self.assertNotIn('light_wall', offered)
            self.settle(board)
            self.assertNotIn(ally.unit_id, board.units)
            self.assertEqual(kamp.current_mana, mana)
            control_results[label] = dict(standard_option_offered=False, ally_destroyed=True, mana=mana)
        self.outcome(controls=control_results)

