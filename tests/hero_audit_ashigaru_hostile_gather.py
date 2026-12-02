"""R184 same-board decisive enemy-only Gather opportunity."""

from pathlib import Path

from hero_audit_ashigaru_gather import AshigaruGatherAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AshigaruHostileGather(AshigaruGatherAudit):
    def standard_can_pull_a_distant_enemy_clan_into_its_own_attack(self):
        actor, victim = create_hero('excel_r184', 1), create_hero('excel_r174', 2)
        victim.name = '紫炎远端目标'
        board = self.allied_board(actor, [(actor, 5, 5), (victim, 13, 5)], (actor, victim))
        actor.current_mana = victim.current_mana = 0
        victim.current_hp = 0.125
        self.assertEqual(self.candidate_ids(actor.get_skill(self.gather).preview(board, actor)), {victim.unit_id})
        self.assertGreater(board.distance_between_units(actor, victim),
                           actor.normal_move_distance() + actor.targeting_range())
        self.assertNotIn(victim.unit_id, board.action_snapshot_for(actor)['attack_targets'])
        initial = dict(type='attack', unit_id=actor.unit_id, target_unit_id=victim.unit_id)
        with self.assertRaises(core.ActionError):
            board.perform_action(initial)
        hand = self.assembly(actor, (victim, 6, 5))
        self.save_board(board, actor, '零魔且唯一合名对象是远处残血敌人。普通移动加攻击仍够不到，集结可以送入本人当回合的普攻范围。')
        observed = {}
        for mode in ('manual', 'standard'):
            trial = board if mode == 'manual' else self.restore()
            owner, prey = (trial.get_unit(unit.unit_id) for unit in (actor, victim))
            chosen = hand if mode == 'manual' else ai.choose_turn_bundle_action(
                trial, trial.current_turn_bundle_units(), 'standard')[0]
            detail = dict(choice=chosen)
            observed[mode] = detail
            atomic_json(Path('outcome.json'), observed)
            self.assertEqual(chosen.get('skill_code'), self.gather)
            self.assertEqual([item['id'] for item in chosen['placements']], [prey.unit_id])
            self.play(trial, chosen)
            self.assertEqual((owner.position, owner.current_mana, owner.attacks_used), (core.Position(5, 5), 0, 0))
            self.assertIn(prey.position, trial.neighbors(owner.position))
            self.assertIn(prey.unit_id, trial.action_snapshot_for(owner)['attack_targets'])
            attack = dict(type='attack', unit_id=owner.unit_id, target_unit_id=prey.unit_id)
            follow = attack if mode == 'manual' else ai.choose_turn_bundle_action(
                trial, trial.current_turn_bundle_units(), 'standard')[0]
            detail.update(landing=prey.position.to_dict(), followup=follow)
            atomic_json(Path('outcome.json'), observed)
            self.assertEqual((follow.get('type'), follow.get('target_unit_id')), ('attack', prey.unit_id))
            trial.perform_action(follow)
            while trial.pending_chain is not None and trial.pending_damage_choice is None:
                trial.perform_action({'type': 'chain_skip'})
            if trial.pending_damage_choice:
                prompt = trial.pending_damage_choice
                self.assertEqual(prompt['unit_id'], owner.unit_id)
                self.assertIn('protect', prompt['options'])
                response = (dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id='decline')
                            if mode == 'manual' else ai.choose_damage_choice_action(trial))
                self.assertEqual(response.get('target_unit_id'), 'decline')
                trial.perform_action(response)
            self.settle(trial)
            self.assertNotIn(prey.unit_id, trial.units)
            detail['destroyed'] = prey.unit_id
            atomic_json(Path('outcome.json'), observed)
