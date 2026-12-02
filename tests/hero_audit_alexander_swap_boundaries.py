"""R194 basic-attack completion when a swap has no legal actor or partner."""

from pathlib import Path
from random import Random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.foundation import GuardianFinaleStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class AlexanderSwapBoundaries(MirrorCommonAudit):
    def small_board(self, pieces, order):
        board = core.Battle(width=11, height=10)
        board.chess_rng = Random(self.audit_spec['seed'])
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        for unit, position in pieces:
            board.add_unit(unit, position)
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        return board

    @staticmethod
    def strike(owner, target):
        return dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id)

    def attack_resolves_with_no_legal_swap_partner(self):
        outcomes = []
        for teammate_present in (False, True):
            owner, enemy = create_hero('excel_r194', 1), create_hero('bard', 2)
            pieces = [(owner, core.Position(5, 5)), (enemy, core.Position(6, 5))]
            if teammate_present:
                ally = create_hero('bard', 1)
                pieces.append((ally, core.Position(4, 5)))
            board = self.small_board(pieces, (owner, enemy))
            owner.current_mana = enemy.current_mana = enemy.shields = 0
            enemy.max_health = enemy.current_hp = 3
            enemy.base_stats.defense = 3
            if teammate_present:
                ally.add_status(GuardianFinaleStatus(), source=ally)
                self.assertTrue(ally.direct_effects_blocked())
                original_ally_position = ally.position
            original_position = owner.position
            attack = self.strike(owner, enemy)
            board.perform_action(attack)
            while board.pending_chain is not None and board.pending_damage_choice is None:
                board.perform_action({'type': 'chain_skip'})
            prompt = board.pending_damage_choice
            outcomes.append(dict(teammate_present=teammate_present, attack=attack, hp=enemy.current_hp,
                                 uses=owner.attacks_used, prompt=prompt and prompt['kind'],
                                 position=owner.position.to_dict()))
            atomic_json(Path('outcome.json'), dict(outcomes=outcomes))
            self.assertEqual((enemy.current_hp, owner.attacks_used, owner.position),
                             (2, 1, original_position))
            self.assertIsNone(board.pending_damage_choice)
            self.assertTrue(any('普攻后没有可交换的己方单位' in line for line in board.logs))
            if teammate_present:
                self.assertEqual(ally.position, original_ally_position)

    def killing_counter_leaves_no_attack_swap_but_passing_does(self):
        observations = {}
        for predicate in ('pass', 'counter'):
            owner, reactor, ally = (create_hero(code, side) for code, side in (
                ('excel_r194', 1), ('excel_r187', 2), ('bard', 1)))
            board = self.small_board([(owner, core.Position(5, 5)), (reactor, core.Position(6, 5)),
                                      (ally, core.Position(5, 7))], (owner, reactor, ally))
            owner.current_hp, owner.current_mana, owner.shields = 0.25, 0, 0
            reactor.max_health = reactor.current_hp = 4
            reactor.base_stats.attack, reactor.base_stats.defense = 9, 3
            reactor.current_mana = reactor.shields = 0
            attack = self.strike(owner, reactor)
            board.perform_action(attack)
            self.assertIsNotNone(board.pending_chain)
            self.assertEqual(board.pending_chain.current_unit_id(), reactor.unit_id)
            self.assertIn('counter', [option['action_code'] for option in board.reaction_snapshot_for(reactor)['actions']])
            reply = (dict(type='chain_skip') if predicate == 'pass' else
                     dict(type='chain_react', unit_id=reactor.unit_id, action_code='counter'))
            board.perform_action(reply)
            while board.pending_chain is not None and board.pending_damage_choice is None:
                board.perform_action({'type': 'chain_skip'})
            prompt = board.pending_damage_choice
            observed = dict(attack=attack, reply=reply, actor_hp=owner.current_hp, actor_alive=owner.alive,
                            reactor_hp=reactor.current_hp, ally_position=ally.position.to_dict(),
                            choice=prompt and prompt['kind'],
                            counter_logged=any('发动了反击' in line for line in board.logs))
            observations[predicate] = observed
            atomic_json(Path('outcome.json'), observations)

            if predicate == 'pass':
                self.assertIsNotNone(prompt)
                self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['options']),
                                 ('attack_swap', owner.unit_id, [ally.unit_id]))
                self.play(board, dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=ally.unit_id))
                observed['settled_hp'] = [owner.current_hp, reactor.current_hp]
                atomic_json(Path('outcome.json'), observations)
                self.assertEqual((owner.current_hp, reactor.current_hp), (0.25, 3))
                self.assertEqual((owner.position, ally.position), (core.Position(5, 7), core.Position(5, 5)))
            else:
                self.assertTrue(observed['counter_logged'])
                self.assertNotIn(owner.unit_id, board.units)
                self.assertEqual((owner.current_hp, reactor.current_hp, ally.position),
                                 (0, 4, core.Position(5, 7)))
                self.assertIsNone(prompt)
            self.assertIsNone(board.pending_damage_choice)
