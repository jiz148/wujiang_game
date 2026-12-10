"""Real R199 Call rescue separates a tempting near landing from the safe rear."""

from hero_audit_proud_ogre_choices import ProudOgreChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai


class ProudOgreCallRescue(ProudOgreChoices):
    def call_favors_the_only_landing_that_survives_a_real_enemy_attack(self):
        owner, relay, enemy = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 1), ('bard', 2)))
        origin, front, rear, enemy_step = (core.Position(*coords) for coords in (
            (7, 4), (5, 4), (3, 4), (6, 4)))
        board = self.board([(owner, 4, 4), (relay, 7, 4), (enemy, 8, 4)],
                           (owner, enemy, relay))
        owner.cannot_move = owner.cannot_attack = True
        owner.current_mana = relay.current_mana = enemy.current_mana = 0
        relay.current_hp = 0.25
        enemy.base_stats.attack, enemy.base_stats.speed, enemy.base_stats.attack_range = 10, 2, 1
        board.blocked_cells.update((x, y) for x in (3, 4, 5) for y in (3, 5))
        call = owner.get_skill('ogre_call')
        for skill in owner.skills:
            if skill is not call:
                skill.cooldown_remaining = 1
        self.assertTrue(board.unit_target_in_range_and_line(enemy, relay, enemy.targeting_range()))
        self.assertEqual(len(board.all_units()), 30)
        hand = self.skill(owner, call.code, option_code='mana', target_unit_id=relay.unit_id)
        self.assertTrue(call.can_use(board, owner, hand)[0])
        self.save_board(board, owner, '敌方下一轮，本来可直接击破残血队友；召集前格仍被走打，后格超出敌走打范围。')

        def follow_enemy_turn(world, *, called):
            threat, defender = (world.get_unit(unit.unit_id) for unit in (enemy, relay))
            self.advance(world, threat)
            if called:
                self.play(world, self.move(threat, enemy_step))
            strike = self.attack(threat, defender)
            if defender.position == rear:
                with self.assertRaises(core.ActionError):
                    world.perform_action(strike)
                self.advance(world, defender)
                self.assertEqual((defender.position, defender.current_hp), (rear, 0.25))
            else:
                self.play(world, strike)
                self.assertNotIn(defender.unit_id, world.units)
            return dict(foe_position=threat.position.to_dict(), defense_attempt=strike,
                        alive=defender.unit_id in world.units)

        def cast(world, action, *, fixed_landing=None):
            source, helper = (world.get_unit(unit.unit_id) for unit in (owner, relay))
            self.assert_cast(action, source, call.code)
            self.assertEqual(action.get('target_unit_id'), helper.unit_id)
            world.perform_action(action)
            while world.pending_chain is not None and world.pending_damage_choice is None:
                world.perform_action({'type': 'chain_skip'})
            prompt = world.pending_damage_choice
            self.assertEqual((prompt['kind'], helper.position), ('required_placement', origin))
            self.assertCountEqual(prompt['options'], ['3,4', '5,4'])
            placement = (ai.choose_damage_choice_action(world) if fixed_landing is None
                         else dict(type='damage_choice', unit_id=source.unit_id, target_unit_id=fixed_landing))
            self.play(world, placement)
            landed = helper.position.to_dict()
            return dict(declaration=action, placement=placement, landed=landed,
                        **follow_enemy_turn(world, called=True))

        skipped = follow_enemy_turn(self.restore(), called=False)
        exposed = cast(self.restore(), hand, fixed_landing='5,4')
        rescued = cast(board, hand, fixed_landing='3,4')
        self.assertEqual((skipped['alive'], exposed['alive'], rescued['alive']), (False, False, True))
        self.assertEqual((exposed['landed'], rescued['landed']), (front.to_dict(), rear.to_dict()))

        trial = self.restore()
        picked = self.chosen(trial)
        self.evidence(no_call=skipped, exposed_call=exposed, safe_call=rescued, standard_choice=picked)
        actual = cast(trial, picked)
        self.evidence(no_call=skipped, exposed_call=exposed, safe_call=rescued,
                      standard_choice=picked, standard_result=actual)
        self.assertTrue(actual['alive'])
        self.assertEqual(actual['landed'], rear.to_dict())
