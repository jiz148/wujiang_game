"""Observe Yokai's delayed move through ordinary turn advancement."""
from pathlib import Path

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class YokaiMove(Factory):
    def three_owner_turns(self):
        battle = core.Battle(width=10, height=10)
        actor = create_hero('excel_r084', 1)
        enemy = create_hero('excel_r031', 2)
        origin, target_cell = core.Position(3, 3), core.Position(4, 3)
        battle.add_unit(actor, origin)
        battle.add_unit(enemy, target_cell)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_battle()

        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='yokai_move',
                                   target_unit_id=enemy.unit_id))
        self.settle(battle)
        self.assertEqual(actor.get_status('秘术。移预告').turn_starts, 0)
        observations = []
        for own_turn in (1, 2, 3):
            battle.perform_action(dict(type='end_turn'))
            self.assertEqual(battle.active_turn_unit_id, enemy.unit_id)
            self.assertEqual(actor.get_status('秘术。移预告').turn_starts, own_turn - 1)
            self.assertIsNone(battle.pending_damage_choice)
            battle.perform_action(dict(type='end_turn'))
            prompt = battle.pending_damage_choice
            self.assertEqual(actor.position, origin)
            if own_turn < 3:
                self.assertIsNone(prompt)
                self.assertEqual(actor.get_status('秘术。移预告').turn_starts, own_turn)
                self.assertFalse(actor.get_skill('yokai_move').can_use(
                    battle, actor, dict(target_unit_id=enemy.unit_id))[0])
            observations.append(dict(own_turn=own_turn, position=actor.position.to_dict(),
                                     placement_prompt=bool(prompt)))

        self.assertIsNotNone(prompt)
        self.assertEqual(prompt['kind'], 'required_placement')
        self.assertEqual(prompt['unit_id'], actor.unit_id)
        landing = core.Position(4, 4)
        choice = f'{landing.x},{landing.y}'
        self.assertIn(choice, prompt['options'])
        battle.perform_action(dict(type='damage_choice', unit_id=actor.unit_id,
                                   target_unit_id=choice))
        self.assertEqual(battle.active_turn_unit_id, actor.unit_id)
        self.assertEqual(actor.position, landing)
        self.assertFalse(actor.has_status('秘术。移预告'))
        self.assertIsNone(battle.pending_damage_choice)
        self.assertTrue(actor.get_skill('yokai_move').can_use(
            battle, actor, dict(target_unit_id=enemy.unit_id))[0])
        atomic_json(Path('move.json'), dict(turns=observations, landed=actor.position.to_dict(),
                                            reusable=True))
