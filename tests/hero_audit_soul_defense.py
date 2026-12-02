"""Exercise free AI protection and stealth's natural recovery tradeoff."""

import gzip
from pathlib import Path
import time
from unittest.mock import patch

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SoulDefense(GoldHornAudit):
    compare = GreatGodChoices.compare

    def stealth_suppression_trigger(self):
        soul = create_hero('excel_r078', 1)
        ally, enemy = create_hero('elite_soldier', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(soul, 5, 5), (ally, 4, 5), (enemy, 11, 5)], (soul, enemy, ally))
        self.assertFalse(soul.innate_traits_suppressed())
        action = dict(type='skill', unit_id=soul.unit_id, skill_code='stealth')
        wall_start, cpu_start = time.perf_counter(), time.process_time()
        battle.perform_action(action)
        self.settle(battle)
        sample = [(time.perf_counter() - wall_start) * 1000, (time.process_time() - cpu_start) * 1000]
        self.assertTrue(soul.innate_traits_suppressed())
        self.assertTrue(soul.has_status('隐身'))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            selection='正式隐身时自动停用固有特性', samples_wall_cpu_ms=[sample],
            verified_components=['SoulStealthSuppressionTrait'], before=False, after=True, action=action))

    def protection_saves_against_a_real_attack(self):
        soul = create_hero('excel_r078', 1)
        enemy = create_hero('excel_r102', 2)
        battle = self.make_board([(soul, 5, 5), (enemy, 3, 5)], (enemy, soul))
        soul.current_hp, soul.current_mana = 0.25, 1
        enemy.base_stats.attack = 10
        battle.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=soul.unit_id))
        self.assertEqual(battle.pending_chain.current_unit_id(), soul.unit_id)
        self.save_board(battle, soul, '敌方在射程内正式致命普攻，魂之操纵者只有0.25血和一魔')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertNotIn(soul.unit_id, skipped.units)
        control = dict(type='chain_react', unit_id=soul.unit_id, action_code='protection')

        def play(board, reaction):
            source = board.get_unit(soul.unit_id)
            shield = source.get_skill('protection')
            self.assertEqual(shield.chain_speed, 2)
            board.perform_action(reaction)
            self.settle(board)
            self.assertEqual((source.current_hp, source.current_mana), (0.25, 0))
            self.assertEqual((source.protection_shields, shield.uses_this_turn), (1, 1))
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertEqual(source.protection_shields, 0)
            return dict(hp=source.current_hp, shields=source.protection_shields)

        expected = play(battle, control)
        restored = CatChoiceAudit.restore(raw)
        source = restored.get_unit(soul.unit_id)
        choice = ai.choose_chain_reaction(restored, source, restored.reaction_snapshot_for(source)['actions'], 'standard')
        self.assertEqual(choice.get('action_code'), 'protection')
        actual = play(restored, choice)
        self.assertEqual(actual, expected)
        atomic_json(Path('outcome.json'), dict(manual=control, standard_choice=choice, actual=actual))

    def stealth_blocks_recovery_until_revealed(self):
        soul = create_hero('excel_r078', 1)
        threat = create_hero('excel_r053', 2)
        battle = self.make_board([(soul, 4, 5), (threat, 10, 5)], (soul, threat))
        threat.base_stats.attack_range = 6
        threat.base_stats.attack = 10
        threat.max_health = threat.current_hp = 8
        soul.current_hp, soul.current_mana = 0.25, 1.5
        starting_defense = soul.stat('defense')
        soul.add_status(StatModifierStatus('保留的临时增益', defense_delta=1), source=soul)
        battle.perform_action(dict(type='move', unit_id=soul.unit_id, x=5, y=5))
        self.settle(battle)
        self.assertIn(soul.unit_id, battle.basic_attack_target_ids_for_payload(threat))
        control = dict(type='skill', unit_id=soul.unit_id, skill_code='stealth')

        def play(board, action):
            if board is battle:
                raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
                exposed = CatChoiceAudit.restore(raw)
                exposed_soul = exposed.get_unit(soul.unit_id)
                with patch.object(type(exposed_soul.get_skill('stealth')), 'ai_can_hide_before_passing', None):
                    previous, _ = ai.choose_turn_bundle_action(exposed, list(exposed.current_turn_bundle_units()), 'standard')
                self.assertEqual(previous['type'], 'end_turn')
                exposed.perform_action(previous)
                self.settle(exposed)
                exposed.perform_action(dict(type='attack', unit_id=threat.unit_id, target_unit_id=soul.unit_id))
                if exposed.pending_chain is not None and exposed.pending_chain.current_unit_id() == soul.unit_id:
                    defender = exposed.get_unit(soul.unit_id)
                    options = exposed.reaction_snapshot_for(defender)['actions']
                    if 'protection' in {entry['action_code'] for entry in options}:
                        exposed.perform_action(dict(type='chain_react', unit_id=soul.unit_id, action_code='protection'))
                self.settle(exposed)
                self.assertNotIn(soul.unit_id, exposed.units)
                atomic_json(Path('baseline.json'), dict(choice=previous, survived=False))
            source, enemy = board.get_unit(soul.unit_id), board.get_unit(threat.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual(source.current_mana, 0)
            self.assertTrue(source.innate_traits_suppressed())
            self.assertEqual(source.stat('defense'), starting_defense + 1)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, enemy)
            self.assertNotIn(source.unit_id, board.basic_attack_target_ids_for_payload(enemy))
            self.advance(board, source)
            self.assertEqual(source.current_mana, 0)
            self.assertTrue(source.has_status('隐身'))
            board.perform_action(dict(type='move', unit_id=source.unit_id, x=6, y=5))
            self.settle(board)
            self.assertTrue(source.has_status('隐身'))
            board.perform_action(dict(type='attack', unit_id=source.unit_id, target_unit_id=threat.unit_id))
            self.settle(board)
            self.assertFalse(source.has_status('隐身'))
            self.assertFalse(source.innate_traits_suppressed())
            wall_start, cpu_start = time.perf_counter(), time.process_time()
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            sample = [(time.perf_counter() - wall_start) * 1000, (time.process_time() - cpu_start) * 1000]
            self.assertEqual(source.current_mana, 1)
            if board is battle:
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    selection='正式显形后的轮次交接，重新自然回魔', samples_wall_cpu_ms=[sample],
                    verified_components=['NaturalManaRecoveryTrait'], before=0, after=1, action={'type': 'end_turn'}))
            return dict(mana=source.current_mana, concealed=source.has_status('隐身'))

        self.compare(battle, soul, '已移动、只有0.25血和1.5魔，远程破魔普攻可打到、但不在操纵范内', control, play)
