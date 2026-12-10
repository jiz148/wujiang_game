"""Formal AI and prediction checks for R177's required basic attack."""

from hashlib import sha256
from pathlib import Path
import random
from unittest.mock import patch

from hero_audit_ziyan_duel import ZiyanDuelAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.rooms import ai, ai_router
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class ZiyanRequiredAIAudit(ZiyanDuelAudit):
    @staticmethod
    def rng_and_ids(board):
        return (
            sha256(snapshots.dumps(random.getstate())).hexdigest(),
            sha256(snapshots.dumps(board.chess_rng.getstate())).hexdigest(),
            core._id_counter.peek(),
            base._unit_counter.peek(),
        )

    def standard_and_other_routes_declare_a_required_zero_effect_arc(self):
        board, source, enemy, _ = self.current_duel_board('elite_soldier')
        source.stat_minimums = {**source.stat_minimums, 'attack': 0}
        source.base_stats.attack = 0
        enemy.current_mana = 0
        self.assertEqual(source.stat('attack'), 0)

        unpaired = snapshots.dumps(board)
        self.start_duel(board, source, enemy)
        self.settle(board)
        self.assertTrue(source.has_status(self.status))
        self.assertEqual((source.position, source.attacks_used), (core.Position(7, 5), 0))
        self.save_board(board, source, '已真实进入决斗，0攻弧形普攻合法但无实效')

        before = self.rng_and_ids(board)
        turn = board.turn_number
        initial = (source.position, enemy.position, source.attacks_used, source.current_hp, enemy.current_hp)
        required, obligated = board.required_turn_attack(board.current_turn_bundle_units())
        self.assertIs(obligated, source)
        self.assertEqual(self.rng_and_ids(board), before)
        self.assertEqual((source.position, enemy.position, source.attacks_used,
                          source.current_hp, enemy.current_hp), initial)
        self.assertEqual(board.turn_number, turn)
        self.assertIsNone(source.get_status(self.status).attack_declared_turn)
        self.assertEqual((required['type'], required['target_unit_id']), ('attack', enemy.unit_id))
        self.assertEqual(board.build_queued_action(required).target_unit_ids, [enemy.unit_id])
        self.assertFalse(board.basic_attack_has_effect_beyond_action_cost(required))

        choices = {}
        for mode in ('standard', 'simple', 'tendency'):
            with self.subTest(mode=mode):
                world = self.restore()
                actor, victim = (world.get_unit(unit.unit_id) for unit in (source, enemy))
                bundle = list(world.current_turn_bundle_units())
                self.assertEqual(bundle, [actor])
                with self.assertRaises(core.ActionError):
                    world.perform_action({'type': 'end_turn'})
                if mode == 'standard':
                    candidates, _ = ai.turn_action_candidates(world, actor, ai.difficulty_profile('standard'))
                    self.assertFalse(any(candidate.payload.get('type') == 'attack' for candidate in candidates))
                    selected, selected_actor = ai.choose_turn_bundle_action(world, bundle, 'standard')
                else:
                    with patch.object(ai_router, 'ai_decision_mode', return_value=mode):
                        selected, selected_actor = ai_router.choose_turn_bundle_action(world, bundle, 'standard')

                self.assertIs(selected_actor, actor)
                self.assertEqual((selected['type'], selected['target_unit_id']), ('attack', victim.unit_id))
                self.assertEqual(world.build_queued_action(selected).target_unit_ids, [victim.unit_id])
                world.perform_action(selected)
                self.assertIsNone(world.pending_chain)
                self.assertEqual((actor.attacks_used, victim.current_hp), (1, initial[-1]))
                self.assertEqual(actor.get_status(self.status).attack_declared_turn, turn)
                self.assertEqual(world.required_turn_attack(world.current_turn_bundle_units()), (None, None))
                self.play(world, {'type': 'end_turn'})
                self.assertIs(world.current_turn_unit(), victim)
                choices[mode] = dict(action=selected, attacks_used=actor.attacks_used, hp=victim.current_hp,
                                     next_actor=victim.unit_id)

        control = snapshots.loads(unpaired)
        actor = control.get_unit(source.unit_id)
        victim = control.get_unit(enemy.unit_id)
        self.play(control, dict(type='move', unit_id=actor.unit_id, x=7, y=5))
        actor.cannot_move = actor.cannot_use_skills = True
        self.assertFalse(actor.has_status(self.status))
        self.assertEqual(control.build_queued_action(required).target_unit_ids, [victim.unit_id])
        self.assertFalse(control.basic_attack_has_effect_beyond_action_cost(required))
        self.assertEqual(control.required_turn_attack(control.current_turn_bundle_units()), (None, None))
        skipped, _ = ai.choose_turn_bundle_action(control, list(control.current_turn_bundle_units()), 'standard')
        self.assertEqual(skipped, {'type': 'end_turn'})
        self.play(control, skipped)
        self.assertEqual(actor.attacks_used, 0)
        self.assertIs(control.current_turn_unit(), victim)
        atomic_json(Path('outcome.json'), dict(required=required, selections=choices, unpaired=skipped,
                                               query_state_unchanged=True, query_rng_ids=list(before)))
