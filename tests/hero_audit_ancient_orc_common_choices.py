"""R201 ordinary Pierce and Harden on signed tactical comparisons."""

from hero_audit_ancient_orc_choices import AncientOrcChoices, Position
from wujiang.tactical.heroes.registry import create_hero


class AncientOrcCommonChoices(AncientOrcChoices):
    def pierce_finishes_both_enemies_without_harming_the_adjacent_ally(self):
        owner, near, far, ally, reserve = (create_hero(code, side) for code, side in (
            ('excel_r201', 1), ('bard', 2), ('bard', 2), ('bard', 1), ('bard', 2)))
        board = self.board([(owner, 4, 4), (near, 5, 4), (far, 6, 4), (ally, 5, 5), (reserve, 12, 8)],
                           (owner, near, far, ally, reserve))
        owner.current_mana = 1.5
        for target in (near, far, ally, reserve):
            target.current_mana, target.base_stats.defense = 0, 2
        near.current_hp = far.current_hp = 0.25
        ally.current_hp = ally.max_health = 9
        empty = self.skill(owner, 'ancient_orc_fenghuo', cells=[dict(x=x, y=y) for x in (2, 3) for y in (3, 4)])
        self.play(board, empty)
        self.assertFalse(owner.get_skill('ancient_orc_fenghuo').can_use(board, owner)[0])
        self.assertTrue(board.action_snapshot_for(owner)['can_move'])
        self.assertTrue(owner.get_skill('ancient_orc_growth').can_use(board, owner)[0])
        code = 'pierce'
        hand = self.skill(owner, code, cells=[near.position.to_dict(), far.position.to_dict()])
        bad = self.skill(owner, code, cells=[near.position.to_dict(), ally.position.to_dict()])
        self.assertIsNotNone(board.build_queued_action(self.attack(owner, near)))
        self.save_board(board, owner, '烽火已正式施放。正向两格能击破双敌，另一合法两格击破近敌并实际误伤友军，普攻只破近敌。')

        def finish(world, action, *, intended):
            source, friend = world.get_unit(owner.unit_id), world.get_unit(ally.unit_id)
            self.assert_cast(action, source, code)
            declaration = world.build_queued_action(action)
            second = far if intended else ally
            self.assertCountEqual(declaration.target_unit_ids, [near.unit_id, second.unit_id])
            self.play(world, action)
            self.assertNotIn(near.unit_id, world.units)
            self.assertEqual((source.current_mana, source.attacks_used, source.get_skill(code).uses_this_turn),
                             (0, 0, 1))
            return dict(targets=sorted(declaration.target_unit_ids), far_destroyed=far.unit_id not in world.units,
                        ally_hp=friend.current_hp, mana=source.current_mana)

        expected = finish(board, hand, intended=True)
        mistaken = finish(self.restore(), bad, intended=False)
        self.assertEqual((expected['far_destroyed'], expected['ally_hp'],
                          mistaken['far_destroyed'], mistaken['ally_hp']), (True, 9, False, 8))
        ordinary = self.restore()
        ordinary_hit = self.attack(ordinary.get_unit(owner.unit_id), ordinary.get_unit(near.unit_id))
        self.play(ordinary, ordinary_hit)
        self.assertNotIn(near.unit_id, ordinary.units)
        self.assertEqual(ordinary.get_unit(far.unit_id).current_hp, 0.25)
        trial = self.restore()
        command = self.choice(trial)
        self.evidence(manual=hand, manual_result=expected, friendly_fire=bad, friendly_fire_result=mistaken,
                      ordinary=ordinary_hit, standard=command)
        actual = finish(trial, command, intended=True)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, friendly_fire=bad, friendly_fire_result=mistaken,
                      ordinary=ordinary_hit, standard=command, standard_result=actual)

    def harden_outlasts_four_attacks_when_one_knockback_cannot(self):
        owner = create_hero('excel_r201', 1)
        enemies = [create_hero('bard', 2) for _ in range(4)]
        positions = (Position(0, 5), Position(10, 5), Position(5, 0), Position(5, 10))
        board = self.board([(owner, 5, 5), *((unit, cell.x, cell.y) for unit, cell in zip(enemies, positions))],
                           (owner, *enemies))
        self.play(board, self.skill(owner, 'ancient_orc_growth'))
        owner.current_mana = 1.5
        spent = self.skill(owner, 'chain_pull', cells=[dict(x=n, y=n) for n in range(6, 11)])
        self.play(board, spent)
        owner.current_hp, owner.cannot_move = 0.75, True
        for enemy in enemies:
            enemy.current_mana, enemy.base_stats.attack, enemy.base_stats.attack_range = 0, 4, 5
        self.assertEqual((owner.current_mana, owner.stat('defense')), (1, 5))
        self.assertTrue(all(board.unit_target_in_range_and_line(enemy, owner, enemy.targeting_range())
                            for enemy in enemies))
        self.assertFalse(owner.get_skill('chain_pull').can_use(board, owner)[0])
        self.assertFalse(owner.get_skill('ancient_orc_growth').can_use(board, owner)[0])
        code = 'harden'
        hand = self.skill(owner, code)
        self.save_board(board, owner, '膨胀和锁链已正式使用，原守5，余0.75血和1魔。四名敌人依次从五格外普攻，单次震开盾来不及挡完。')

        def finish(world, command, *, one_shield=False):
            source = world.get_unit(owner.unit_id)
            if command is not None:
                self.assert_cast(command, source, code)
                self.play(world, command)
                self.assertEqual((source.current_mana, source.stat('defense'), source.get_status('变硬').duration),
                                 (0, 6, 2))
            health = []
            actions = []
            for index, original in enumerate(enemies):
                enemy = world.get_unit(original.unit_id)
                self.advance(world, enemy)
                attack = self.attack(enemy, source)
                actions.append(attack)
                if index == 0 and one_shield:
                    world.perform_action(attack)
                    options = world.reaction_snapshot_for(source)['actions']
                    self.assertIn('knockback', {option['action_code'] for option in options})
                    reply = dict(type='chain_react', unit_id=source.unit_id, action_code='knockback')
                    self.play(world, reply)
                    actions.append(reply)
                    self.assertEqual((source.current_mana, source.total_shields()), (0, 0))
                else:
                    self.play(world, attack)
                health.append(source.current_hp)
            if source.alive:
                self.advance(world, source)
                self.assertEqual((source.stat('defense'), source.get_status('变硬').duration), (6, 1))
                self.advance(world, source)
                self.assertEqual((source.stat('defense'), source.get_status('变硬')), (5, None))
            return dict(health=health, survived=source.alive, actions=actions)

        expected = finish(board, hand)
        lower = finish(self.restore(), None, one_shield=True)
        self.assertEqual((expected['health'], expected['survived']), ([0.625, 0.5, 0.375, 0.25], True))
        self.assertEqual((lower['health'], lower['survived']), ([0.75, 0.5, 0.25, 0], False))
        trial = self.restore()
        command = self.choice(trial)
        self.evidence(manual=hand, manual_result=expected, one_reaction=lower, standard=command)
        actual = finish(trial, command)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, one_reaction=lower,
                      standard=command, standard_result=actual)
