"""R216's allied travel renews per personal turn and depends on a live donor."""

from hero_audit_frost_dragon_edges import FrostDragonEdges
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class FrostDragonTravelLifecycle(FrostDragonEdges):
    def travel_reopens_next_personal_turn_and_is_removed_when_the_donor_dies(self):
        hunter = create_hero('bard', 2)
        donor = create_hero('excel_r061', 1)
        battle, dragon = self.board((hunter, (8, 1)), (donor, (8, 4)))
        code = 'companion_travel'
        skill = dragon.get_skill(code)

        def travel(x, y):
            return self.skill(dragon, code, target_unit_id=donor.unit_id, dest_x=x, dest_y=y)

        self.play(battle, travel(9, 4))
        self.assertEqual((dragon.position, skill.uses_this_turn), (Position(9, 4), 1))
        with self.assertRaises(ActionError):
            battle.perform_action(travel(8, 5))
        self.advance(battle, dragon)
        self.assertEqual(skill.uses_this_turn, 0)
        self.play(battle, travel(8, 5))
        self.assertEqual((dragon.position, skill.uses_this_turn, dragon.current_mana), (Position(8, 5), 1, 0))
        first_two_landings = [Position(9, 4).to_dict(), dragon.position.to_dict()]

        self.advance(battle, hunter)
        hunter.base_stats.attack = 12
        hunter.base_stats.attack_range = 3
        donor.current_hp = 0.25
        blow = dict(type='attack', unit_id=hunter.unit_id, target_unit_id=donor.unit_id, x=8, y=4)
        self.play(battle, blow)
        self.assertNotIn(donor.unit_id, battle.units)
        self.assertEqual(skill.choices(battle, dragon), {})
        self.play(battle, dict(type='end_turn'))
        self.assertNotIn(code, dragon.skill_map())
        self.evidence(real_landing_once_per_personal_turn=first_two_landings, enemy_finishing_attack=blow,
                      donor_defeated=True, no_destinations_at_defeat=True, grant_removed_at_turn_end=True)
