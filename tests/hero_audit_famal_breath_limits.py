"""R163 near-breath range, board-edge geometry and owner-turn use quota."""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FamalBreathLimits(GreatGodChoices):
    def cropped_near_breath_resets_after_two_uses(self):
        actor = create_hero('excel_r163', 1)
        first, second, third, far = (create_hero('elite_soldier', 2) for _ in range(4))
        battle = core.Battle(width=12, height=10)
        for unit, x, y in ((actor, 0, 5), (first, 0, 4), (second, 0, 6), (third, 1, 5), (far, 3, 5)):
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([actor.unit_id, first.unit_id, second.unit_id, third.unit_id, far.unit_id])
        battle.start_battle()
        allocation = dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='4,4,4')
        battle.perform_action(allocation)
        self.assertEqual(actor.gain_mana(1), 1)

        breath = actor.get_skill('dragon_breath')
        edge = dict(type='skill', unit_id=actor.unit_id, skill_code=breath.code,
                    cells=[dict(x=0, y=y) for y in (3, 4)])
        south = dict(edge, cells=[dict(x=0, y=y) for y in (6, 7)])
        east = dict(edge, cells=[dict(x=x, y=y) for x in (1, 2) for y in (5, 6)])
        remote = dict(edge, cells=[dict(x=x, y=y) for x in (3, 4) for y in (4, 5)])
        with self.assertRaises(core.ActionError):
            battle.perform_action(remote)
        self.assertEqual((actor.current_mana, breath.uses_this_turn), (6, 0))

        far_hp, third_hp = far.current_hp, third.current_hp
        loss = battle.damage_rule.calculate_damage(actor.stat('attack'), first.stat('defense'))
        self.assertGreater(loss, 0)
        for use, (action, target) in enumerate(((edge, first), (south, second)), 1):
            hp_before = target.current_hp
            battle.perform_action(action)
            self.settle(battle)
            self.assertEqual((actor.current_mana, breath.uses_this_turn), (6 - 2 * use, use))
            self.assertAlmostEqual(target.current_hp, max(0, hp_before - loss))
        with self.assertRaises(core.ActionError):
            battle.perform_action(east)
        self.assertEqual((actor.current_mana, breath.uses_this_turn, third.current_hp, far.current_hp),
                         (2, 2, third_hp, far_hp))

        for incoming in (third, far, actor):
            battle.perform_action({'type': 'end_turn'})
            self.assertIs(battle.current_turn_unit(), incoming)
        self.assertIsNotNone(battle.pending_damage_choice)
        battle.perform_action(allocation)
        self.assertEqual(breath.uses_this_turn, 0)
        battle.perform_action(east)
        self.settle(battle)
        self.assertEqual((actor.current_mana, breath.uses_this_turn, far.current_hp), (0, 1, far_hp))
        self.assertAlmostEqual(third.current_hp, max(0, third_hp - loss))
        atomic_json(Path('outcome.json'), dict(remote=remote, edge=edge, loss=loss,
                                               mana_after=actor.current_mana, final_third_hp=third.current_hp))
