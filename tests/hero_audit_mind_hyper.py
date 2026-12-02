"""R152 hyper perception and the actual temporary reaction it grants."""

from pathlib import Path
import gzip

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from hero_audit_mind_suppression import MindSuppressionAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MindHyper(MindSuppressionAudit):
    compare = GreatGodChoices.compare

    def hyper_three_turns(self):
        actor, enemy = create_hero('excel_r152', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 8, 5)], (actor, enemy))
        actor.current_mana = 1
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        actor.get_skill('mental_drive').cooldown_remaining = 1
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'hyper_perception'}
        granted = 'mind_suppress_instant'
        self.assertNotIn(granted, actor.skill_map())

        def play(board, choice):
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            board.perform_action(choice)
            self.settle(board)
            self.assertEqual(source.current_mana, 1)
            self.assertEqual(source.get_skill(granted).timing, 'instant')
            self.assertEqual(source.get_skill('hyper_perception').uses_this_battle, 1)
            for remaining in (2, 1, 0):
                with self.assertRaises(core.ActionError):
                    board.perform_action(cast)
                board.perform_action({'type': 'end_turn'})
                self.settle(board)
                self.assertIs(board.current_turn_unit(), target)
                self.assertEqual(granted in source.skill_map(), remaining > 0)
                if remaining:
                    self.assertEqual(source.get_status('超感知').duration, remaining)
                self.advance(board, source)
            self.assertIn('mind_suppress', source.skill_map())
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            return dict(remaining=0, active_suppress=True, ultimate_uses=1)

        self.compare(battle, actor, '本轮已无普攻与移动，现有一魔控不到敌将，提前开启反应压制', cast, play)
        atomic_json(Path('form.json'), dict(gained=[granted], lost=[granted], created={}, action=cast,
                                           availability='正式取得随时压制，三个本人回合结束后失去'))

    def instant_suppression_choice(self):
        actor, enemy = create_hero('excel_r152', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 6, 5)], (actor, enemy))
        actor.max_health = actor.current_hp = 12
        actor.current_mana = 1
        enemy.base_stats.attack = 2
        ultimate = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'hyper_perception'}
        battle.perform_action(ultimate)
        self.settle(battle)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.perform_action({'type': 'attack', 'unit_id': enemy.unit_id, 'target_unit_id': actor.unit_id})
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.save_board(battle, actor, '敌将邻接普攻已声明，超感知开启且仅一魔，可响应一格压制')
        self.settle(battle)
        self.assertFalse(enemy.has_status('精神压制'))
        baseline_hp = actor.current_hp
        records = {}
        for mode in ('manual', 'standard'):
            raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
            board = CatChoiceAudit.restore(raw)
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            option = board.reaction_snapshot_for(source)['actions']
            manual = {'type': 'chain_react', 'unit_id': source.unit_id, 'action_code': 'mind_suppress_instant',
                      'choice_code': '1', 'cells': [target.position.to_dict()]}
            action = manual if mode == 'manual' else ai.choose_chain_reaction(board, source, option, 'standard')
            records[mode] = dict(action=action, baseline_hp=baseline_hp)
            atomic_json(Path('outcome.json'), records)
            self.assertEqual(action.get('action_code'), 'mind_suppress_instant')
            board.perform_action(action)
            self.settle(board)
            self.assertEqual(source.current_mana, 0)
            self.assertTrue(target.has_status('精神压制') and target.cannot_attack)
            self.assertGreaterEqual(source.current_hp, baseline_hp)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertTrue(target.has_status('精神压制'))
            records[mode].update(hp=source.current_hp, mana=source.current_mana, target_suppressed=True)
        atomic_json(Path('outcome.json'), records)
