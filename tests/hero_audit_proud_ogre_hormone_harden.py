"""R199-AI001 real Standard choice changes from Hormone to Harden on one board."""

from contextlib import nullcontext
import json
from pathlib import Path
from unittest.mock import patch

from hero_audit_proud_ogre_choices import Position, ProudOgreChoices
from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.proud_ogre import OgreHormoneStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_probe import ai_probe_rollback


class OgreHormoneHardenAudit(ProudOgreChoices):
    @staticmethod
    def legacy_hormone_value(skill, board, actor, payload, witnessed):
        """Reconstruct the retained pre-B score from actual candidate sets until two enemies."""
        origin = actor.position
        distance = actor.remaining_normal_move_distance(board)
        remaining_mana = actor.current_mana - skill.mana_cost_for_payload(board, actor, payload)
        enemies = [enemy for enemy in board.enemy_units(actor.player_id)
                   if enemy.alive and enemy.position is not None and not enemy.banished
                   and board.unit_can_be_selected(enemy, actor=actor)[0]]
        if (origin is None or skill.uses_this_turn or remaining_mana < 1 or not enemies
                or actor.cannot_move or actor.cannot_normal_move or distance <= 0):
            return -1000.0
        base_cells = [origin, *ai.ai_reachable_positions(board, actor, max_distance=distance,
                                                         use_movement_cost=True)]
        base_cell_set = set(base_cells)
        max_reach = max(5, actor.targeting_range())

        def nearby(cell):
            return any(board.unit_distance_to_cell(enemy, cell) <= max_reach for enemy in enemies)

        with isolated_ids(), ai_probe_rollback(board):
            actor.current_mana = remaining_mana
            actor.add_status(OgreHormoneStatus(), source=actor)
            boosted = ai.ai_reachable_positions(board, actor, max_distance=actor.remaining_normal_move_distance(board),
                                                 use_movement_cost=True)
            extra = [cell for cell in boosted if cell not in base_cell_set and nearby(cell)]
        if not extra:
            return -1000.0

        existing = {}
        for cell in base_cells:
            if nearby(cell):
                for code, targets in skill._offense_from(board, actor, cell):
                    existing.setdefault(code, set()).add(targets)

        opened = set()
        with isolated_ids(), ai_probe_rollback(board):
            actor.current_mana = remaining_mana
            actor.add_status(OgreHormoneStatus(), source=actor)
            for cell in extra:
                for code, targets in skill._offense_from(board, actor, cell):
                    if not any(previous >= targets for previous in existing.get(code, ())):
                        opened.update(targets)
                        witnessed.append(dict(cell=cell.to_dict(), action=code, targets=sorted(targets)))
                if len(opened) >= 2:
                    return 32.0
        return 25.0 if opened else -1000.0

    def approved_hormone_score_flips_full_standard_choice_to_real_harden(self):
        owner, north, south = (create_hero(code, side) for code, side in
                               (('excel_r199', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 1, 4), (north, 10, 0), (south, 10, 8)],
                           (owner, north, south), filler_side=2)
        board.fast_ai_simulation = False
        owner.current_mana = 5
        for enemy in (north, south):
            enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.125, 0, 1
        self.play(board, self.skill(owner, 'chain_pull', cells=[Position(x, 4).to_dict() for x in range(2, 7)]))
        self.play(board, self.skill(owner, 'fly_leap', x=4, y=4))
        owner.current_hp = 0.75
        self.assertEqual((owner.position, owner.current_mana, owner.current_hp,
                          owner.normal_move_actions_used, owner.normal_move_distance()),
                         (Position(4, 4), 3.5, 0.75, 0, 3))
        self.assertEqual([unit.unit_id for unit in board.current_turn_bundle_units()], [owner.unit_id])
        self.save_board(board, owner, '同盘30人。食人魔0.75血且当前两种原生技能均可放，甲乙两条穿刺路线需先提速。')
        opportunity = json.loads(Path('opportunity.json').read_text(encoding='utf-8'))
        chosen = {}
        all_scores = {}
        legacy_probes = []

        def before_policy(skill, world, actor, payload):
            return self.legacy_hormone_value(skill, world, actor, payload, legacy_probes)

        def observe(world, label, scope):
            actor = world.get_unit(owner.unit_id)
            reports = []
            with scope, prediction_observer(reports.append):
                selected, acting = ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), 'standard')
            chosen[label] = selected
            actor_rows = [item for report in reports for item in report['candidates']
                          if item['actor'] == owner.unit_id]
            self.assertTrue(actor_rows)
            all_scores[label] = actor_rows[-1]
            return selected, acting, actor

        original_board = self.restore()
        hormone_type = type(owner.get_skill('ogre_hormone'))
        original, prior_actor, prior_owner = observe(original_board, 'legacy', patch.object(
            hormone_type, 'ai_payload_value', before_policy))
        current_board = self.restore()
        current, current_actor, current_owner = observe(current_board, 'current', nullcontext())
        results = dict(input_sha256=opportunity['input_sha256'], requested_units=30,
                       actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
                       legacy_positive_offenses=legacy_probes, standard_selection=chosen,
                       standard_candidate_lists=all_scores)
        self.evidence(**results)

        def scores(label):
            return {item['payload']['skill_code']: item['score'] for item in all_scores[label]['actions']
                    if item['payload'].get('skill_code') in ('ogre_hormone', 'harden')}

        self.assertEqual(scores('legacy'), {'ogre_hormone': 32.0, 'harden': 28.0})
        self.assertEqual(scores('current'), {'ogre_hormone': 25.0, 'harden': 28.0})
        self.assertEqual({target for observation in legacy_probes for target in observation['targets']},
                         {north.unit_id, south.unit_id})
        self.assertIs(prior_actor, prior_owner)
        self.assertIs(current_actor, current_owner)
        self.assert_cast(original, prior_owner, 'ogre_hormone')
        self.assert_cast(current, current_owner, 'harden')

        original_board = self.restore()
        prior_owner = original_board.get_unit(owner.unit_id)
        self.play(original_board, original)
        self.assertEqual((prior_owner.current_mana, prior_owner.stat('speed')), (2, 4))
        walk = self.move(prior_owner, Position(8, 0))
        self.play(original_board, walk)
        strike = self.skill(prior_owner, 'pierce', cells=[Position(x, 0).to_dict() for x in (9, 10)])
        self.assertEqual(original_board.build_queued_action(strike).target_unit_ids, [north.unit_id])
        self.play(original_board, strike)
        self.assertNotIn(north.unit_id, original_board.units)
        self.assertEqual((prior_owner.current_hp, prior_owner.current_mana),
                         (prior_owner.max_health, prior_owner.max_mana()))

        current_board = self.restore()
        current_owner = current_board.get_unit(owner.unit_id)
        original_defense = current_owner.stat('defense')
        self.play(current_board, current)
        hardened = current_owner.get_status('变硬')
        self.assertIsNotNone(hardened)
        self.assertEqual((current_owner.current_mana, current_owner.current_hp, current_owner.stat('speed'),
                          current_owner.stat('defense'), hardened.duration),
                         (2.5, 0.75, 3, original_defense + 1, 2))
        self.assertIn(north.unit_id, current_board.units)
        results.update(actual_legacy=dict(walk=walk, strike=strike, defeated=north.unit_id,
                                          hp=prior_owner.current_hp, mana=prior_owner.current_mana),
                       actual_current=dict(health=0.75, mana=2.5, speed=3,
                                           gained_defense=1, duration=hardened.duration))
        self.evidence(**results)

        self.play(current_board, self.skill(current_owner, 'ogre_hormone'))
        self.play(current_board, self.move(current_owner, Position(8, 0)))
        with self.assertRaises(core.ActionError) as rejection:
            current_board.perform_action(strike)
        self.assertIn('魔', str(rejection.exception))
        self.assertEqual((current_owner.current_mana, current_board.get_unit(north.unit_id).current_hp), (1, 0.125))
        results['harden_then_hormone_counterfactual'] = dict(pierce_rejected=str(rejection.exception),
                                                           remaining_mana=1, target_hp=0.125)
        self.evidence(**results)
