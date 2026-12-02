"""R154 paid protection, adjacent free protection and timed hardening."""

import gzip
from pathlib import Path
import time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.giant_dragon import GiantProtectionAura, GiantRegenerationStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class GiantDefenseAudit(GreatGodChoices):
    def open_reaction(self, battle, actor):
        for _ in range(30):
            self.assertIsNotNone(battle.pending_chain)
            if battle.pending_chain.current_unit_id() == actor.unit_id:
                break
            battle.perform_action({'type': 'chain_skip'})
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        options = battle.reaction_snapshot_for(actor)['actions']
        self.assertIn('protection', {option['action_code'] for option in options})
        return options

    @staticmethod
    def protect(actor):
        return dict(type='chain_react', unit_id=actor.unit_id, action_code='protection', target_unit_id=actor.unit_id)

    @staticmethod
    def attacks(attacker, target, x, y):
        return dict(type='attack', unit_id=attacker.unit_id, target_unit_id=target.unit_id, x=x, y=y)

    def giant_own_protection(self):
        giant, ally, first, second = (create_hero(code, side) for code, side in
                                     (('excel_r154', 1), ('elite_soldier', 1), ('excel_r102', 2), ('bard', 2)))
        battle = self.make_board([(giant, 5, 5), (ally, 7, 7), (first, 7, 6), (second, 5, 4)],
                                 (first, second, giant, ally))
        giant.current_hp, giant.current_mana = 0.25, 2
        ally.max_health = ally.current_hp = 4
        first.base_stats.attack = second.base_stats.attack = 10
        self.assertEqual(set(battle.unit_cells(giant)), {core.Position(x, y) for x in (5, 6) for y in (5, 6)})
        self.assertEqual(giant.get_skill('protection').chain_speed, 2)
        incoming = dict(type='skill', unit_id=first.unit_id, skill_code='pierce', cells=[dict(x=6, y=6), dict(x=7, y=7)])
        battle.perform_action(incoming)
        self.open_reaction(battle, giant)
        self.assertEqual(set(battle.pending_chain.queued_action.target_unit_ids), {giant.unit_id, ally.unit_id})
        self.save_board(battle, giant, '穿刺选中巨龙占据的右下格及相邻友军，需以付费保护免于击破')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertNotIn(giant.unit_id, skipped.units)
        records = dict(incoming=incoming)
        for mode in ('manual', 'standard'):
            trial = CatChoiceAudit.restore(raw)
            source, friend = trial.get_unit(giant.unit_id), trial.get_unit(ally.unit_id)
            protect = source.get_skill('protection')
            queued = trial.pending_chain.queued_action
            self.assertIsNone(protect.extra_turn_use_provider(trial, source))
            action = self.protect(source) if mode == 'manual' else ai.choose_chain_reaction(
                trial, source, trial.reaction_snapshot_for(source)['actions'], 'standard')
            records[mode] = dict(action=action)
            atomic_json(Path('outcome.json'), records)
            self.assertEqual((action or {}).get('action_code'), 'protection')
            trial.perform_action(action)
            self.settle(trial)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields, protect.uses_this_turn),
                             (0.25, 1, 1, 1))
            self.assertEqual(friend.protection_shields, 0)
            self.assertLess(friend.current_hp, 4)
            self.assertFalse(protect.can_react_to(trial, source, queued)[0])
            trial.perform_action({'type': 'end_turn'})
            self.settle(trial)
            self.assertEqual(source.protection_shields, 0)
            self.assertEqual(trial.current_turn_unit().unit_id, second.unit_id)
            trial.perform_action(self.attacks(second, source, 5, 5))
            self.open_reaction(trial, source)
            trial.perform_action(self.protect(source))
            self.settle(trial)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields, protect.uses_this_turn),
                             (0.25, 0, 1, 1))
            records[mode].update(hp=source.current_hp, mana=source.current_mana, ally_hp=friend.current_hp)
        atomic_json(Path('outcome.json'), records)

    def aura_free_protection_carries_paid_use(self):
        dragon, ally, first, second = (create_hero(code, side) for code, side in
                                      (('excel_r154', 1), ('bard', 1), ('excel_r102', 2), ('bard', 2)))
        battle = self.make_board([(dragon, 5, 5), (ally, 7, 7), (first, 7, 6), (second, 8, 7)],
                                 (first, second, dragon, ally))
        ally.current_hp, ally.current_mana = 0.25, 0
        first.base_stats.attack = second.base_stats.attack = 10
        first.base_attack_actions_per_turn = 5
        attack = self.attacks(first, ally, 7, 7)
        battle.perform_action(attack)
        self.open_reaction(battle, ally)
        self.save_board(battle, ally, '邻接巨龙右下角的零魔友军遇致命攻击，仅借护卫有免费保护')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertNotIn(ally.unit_id, skipped.units)
        records = dict(incoming=attack)
        for mode in ('manual', 'standard', 'free_and_paid'):
            trial = CatChoiceAudit.restore(raw)
            friend = trial.get_unit(ally.unit_id)
            protect = friend.get_skill('protection')
            initial_mana = int(mode == 'free_and_paid')
            friend.current_mana = initial_mana
            self.assertIsInstance(protect.extra_turn_use_provider(trial, friend), GiantProtectionAura)
            self.assertEqual(protect.mana_cost_for_payload(trial, friend, self.protect(friend)), 0)
            wall, cpu = time.perf_counter(), time.process_time()
            action = (ai.choose_chain_reaction(trial, friend, trial.reaction_snapshot_for(friend)['actions'], 'standard')
                      if mode == 'standard' else self.protect(friend))
            records[mode] = dict(action=action)
            atomic_json(Path('outcome.json'), records)
            self.assertEqual((action or {}).get('action_code'), 'protection')
            trial.perform_action(action)
            self.settle(trial)
            elapsed = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
            self.assertEqual((friend.current_hp, friend.current_mana, friend.protection_shields, protect.uses_this_turn),
                             (0.25, initial_mana, 1, 0))
            self.assertIsNone(protect.extra_turn_use_provider(trial, friend))
            records[mode].update(free_hp=friend.current_hp, free_mana=friend.current_mana)
            if mode == 'standard':
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(trial.all_units()),
                    samples_wall_cpu_ms=[elapsed], selection='标准AI正式响应零魔友军所获巨龙护卫',
                    verified_components=['GiantProtectionTrait'], action=action))
            if mode == 'free_and_paid':
                trial.perform_action(attack)
                self.settle(trial)
                self.assertEqual(friend.protection_shields, 0)
                trial.perform_action(attack)
                self.open_reaction(trial, friend)
                self.assertEqual(protect.mana_cost_for_payload(trial, friend, self.protect(friend)), 1)
                trial.perform_action(self.protect(friend))
                self.settle(trial)
                self.assertEqual((friend.current_hp, friend.current_mana, friend.protection_shields, protect.uses_this_turn),
                                 (0.25, 0, 1, 1))
                self.assertIsNone(protect.extra_turn_use_provider(trial, friend))
                records[mode].update(paid_hp=friend.current_hp, paid_mana=friend.current_mana)
            trial.perform_action({'type': 'end_turn'})
            self.settle(trial)
            self.assertEqual(trial.current_turn_unit().unit_id, second.unit_id)
            self.assertEqual(friend.protection_shields, 0)
            trial.perform_action(self.attacks(second, friend, 7, 7))
            self.open_reaction(trial, friend)
            trial.perform_action(self.protect(friend))
            self.settle(trial)
            self.assertEqual((friend.current_hp, friend.current_mana, protect.uses_this_turn), (0.25, 0, 0))
            records[mode].update(next_enemy_hp=friend.current_hp, next_enemy_mana=friend.current_mana)
        atomic_json(Path('outcome.json'), records)

    def aura_retreat_and_dragon_defeat(self):
        dragon, ally, enemy = create_hero('excel_r154', 1), create_hero('bard', 1), create_hero('excel_r102', 2)
        battle = self.make_board([(dragon, 5, 5), (ally, 7, 6), (enemy, 7, 5)], (ally, enemy, dragon))
        ally.current_mana = dragon.current_mana = 0
        dragon.current_hp = 0.25
        enemy.base_stats.attack = 10
        protect = ally.get_skill('protection')
        self.assertIsInstance(protect.extra_turn_use_provider(battle, ally), GiantProtectionAura)
        self.assertIsNone(enemy.get_skill('protection').extra_turn_use_provider(battle, enemy))
        self.assertIsNone(dragon.get_skill('protection').extra_turn_use_provider(battle, dragon))
        battle.perform_action(dict(type='move', unit_id=ally.unit_id, x=8, y=6))
        self.settle(battle)
        self.assertIsNone(protect.extra_turn_use_provider(battle, ally))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.perform_action(self.attacks(enemy, dragon, 6, 5))
        self.settle(battle)
        self.assertNotIn(dragon.unit_id, battle.units)
        self.assertFalse(any(isinstance(effect, GiantProtectionAura) and effect.dragon_id == dragon.unit_id
                             for effect in battle.field_effects))
        self.advance(battle, ally)
        battle.perform_action(dict(type='move', unit_id=ally.unit_id, x=7, y=6))
        self.settle(battle)
        self.assertIsNone(protect.extra_turn_use_provider(battle, ally))

    def choice_harden_survives_and_expires(self):
        giant, enemy = create_hero('excel_r154', 1), create_hero('bard', 2)
        battle = self.make_board([(giant, 5, 5), (enemy, 7, 5)], (giant, enemy))
        giant.current_hp, giant.current_mana = 0.75, 1
        enemy.base_stats.attack = 6
        giant.attacks_used = giant.attack_actions_per_turn()
        giant.normal_move_actions_used = giant.normal_move_actions_per_turn()
        breath = giant.get_skill('giant_remote_breath')
        breath.sync_turn_scope(battle)
        breath.uses_this_turn = 1
        giant.get_skill('giant_guard_roar').cooldown_remaining = 1
        giant.add_status(GiantRegenerationStatus(self_cast=True), source=giant)
        cast = dict(type='skill', unit_id=giant.unit_id, skill_code='harden')
        incoming = self.attacks(enemy, giant, 6, 5)
        self.save_board(battle, giant, '巨龙本轮已用免费吐息，只有1魔，下一名敌将的6攻威胁0.75血')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())

        def hit(board):
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertEqual(board.current_turn_unit().unit_id, enemy.unit_id)
            board.perform_action(incoming)
            self.settle(board)

        skipped = CatChoiceAudit.restore(raw)
        hit(skipped)
        self.assertNotIn(giant.unit_id, skipped.units)
        records = dict(incoming=incoming, skipped_survives=False)
        for mode in ('manual', 'standard'):
            trial = CatChoiceAudit.restore(raw)
            source = trial.get_unit(giant.unit_id)
            choice = cast if mode == 'manual' else ai.choose_turn_bundle_action(
                trial, list(trial.current_turn_bundle_units()), 'standard')[0]
            records[mode] = dict(action=choice)
            atomic_json(Path('outcome.json'), records)
            self.assertEqual(choice.get('skill_code'), 'harden')
            trial.perform_action(choice)
            self.settle(trial)
            self.assertEqual((source.stat('defense'), source.current_mana, source.get_status('变硬').duration), (6, 0, 2))
            with self.assertRaises(core.ActionError):
                trial.perform_action(cast)
            hit(trial)
            self.assertEqual(source.current_hp, 0.25)
            self.advance(trial, source)
            self.assertEqual((source.stat('defense'), source.get_status('变硬').duration), (6, 1))
            self.assertGreaterEqual(source.current_mana, 1)
            with self.assertRaises(core.ActionError):
                trial.perform_action(cast)
            trial.perform_action({'type': 'end_turn'})
            self.settle(trial)
            self.advance(trial, source)
            self.assertEqual(source.stat('defense'), 5)
            self.assertFalse(source.has_status('变硬'))
            self.assertTrue(source.get_skill('harden').can_use(trial, source, cast)[0])
            records[mode].update(survives=True, defense_after=source.stat('defense'))
        atomic_json(Path('outcome.json'), records)
