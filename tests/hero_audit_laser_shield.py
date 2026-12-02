"""Check a full-standard reaction against a genuine two-target attack."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LaserShieldAudit(GoldHornAudit):
    def ion_shield_saves_both(self):
        dragon = create_hero('excel_r224', 1)
        ally = create_hero('elite_soldier', 1)
        enemy, next_enemy = (create_hero('excel_r102', 2) for _ in range(2))
        battle = self.make_board([(dragon, 5, 5), (ally, 6, 5), (enemy, 4, 5), (next_enemy, 5, 4)],
                                 (enemy, next_enemy, dragon, ally))
        dragon.current_hp = ally.current_hp = 0.25
        enemy.base_stats.attack = next_enemy.base_stats.attack = 10
        cast = dict(type='skill', unit_id=enemy.unit_id, skill_code='pierce',
                    cells=[{'x': 5, 'y': 5}, {'x': 6, 'y': 5}])
        battle.perform_action(cast)
        self.assertEqual(battle.pending_chain.current_unit_id(), dragon.unit_id)
        self.save_board(battle, dragon, '正式穿刺同时威胁两个0.25血友方，0魔离子盾可覆盖两名受体')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertNotIn(dragon.unit_id, skipped.units)
        self.assertNotIn(ally.unit_id, skipped.units)
        control = dict(type='chain_react', unit_id=dragon.unit_id, action_code='ion_shield',
                       target_unit_ids=[dragon.unit_id, ally.unit_id])

        def play(board, action):
            source, friend = board.get_unit(dragon.unit_id), board.get_unit(ally.unit_id)
            shield = source.get_skill('ion_shield')
            self.assertEqual(shield.chain_speed, 2)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.current_hp, friend.current_hp, source.current_mana), (0.25, 0.25, 0))
            self.assertEqual((source.total_shields(), friend.total_shields(), shield.uses_this_turn), (0, 0, 1))
            incoming = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=source.unit_id)
            board.perform_action(incoming)
            queued = board.pending_chain.queued_action
            board.perform_action(control | {'target_unit_ids': [source.unit_id]})
            self.settle(board)
            self.assertEqual((source.current_hp, shield.uses_this_turn), (0.25, 2))
            self.assertFalse(shield.can_react_to(board, source, queued)[0])
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            board.perform_action(incoming | {'unit_id': next_enemy.unit_id})
            self.assertTrue(shield.can_react_to(board, source, board.pending_chain.queued_action)[0])
            board.perform_action(control | {'target_unit_ids': [source.unit_id]})
            self.settle(board)
            self.assertEqual((source.current_hp, source.current_mana, shield.uses_this_turn), (0.25, 0, 1))
            return dict(hero_hp=source.current_hp, ally_hp=friend.current_hp, mana=source.current_mana)

        expected = play(battle, control)
        restored = CatChoiceAudit.restore(raw)
        source = restored.get_unit(dragon.unit_id)
        choice = ai.choose_chain_reaction(restored, source, restored.reaction_snapshot_for(source)['actions'], 'standard')
        atomic_json(Path('outcome.json'), dict(manual=control, standard_choice=choice, manual_result=expected))
        self.assertEqual(choice.get('action_code'), 'ion_shield')
        self.assertEqual(set(choice.get('target_unit_ids', [])), {dragon.unit_id, ally.unit_id})
        actual = play(restored, choice)
        self.assertEqual(actual, expected)
        atomic_json(Path('outcome.json'), dict(manual=control, standard_choice=choice, actual=actual))
