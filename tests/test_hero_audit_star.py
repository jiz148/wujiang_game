"""R114 source expectation for a free full-AI decision and formal settlement."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.rooms.ai import choose_turn_bundle_action


class StarFreeChoice(unittest.TestCase):
    def meteor_opportunity(self):
        with patch('wujiang.tactical.heroes.registry.opening_player_for_units', return_value=1):
            battle = create_battle('excel_r114', 'elite_soldier')
        actor = battle.player_units(1)[0]
        first = battle.player_units(2)[0]
        second = create_hero('elite_soldier', 2)
        actor.position = Position(0, 2)
        first.position = Position(6, 2)
        battle.add_unit(second, Position(7, 2))
        for target in (first, second):
            target.current_hp = 1
            self.assertEqual(target.total_shields(), 0)
        battle.perform_action({'type': 'move', 'unit_id': actor.unit_id, 'x': 1, 'y': 2})
        payload = dict(type='skill', unit_id=actor.unit_id, skill_code='star_meteor',
                       cells=[Position(x, 2).to_dict() for x in range(2, 8)])
        legal, reason = actor.get_skill('star_meteor').can_use(battle, actor, payload)
        self.assertTrue(legal, reason)
        return battle, actor, first, second, payload

    def test_same_position_allows_double_finish(self):
        battle, actor, first, second, payload = self.meteor_opportunity()
        mana = actor.current_mana
        battle.perform_action(payload)
        self.settle(battle)
        self.assertFalse(first.alive or second.alive, (first.current_hp, second.current_hp))
        self.assertEqual(actor.current_mana, mana - 2)

    def settle(self, battle):
        for _ in range(12):
            if battle.pending_chain is None:
                return
            battle.perform_action({'type': 'chain_skip'})
        self.fail('Meteor audit reaction chain exceeded twelve choices')

    def test_finish_two_distant_enemies(self):
        battle, actor, first, second, _ = self.meteor_opportunity()
        trace = []
        for _ in range(4):
            action, _ = choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
            trace.append(action)
            if action['type'] == 'end_turn':
                break
            battle.perform_action(action)
            self.settle(battle)
            if action.get('skill_code') == 'star_meteor':
                self.assertFalse(first.alive or second.alive, (trace, first.current_hp, second.current_hp))
                print('Full AI actions:', trace, 'enemy HP:', first.current_hp, second.current_hp)
                return
            if not first.alive or not second.alive:
                break
        self.fail(f'Expected both enemies to fall to one meteor. Observed {trace!r}')
