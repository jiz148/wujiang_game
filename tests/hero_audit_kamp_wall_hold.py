"""R207 defensive Light Wall when the retaliation effect would kill an ally."""

from hero_audit_kamp_common import KampCommon, create_hero
from wujiang.tactical.rooms import ai


class KampWallHold(KampCommon):
    def standard_holds_light_wall_if_its_aftershock_kills_a_bystander(self):
        owner = create_hero('excel_r207', 1)
        defender, fragile, enemy = [create_hero('bard', side) for side in (1, 1, 2)]
        board = self.board([(owner, 4, 5), (defender, 8, 5), (fragile, 4, 8), (enemy, 8, 4)],
                           (enemy, owner, defender, fragile))
        owner.current_mana = 4
        defender.current_hp = defender.max_health = fragile.max_health = 8
        defender.current_mana = fragile.current_mana = enemy.current_mana = 0
        fragile.current_hp = 0.5
        enemy.base_stats.attack = 5
        incoming = self.strike(enemy, defender)
        hand = {'type': 'chain_skip'}
        wall = self.light_wall(owner, defender)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.save_board(board, owner, '正常挨一击可存活。四格光墙虽挡住伤害，但自身余波会击破三格边沿残血友军。')

        def outcome(world):
            source, target = world.get_unit(owner.unit_id), world.get_unit(defender.unit_id)
            return dict(defender_hp=target.current_hp, bystander_survived=fragile.unit_id in world.units,
                        caster_mana=source.current_mana)

        paid_world = self.restore()
        self.play(paid_world, wall)
        paid = outcome(paid_world)
        self.assertEqual(paid, dict(defender_hp=8, bystander_survived=False, caster_mana=3))

        self.play(board, hand)
        expected = outcome(board)
        self.assertTrue(expected['bystander_survived'])
        self.assertEqual(expected['caster_mana'], 4)
        self.assertGreater(expected['defender_hp'], 0)
        self.assertLess(expected['defender_hp'], 8)
        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        choices = trial.reaction_snapshot_for(source)['actions']
        chosen = ai.choose_chain_reaction(trial, source, choices, 'standard')
        self.play(trial, chosen or hand)
        actual = outcome(trial)
        self.evidence(manual=hand, manual_result=expected, paid=wall, paid_result=paid,
                      standard=chosen, standard_result=actual)
        self.assertEqual(actual, expected)
