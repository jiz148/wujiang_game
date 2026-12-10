"""R199 holds a legal Call that would remove an ally's current attack."""

from hero_audit_proud_ogre_choices import ProudOgreChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class ProudOgreCallHold(ProudOgreChoices):
    def call_is_legal_but_removes_a_real_allied_attack(self):
        owner, relay, foe = (create_hero(code, side) for code, side in
                             (("excel_r199", 1), ("bard", 1), ("bard", 2)))
        origin, called, closest = core.Position(8, 4), core.Position(5, 4), core.Position(6, 4)
        board = self.board([(owner, 4, 4), (relay, origin.x, origin.y), (foe, 9, 4)],
                           (owner, relay, foe))
        owner.cannot_move = owner.cannot_attack = True
        owner.current_mana = relay.current_mana = foe.current_mana = 0
        relay.base_stats.speed, relay.base_stats.attack_range, relay.base_stats.attack = 1, 1, 4
        foe.current_hp, foe.base_stats.defense = 0.125, 2
        ability = owner.get_skill("ogre_call")
        for skill in owner.skills:
            if skill is not ability:
                skill.cooldown_remaining = 1
        hand = self.skill(owner, "ogre_call", option_code="defense", target_unit_id=relay.unit_id)
        self.assertEqual(len(board.all_units()), 30)
        self.assertTrue(ability.can_use(board, owner, hand)[0])
        self.assertTrue(board.unit_target_in_range_and_line(relay, foe, relay.targeting_range()))
        self.save_board(board, owner, "合法召集会把已有致命普攻的队友从敌人身边拉开，最前落点下一轮也打不到敌人")

        def actors(world):
            return [world.get_unit(unit.unit_id) for unit in (owner, relay, foe)]

        def hold(world, action):
            source, helper, enemy = actors(world)
            self.assertEqual(action, {"type": "end_turn"})
            self.play(world, action)
            self.assertIs(world.current_turn_unit(), helper)
            self.assertEqual((source.stat("defense"), source.get_skill("ogre_call").uses_this_battle,
                              helper.position), (4, 0, origin))
            self.play(world, self.attack(helper, enemy))
            self.assertNotIn(enemy.unit_id, world.units)
            return dict(defense=source.stat("defense"), ally=helper.position.to_dict(),
                        enemy_defeated=enemy.unit_id not in world.units)

        board.perform_action(hand)
        while board.pending_chain is not None and board.pending_damage_choice is None:
            board.perform_action({"type": "chain_skip"})
        source, helper, enemy = actors(board)
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt["kind"], source.stat("defense"), helper.position),
                         ("required_placement", 4, origin))
        landing = f"{called.x},{called.y}"
        self.assertIn(landing, prompt["options"])
        self.assertTrue(all(core.Position(*(int(piece) for piece in option.split(","))).distance_to(enemy.position) > 2
                            for option in prompt["options"]))
        self.play(board, dict(type="damage_choice", unit_id=source.unit_id, target_unit_id=landing))
        self.assertEqual((source.stat("defense"), helper.position), (3, called))
        self.advance(board, helper)
        self.play(board, self.move(helper, closest))
        self.assertEqual(helper.position, closest)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.attack(helper, enemy))
        self.assertEqual(enemy.current_hp, 0.125)
        manual_cast = dict(declaration=hand, landing=landing, defense=source.stat("defense"),
                           ally=helper.position.to_dict(), enemy_defeated=False)

        expected = hold(self.restore(), {"type": "end_turn"})
        trial = self.restore()
        chosen = self.chosen(trial)
        self.evidence(manual_cast=manual_cast, manual_hold=expected, standard_choice=chosen)
        actual = hold(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual_cast=manual_cast, manual_hold=expected, standard_choice=chosen, standard_result=actual)

