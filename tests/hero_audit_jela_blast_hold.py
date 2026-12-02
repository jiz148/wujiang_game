"""R188 friendly-fire decision with signed evaluator and formal outcome."""

from pathlib import Path
import random

from hero_audit_jela_sanctuary import JelaSanctuaryAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class JelaBlastHoldEvidence(JelaSanctuaryAudit):
    def standard_uses_basic_attack_to_avoid_real_friendly_blast_damage(self):
        actor, foe, friend = (create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('elite_soldier', 2), ('elite_soldier', 1)))
        board = self.make_board([(actor, 3, 5), (foe, 5, 5), (friend, 7, 5)], (actor, foe, friend))
        actor.current_mana, actor.cannot_move = 0, True
        foe.current_hp, foe.base_stats.defense = 0.5, 2
        friend.current_hp, friend.base_stats.defense = 0.5, 2
        self.assert_sky(board, actor, self.skill(actor, self.sky))
        beam = self.ray(actor, [core.Position(x, 5) for x in range(4, 9)])
        hit = self.attack(actor, foe)
        self.assertTrue(board.attack_target_allowed(actor, foe)[0])
        self.assertCountEqual(board.build_queued_action(beam).target_unit_ids, [foe.unit_id, friend.unit_id])
        self.save_board(board, actor, '30单位，圣域已开。东线实际击破敌方和后排友方，普通攻击只击破敌方。')

        def actual(world):
            owner = world.get_unit(actor.unit_id)
            victims = [world.units.get(unit.unit_id) for unit in (foe, friend)]
            return dict(enemy_destroyed=victims[0] is None, friendly_destroyed=victims[1] is None,
                        enemy_hp=victims[0].current_hp if victims[0] is not None else 0,
                        friend_hp=victims[1].current_hp if victims[1] is not None else 0,
                        owner_mana=owner.current_mana, owner_attacks=owner.attacks_used,
                        blast_cooldown=owner.get_skill(self.blast).cooldown_remaining)

        self.play(board, beam)
        beam_result = actual(board)
        safe = self.restore()
        self.play(safe, hit)
        safe_result = actual(safe)
        standard = self.restore()
        owner, enemy, friendly = (standard.get_unit(unit.unit_id) for unit in (actor, foe, friend))
        before = {body.unit_id: dict(player=body.player_id, hp=body.current_hp,
                                    shield=body.total_shields(), magic_immune=body.magic_immunity,
                                    position=body.position.to_dict()) for body in (enemy, friendly)}
        traces = []
        rng_before = random.getstate(), standard.chess_rng.getstate()
        with prediction_observer(traces.append):
            selected, _ = ai.choose_turn_bundle_action(standard, standard.current_turn_bundle_units(), 'standard')
        rng_unchanged = (random.getstate(), standard.chess_rng.getstate()) == rng_before
        outcome = dict(manual_blast=beam, manual_blast_result=beam_result, manual_safe_attack=hit,
                       manual_safe_result=safe_result, standard_choice=selected,
                       standard_scores=traces, recipients_before=before,
                       rng_unchanged=rng_unchanged)
        atomic_json(Path('outcome.json'), outcome)
        with ai.ai_enemy_view(standard, owner.player_id):
            outcome['position_baseline'] = {
                body.unit_id: ai.reviewed_r17_position_value(standard, owner, body)
                for body in (enemy, friendly)
            }
        error = None
        if selected is not None:
            try:
                self.play(standard, selected)
            except core.ActionError as exc:
                error = str(exc)
        outcome.update(standard_result=actual(standard), standard_resolution_error=error)
        atomic_json(Path('outcome.json'), outcome)

        self.assertTrue(rng_unchanged)
        self.assertTrue(beam_result['enemy_destroyed'] and beam_result['friendly_destroyed'])
        self.assertEqual((safe_result['enemy_destroyed'], safe_result['friend_hp']), (True, 0.5))
        self.assertIsNone(error)
        self.assertEqual({key: (selected or {}).get(key) for key in hit}, hit)
        self.assertEqual(outcome['standard_result'], safe_result)
