"""A real Hormone opportunity that opens Pierce rather than ordinary attack."""

from hero_audit_proud_ogre_choices import Position, ProudOgreChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class OgreHormoneSkillWindow(ProudOgreChoices):
    def hormone_opens_a_paid_pierce_without_opening_a_basic_attack(self):
        owner, target = create_hero('excel_r199', 1), create_hero('bard', 2)
        board = self.board([(owner, 1, 4), (target, 10, 6)], (owner, target))
        owner.current_mana = 5
        target.current_hp, target.current_mana, target.base_stats.defense = 0.125, 0, 1
        chain = self.skill(owner, 'chain_pull', cells=[Position(1 + x, 4).to_dict() for x in range(1, 6)])
        self.play(board, chain)
        self.play(board, self.skill(owner, 'fly_leap', x=4, y=4))
        self.assertEqual((owner.current_mana, owner.position, owner.normal_move_actions_used),
                         (3.5, Position(4, 4), 0))
        self.assertTrue(all(owner.get_skill(code).uses_this_turn == 1 for code in ('chain_pull', 'fly_leap')))
        landing = Position(8, 6)
        across = self.move(owner, landing)
        hormone = self.skill(owner, 'ogre_hormone')
        self.assertEqual((board.distance_between_units(owner, target), owner.targeting_range(),
                          owner.normal_move_distance()), (6, 1, 3))
        self.assertTrue(all(cell.distance_to(target.position) > 2 for cell in
                            board.reachable_positions(owner, max_distance=3, use_movement_cost=True)))
        with self.assertRaises(core.ActionError):
            board.perform_action(across)
        self.save_board(board, owner, '真实用过锁链和飞跃，剩3.5魔。原速3走后仍无法命中。激素后范1普攻仍不够，走四格可用两格穿刺。')

        def finish(world, selected, *, standard):
            source, enemy = world.get_unit(owner.unit_id), world.get_unit(target.unit_id)
            self.assert_cast(selected, source, 'ogre_hormone')
            self.play(world, selected)
            self.assertEqual((source.stat('speed'), source.current_mana), (4, 2))
            move = self.chosen(world) if standard else across
            self.assertEqual((move.get('type'), move.get('unit_id')), ('move', source.unit_id))
            self.play(world, move)
            self.assertEqual(world.distance_between_units(source, enemy), 2)
            self.assertFalse(world.unit_target_in_range_and_line(source, enemy, source.targeting_range()))
            pattern = next(cells for cells in source.get_skill('pierce').patterns(world, source)
                           if enemy.position in cells)
            strike = (self.chosen(world) if standard else
                      self.skill(source, 'pierce', cells=[cell.to_dict() for cell in pattern]))
            self.assert_cast(strike, source, 'pierce')
            self.assertIn(enemy.unit_id, world.build_queued_action(strike).target_unit_ids)
            self.play(world, strike)
            self.assertNotIn(enemy.unit_id, world.units)
            self.assertEqual((source.attacks_used, source.get_skill('pierce').uses_this_turn), (0, 1))
            return dict(hormone=selected, move=move, strike=strike, enemy_defeated=enemy.unit_id)

        expected = finish(board, hormone, standard=False)
        trial = self.restore()
        selected = self.chosen(trial)
        self.evidence(manual=expected, standard_first=selected)
        actual = finish(trial, selected, standard=True)
        self.assertEqual(actual['enemy_defeated'], expected['enemy_defeated'])
        self.evidence(manual=expected, standard=actual)
