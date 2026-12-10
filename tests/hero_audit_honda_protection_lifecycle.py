"""R212 after release: exact recipient, reaction cadence, and expiration of Protection."""

from hero_audit_honda_choices import core, create_hero
from hero_audit_honda_released_ai import HondaReleasedAI


class HondaProtectionLifecycle(HondaReleasedAI):
    def protection_field(self):
        owner, first, second, ally = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.board([(owner, 5, 5), (first, 9, 5), (second, 5, 9), (ally, 7, 5)],
                           (owner, first, second, ally))
        self.release(board, owner, hp=0.25)
        first.base_attack_actions_per_turn = 3
        for attacker in (first, second):
            attacker.current_mana, attacker.base_stats.attack = 0, 8
        ally.current_mana, ally.current_hp = 0, 0.25
        self.advance(board, first)
        return board, owner, first, second, ally

    def opening_protection(self, world, source):
        window = world.pending_chain
        self.assertIsNotNone(window)
        self.assertEqual((window.current_unit_id(), window.queued_action.speed), (source.unit_id, 1))
        available = window.options_by_unit[source.unit_id]
        self.assertEqual([(option.action_code, option.chain_speed) for option in available], [('protection', 2)])
        self.assertEqual(window.queued_action.target_unit_ids, [source.unit_id])

    def released_protection_stops_two_attacks_and_reopens_only_on_new_enemy_turn(self):
        board, owner, first, second, ally = self.protection_field()
        incoming = self.strike(first, owner)
        reply = dict(type='chain_react', unit_id=owner.unit_id, action_code='protection',
                     target_unit_ids=[owner.unit_id])
        board.perform_action(incoming)
        self.opening_protection(board, owner)
        self.assertEqual(len(board.all_units()), 30)
        self.save_board(board, owner, '真实限制解除后，速度2保护只保本多本人。前三击来自同一敌人，第四击换另一敌人的回合，最后留下的护盾到敌方轮末失效。')

        def survive_twice(world):
            source, shooter = [world.get_unit(unit.unit_id) for unit in (owner, first)]
            forged = {**reply, 'target_unit_ids': [ally.unit_id]}
            with self.assertRaises(core.ActionError):
                world.perform_action(forged)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 5, 0))
            self.play(world, reply)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 4, 1))
            self.play(world, incoming)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields(),
                              source.get_skill('protection').uses_this_turn, shooter.attacks_used), (0.25, 4, 0, 1, 2))
            return source

        fatal = self.restore()
        doomed = survive_twice(fatal)
        self.assertGreaterEqual(doomed.current_mana, doomed.get_skill('protection').mana_cost)
        declared = fatal.build_queued_action(incoming)
        self.assertEqual(declared.target_unit_ids, [doomed.unit_id])
        third_options = [option.action_code for option in fatal.available_reaction_options(doomed, declared)]
        self.assertNotIn('protection', third_options)
        self.play(fatal, incoming)
        self.assertNotIn(owner.unit_id, fatal.units)
        self.assertEqual(fatal.get_unit(first.unit_id).attacks_used, 3)
        self.assertEqual(doomed.current_mana, 4)

        source = survive_twice(board)
        self.play(board, dict(type='end_turn'))
        self.assertIs(board.current_turn_unit(), second)
        board.perform_action(self.strike(second, source))
        self.opening_protection(board, source)
        self.play(board, reply)
        self.assertEqual((source.current_hp, source.current_mana, source.total_shields(),
                          source.get_skill('protection').uses_this_turn), (0.25, 3, 1, 1))
        self.play(board, dict(type='end_turn'))
        self.assertIs(board.current_turn_unit(), ally)
        self.assertEqual((source.current_hp, source.current_mana, source.total_shields(), source.protection_shields),
                         (0.25, 3, 0, 0))

        foil, payer, shooter, _, victim = self.protection_field()
        ally_only = self.strike(shooter, victim)
        declared_ally = foil.build_queued_action(ally_only)
        self.assertEqual(declared_ally.target_unit_ids, [victim.unit_id])
        self.assertNotIn('protection', [option.action_code for option in foil.available_reaction_options(payer, declared_ally)])
        self.play(foil, ally_only)
        self.assertNotIn(victim.unit_id, foil.units)
        self.assertEqual((payer.current_hp, payer.current_mana, payer.total_shields()), (0.25, 5, 0))
        self.evidence(actual_units=30, protection_speed=2, actual_incoming_speed=1, payer_is_self=True,
                      forged_ally_denied_without_payment=True, ally_only_incoming_cannot_open_protection=True,
                      actual_hits_survived_for_first_mana=2, first_payment=1, third_options=third_options,
                      mana_available_at_third_hit=4, actual_third_hit_killed=True,
                      different_enemy_payment=1, unused_layer_before_turn_end=1, unused_layer_after_turn_end=0)
