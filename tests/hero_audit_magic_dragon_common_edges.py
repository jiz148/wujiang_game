"""R205 Light Wall and Fly Leap boundaries through actual declarations."""

from hero_audit_magic_dragon_common import MagicDragonCommon
from hero_audit_magic_dragon_choices import Position, create_hero
from wujiang.tactical.engine import core


class MagicDragonCommonEdges(MagicDragonCommon):
    def light_wall_self_speed_geometry_and_real_unspent_shield_expiry(self):
        owner, enemy = create_hero('excel_r205', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (enemy, 6, 5)], (enemy, owner))
        owner.current_mana, owner.current_hp, enemy.base_stats.attack = 1, 0.25, 8
        enemy.current_mana = 0
        incoming = self.strike(enemy, owner)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.queued_action.speed, 1)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        options = board.pending_chain.options_by_unit[owner.unit_id]
        wall = next(option for option in options if option.action_code == 'light_wall')
        self.assertEqual((wall.chain_speed, owner.get_skill('light_wall').chain_speed), (2, 2))
        self.save_board(board, owner, '魔星真实以速度2响应速度1普攻，可给自己1层盾；另对照射线、范、资源和同连锁失效。')
        self.play(board, self.wall(owner, owner))
        self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields()), (0.25, 0, 0))

        blocked = {}
        for name, x, y, mana in (('off_line', 7, 6, 1), ('outside_range', 9, 5, 1),
                                  ('insufficient_mana', 8, 5, 0.5)):
            source, ally, foe = (create_hero(code, side) for code, side in
                                 (('excel_r205', 1), ('bard', 1), ('bard', 2)))
            trial = self.board([(source, 4, 5), (ally, x, y), (foe, x, y - 1)], (foe, source, ally))
            source.current_mana, ally.current_hp, ally.current_mana = mana, 0.25, 0
            foe.current_mana, foe.base_stats.attack = 0, 8
            self.assertEqual(trial.unit_target_in_range_and_line(source, ally, 4), name == 'insufficient_mana')
            trial.perform_action(self.strike(foe, ally))
            reactions = trial.reaction_snapshot_for(source)['actions']
            self.assertNotIn('light_wall', {action['action_code'] for action in reactions})
            self.settle(trial)
            self.assertNotIn(ally.unit_id, trial.units)
            self.assertEqual(source.current_mana, mana)
            blocked[name] = dict(protected_target_defeated=True, no_mana_spent=True)

        source, ally, foe = (create_hero(code, side) for code, side in
                             (('excel_r205', 1), ('excel_r164', 1), ('excel_r165', 2)))
        trial = self.board([(source, 5, 5), (ally, 7, 5), (foe, 10, 5)], (foe, source, ally))
        source.current_mana, ally.current_mana, ally.current_hp = 1, 1, 0.25
        foe.current_mana, foe.base_stats.attack, foe.base_stats.attack_range = 2, 8, 4
        breath = self.skill(foe, 'remote_dragon_breath',
                            cells=[dict(x=x, y=y) for x in (7, 8) for y in (5, 6)])
        self.assertTrue(trial.unit_target_in_range_and_line(source, ally, 4))
        trial.perform_action(breath)
        shield = self.wall(source, ally)
        evade = dict(type='chain_react', unit_id=ally.unit_id, action_code='evasion', x=6, y=5)
        responses = {source.unit_id: shield, ally.unit_id: evade}
        turn = trial.turn_number
        log_start = len(trial.logs)
        while responses:
            self.assertIsNotNone(trial.pending_chain)
            reactor = trial.pending_chain.current_unit_id()
            self.assertIn(reactor, responses)
            trial.perform_action(responses.pop(reactor))
        self.settle(trial)
        self.assertTrue(any(f'{ally.name} 获得了 1 层临时护盾' in line for line in trial.logs[log_start:]))
        self.assertEqual((ally.position, ally.current_hp, ally.total_shields(), source.current_mana, trial.turn_number),
                         (Position(6, 5), 0.25, 0, 0, turn))
        self.play(trial, self.strike(foe, ally))
        self.assertNotIn(ally.unit_id, trial.units)
        self.assertEqual(trial.turn_number, turn)
        self.evidence(self_saved=True, response_speed=2, original_speed=1, invalid_targets=blocked,
                      paid_ally_shield_was_unused=True, next_attack_same_turn_not_blocked=True)

    def fly_leap_checks_exact_distance_occupied_landing_and_native_turn_limit(self):
        owner = create_hero('excel_r205', 1)
        crossing, occupied, foe = (create_hero('bard', side) for side in (1, 1, 2))
        board = self.board([(owner, 4, 5), (crossing, 5, 5), (occupied, 4, 8), (foe, 11, 5)],
                           (owner, foe, crossing, occupied))
        owner.current_mana = 2
        for unit in (crossing, occupied, foe):
            unit.current_mana = 0
        board.blocked_cells.update((x, y) for x in range(2, 11) for y in (4, 6))
        # The south route to the occupied square must be otherwise legal;
        # allow its crossing cell while preserving the east movement choke.
        board.blocked_cells.remove((4, 6))
        code = 'fly_leap'
        skill = owner.get_skill(code)
        forward, back = (self.skill(owner, code, x=x, y=5) for x in (7, 4))
        illegal = {'two_cells': self.skill(owner, code, x=6, y=5),
                   'four_cells': self.skill(owner, code, x=8, y=5),
                   'occupied_landing': self.skill(owner, code, x=4, y=8)}
        offered = skill.preview(board, owner)['cells']
        self.assertIn(dict(x=7, y=5), offered)
        for attempted in illegal.values():
            self.assertNotIn(dict(x=attempted['x'], y=attempted['y']), offered)
            with self.assertRaises(core.ActionError):
                board.perform_action(attempted)
            self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn), (Position(4, 5), 2, 0))
        self.save_board(board, owner, '飞跃必须恰三格，跨过友军但不能落在占用格，同轮即使有1魔也不能再次支付。')
        self.play(board, forward)
        self.assertEqual((owner.position, crossing.position, owner.current_mana, skill.uses_this_turn,
                          owner.normal_move_actions_used), (Position(7, 5), Position(5, 5), 1, 1, 0))
        with self.assertRaises(core.ActionError):
            board.perform_action(back)
        self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn), (Position(7, 5), 1, 1))
        self.advance(board, owner)
        self.assertEqual((owner.current_mana, skill.uses_this_turn), (1, 0))
        self.play(board, back)
        self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn), (Position(4, 5), 0, 1))
        self.evidence(rejected=sorted(illegal), exact_three_directions=[forward, back],
                      crossed_ally=crossing.unit_id, paid_once_each_turn=True, replay_same_turn_rejected=True)
