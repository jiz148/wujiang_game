"""R202 formal two-shield-source boundary after a spent Judgment."""

from hero_audit_star_robin_choices import Position, StarRobinChoices, create_hero


class StarRobinShieldSource(StarRobinChoices):
    def protection_reopens_in_another_enemy_turn_in_the_same_round(self):
        robin, first, later = (create_hero('excel_r202', 1), create_hero('bard', 2), create_hero('bard', 2))
        board = self.board([(robin, 6, 5), (first, 3, 5), (later, 6, 2)], (first, later, robin))
        robin.current_hp, robin.current_mana = 2, 2
        first.base_attack_actions_per_turn = 2
        for enemy in (first, later):
            enemy.base_stats.attack, enemy.current_mana = 8, 0
        guard = self.guard(robin)
        first_hit = self.strike(first, robin)
        later_hit = self.strike(later, robin)
        round_number = board.round_number
        first_turn = board.turn_number
        board.perform_action(first_hit)
        self.assertEqual(board.pending_chain.current_unit_id(), robin.unit_id)
        self.play(board, guard)
        self.assertEqual((robin.current_hp, robin.current_mana, robin.protection_shields), (2, 1, 1))
        board.perform_action(first_hit)
        self.assertIsNone(board.pending_chain)
        self.assertEqual((robin.current_hp, robin.current_mana, robin.protection_shields), (2, 1, 0))
        self.advance(board, later)
        self.assertEqual(board.round_number, round_number)
        self.assertNotEqual(board.turn_number, first_turn)
        board.perform_action(later_hit)
        self.assertEqual(board.pending_chain.current_unit_id(), robin.unit_id)
        self.play(board, guard)
        self.assertEqual((robin.current_hp, robin.current_mana, robin.protection_shields), (2, 0, 1))
        self.evidence(round=round_number, first_turn=first_turn, later_turn=board.turn_number,
                      first_enemy_attacks=first.attacks_used, shared_round=True, paid_each_turn=1)

    def only_protection_layers_that_stop_damage_restore_judgment(self):
        robin = create_hero('excel_r202', 1)
        wall_user = create_hero('excel_r165', 1)
        enemy = create_hero('bard', 2)
        board = self.board([(robin, 5, 5), (wall_user, 3, 5), (enemy, 8, 5)],
                           (robin, enemy, wall_user))
        enemy.current_hp = enemy.max_health = 4
        enemy.base_stats.defense = 4
        enemy.base_stats.attack = 8
        enemy.base_attack_actions_per_turn = 2
        enemy.current_mana = 0
        judgment = self.star(robin, Position(6, 5))
        self.play(board, judgment)
        self.assertEqual((enemy.current_hp, robin.get_skill('star_judgement').uses_this_battle), (3.25, 1))

        self.advance(board, enemy)
        robin.current_hp, robin.current_mana = 0.25, 1
        wall_user.current_mana = 1
        wall_user.base_stats.speed = 3
        incoming = self.strike(enemy, robin)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), robin.unit_id)
        self.save_board(board, robin, '同一真实攻击中正式施放保护与光墙，先耗光墙护盾，再耗真正保护。')
        guard = self.guard(robin)
        wall = dict(type='chain_react', unit_id=wall_user.unit_id, action_code='light_wall',
                    target_unit_ids=[robin.unit_id])

        def state(source):
            return dict(hp=source.current_hp, temporary=source.temporary_shields,
                        protection=source.protection_shields, total=source.total_shields(),
                        spent=source.get_skill('star_judgement').uses_this_battle)

        control = self.restore()
        self.play(control, guard)
        protection_alone = state(control.get_unit(robin.unit_id))
        self.assertEqual(protection_alone, dict(hp=0.25, temporary=0, protection=1, total=1, spent=0))

        board.perform_action(guard)
        self.assertEqual(board.pending_chain.current_unit_id(), wall_user.unit_id)
        self.play(board, wall)
        first_hit = state(robin)
        self.assertEqual((robin.current_mana, wall_user.current_mana, enemy.attacks_used), (0, 0, 1))
        self.evidence(incoming=incoming, choices=[guard, wall], protection_only=protection_alone, first_hit=first_hit)
        self.assertEqual(first_hit, dict(hp=0.25, temporary=0, protection=2, total=2, spent=1))

        self.play(board, incoming)
        second_hit = state(robin)
        self.assertEqual(enemy.attacks_used, 2)
        self.assertEqual(second_hit, dict(hp=0.25, temporary=0, protection=1, total=1, spent=0))
        self.advance(board, robin)
        self.assertEqual(robin.total_shields(), 0)
        before_recast = enemy.current_hp
        self.play(board, judgment)
        self.assertEqual(before_recast - enemy.current_hp, 0.75)
        self.evidence(incoming=incoming, choices=[guard, wall], protection_only=protection_alone, first_hit=first_hit,
                      second_hit=second_hit, second_judgment_enemy_hp=enemy.current_hp)
