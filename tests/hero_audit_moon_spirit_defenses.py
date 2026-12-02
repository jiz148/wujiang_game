"""R168 normal and Arcana damage through formal defenses."""

from pathlib import Path

from hero_audit_moon_spirit_shots import MoonSpiritShotAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MoonSpiritDefenseAudit(MoonSpiritShotAudit):
    def normal_hits_respect_block_and_physical_immunity(self):
        results = {}
        for defense in ('skip', 'block', 'physical_immunity'):
            with self.subTest(defense=defense):
                actor = create_hero('excel_r168', 1)
                defender = create_hero('fire_funeral', 2)
                board = self.make_board([(actor, 5, 5), (defender, 6, 5)], (actor, defender))
                defender.current_hp = defender.max_health = 2
                defender.current_mana = 0
                defender.physical_immunity = defense == 'physical_immunity'
                board.perform_action(self.attack(actor, defender))
                spent = 0
                if defense == 'block':
                    self.assertEqual(board.pending_chain.current_unit_id(), defender.unit_id)
                    self.assertIn('block', {item.action_code for item in board.pending_chain.options_by_unit[defender.unit_id]})
                    board.perform_action(dict(type='chain_react', action_code='block', unit_id=defender.unit_id))
                    spent = 1
                self.settle(board)
                self.assertEqual((actor.attacks_used, self.arcana(actor).arcana_points), (1, spent))
                self.assertEqual(defender.current_mana, 0)
                results[defense] = defender.current_hp
        self.assertLess(results['skip'], results['block'])
        self.assertEqual(results['physical_immunity'], 2)
        atomic_json(Path('outcome.json'), results)

    def a_friendly_protection_does_not_charge_arcana(self):
        actor, friend, controller = (create_hero(code, side) for code, side in (
            ('excel_r168', 1), ('bard', 1), ('excel_r159', 2)))
        board = self.make_board([(actor, 5, 5), (friend, 6, 5), (controller, 9, 5)], (controller, actor, friend))
        friend.current_mana = 1
        start_hp = friend.current_hp
        coincidence = controller.get_skill('r159_coincidence')
        attack = next(payload for controlled, payload, _ in coincidence.choices(board, controller)
                      if controlled is actor and payload.get('type') == 'attack'
                      and payload.get('target_unit_id') == friend.unit_id)
        order = self.skill(controller, coincidence.code, target_unit_id=actor.unit_id,
                           option_code=coincidence.option_code(attack))
        board.perform_action(order)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual((board.pending_chain.queued_action.actor_id, board.pending_chain.queued_action.source_player_id),
                         (actor.unit_id, controller.player_id))
        self.assertEqual(board.pending_chain.current_unit_id(), friend.unit_id)
        options = board.pending_chain.options_by_unit[friend.unit_id]
        self.assertIn('protection', {option.action_code for option in options})
        reaction = dict(type='chain_react', action_code='protection', unit_id=friend.unit_id)
        self.play(board, reaction)
        self.assertEqual((friend.current_hp, friend.current_mana, friend.get_skill('protection').uses_this_battle),
                         (start_hp, 0, 1))
        self.assertEqual((actor.attacks_used, self.arcana(actor).arcana_points), (1, 0))
        atomic_json(Path('outcome.json'), dict(order=order, attack=attack, reaction=reaction, retained_hp=start_hp, points=0))

    def arcana_spends_charge_against_magic_immunity(self):
        actor, defender = (create_hero(code, side) for code, side in (
            ('excel_r168', 1), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (defender, 9, 5)], (actor, defender))
        defender.magic_immunity = True
        defender.shields = 1
        self.arcana(actor).arcana_points = 3
        start_hp = defender.current_hp
        cast = self.skill(actor, 'moon_arcana', target_unit_id=defender.unit_id)
        self.play(board, cast)
        skill = actor.get_skill('moon_arcana')
        self.assertEqual((defender.current_hp, defender.total_shields()), (start_hp, 1))
        self.assertEqual((self.arcana(actor).arcana_points, skill.uses_this_battle, skill.cooldown_remaining),
                         (0, 1, 3))
        atomic_json(Path('outcome.json'), dict(action=cast, hp=start_hp, shields=1, points=0, cooldown=3))
