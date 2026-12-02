"""R152 magic shield through formal incoming attacks and skills."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MindShieldAudit(GreatGodAudit):
    def incoming_board(self, enemy_code, enemy_cell, attack):
        actor, ally, enemy = (create_hero('excel_r152', 1), create_hero('bard', 1), create_hero(enemy_code, 2))
        battle = self.make_board([(actor, 5, 5), (ally, 6, 5), (enemy, *enemy_cell)], (enemy, actor, ally))
        actor.current_mana = 2
        enemy.base_stats.attack = attack
        return battle, actor, ally, enemy

    def shield_option(self, battle, actor):
        for _ in range(30):
            self.assertIsNotNone(battle.pending_chain)
            if battle.pending_chain.current_unit_id() == actor.unit_id:
                break
            battle.perform_action({'type': 'chain_skip'})
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        options = battle.reaction_snapshot_for(actor)['actions']
        return next(option for option in options if option['action_code'] == 'magic_shield')

    @staticmethod
    def shield(actor, *targets):
        return dict(type='chain_react', unit_id=actor.unit_id, action_code='magic_shield',
                    target_unit_ids=[target.unit_id for target in targets])

    def magic_shield_free_choice(self):
        battle, actor, ally, enemy = self.incoming_board('excel_r102', (6, 4), 10)
        ally.current_hp = 0.25
        incoming = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id)
        battle.perform_action(incoming)
        option = self.shield_option(battle, actor)
        self.assertEqual(set(option['preview']['target_unit_ids']), {ally.unit_id})
        self.assertEqual(actor.get_skill('magic_shield').chain_speed, 2)
        self.save_board(battle, actor, '真实敌方普攻威胁0.25血的邻接友军，精神力恶魔可用魔盾', target=ally.unit_id)
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertNotIn(ally.unit_id, skipped.units)

        results = dict(incoming=incoming)
        for mode in ('manual', 'standard'):
            trial = CatChoiceAudit.restore(raw)
            source, friend = trial.get_unit(actor.unit_id), trial.get_unit(ally.unit_id)
            action = self.shield(source, friend) if mode == 'manual' else ai.choose_chain_reaction(
                trial, source, trial.reaction_snapshot_for(source)['actions'], 'standard')
            results[mode] = dict(action=action)
            atomic_json(Path('outcome.json'), results)
            self.assertIsNotNone(action)
            self.assertEqual(action.get('action_code'), 'magic_shield')
            self.assertEqual(trial.payload_target_unit_ids(action), [ally.unit_id])
            trial.perform_action(action)
            self.settle(trial)
            self.assertEqual((friend.current_hp, source.current_mana, friend.temporary_shields), (0.25, 1, 0))
            self.assertFalse(friend.magic_immunity)
            results[mode].update(target_hp=friend.current_hp, caster_mana=source.current_mana,
                                 target_temporary_shields=friend.temporary_shields, target_magic_immunity=False)
        atomic_json(Path('outcome.json'), results)

    def area_shield_single_target(self):
        area, source, friend, attacker = self.incoming_board('excel_r102', (4, 5), 6)
        source.max_health = source.current_hp = friend.max_health = friend.current_hp = 8
        area.perform_action(dict(type='skill', unit_id=attacker.unit_id, skill_code='pierce',
                                 cells=[source.position.to_dict(), friend.position.to_dict()]))
        option = self.shield_option(area, source)
        self.assertEqual(set(option['preview']['target_unit_ids']), {source.unit_id, friend.unit_id})
        self.assertEqual(source.current_mana, 2)
        double = self.shield(source, source, friend)
        atomic_json(Path('outcome.json'), dict(queued_targets=area.pending_chain.queued_action.target_unit_ids,
                                               attempted=double, caster_mana=source.current_mana))
        with self.assertRaises(ActionError):
            area.perform_action(double)
        self.assertEqual(source.current_mana, 2)
        area.perform_action(self.shield(source, friend))
        self.settle(area)
        self.assertEqual((friend.current_hp, source.current_mana, friend.temporary_shields), (8, 1, 0))
        self.assertFalse(friend.magic_immunity)
        self.assertLess(source.current_hp, 8)
        atomic_json(Path('outcome.json'), dict(two_targets_rejected=True, attempted=double, caster_hp=source.current_hp,
                                               target_hp=friend.current_hp, caster_mana=source.current_mana))

    def piercing_shield_response(self):
        piercing, source, friend, lancer = self.incoming_board('excel_r151', (6, 4), 4)
        friend.max_health = friend.current_hp = 8
        friend.shields = 1
        piercing.perform_action(dict(type='skill', unit_id=lancer.unit_id, skill_code='red_spear',
                                     target_unit_id=friend.unit_id))
        option = self.shield_option(piercing, source)
        self.assertIn(friend.unit_id, option['preview']['target_unit_ids'])
        self.assertEqual(friend.shields, 1)
        piercing.perform_action(self.shield(source, friend))
        self.settle(piercing)
        self.assertLess(friend.current_hp, 8)
        self.assertEqual((source.current_mana, friend.temporary_shields), (1, 0))
        self.assertFalse(friend.magic_immunity)
        atomic_json(Path('outcome.json'), dict(target_hp=friend.current_hp, ordinary_shields=friend.shields,
                                               temporary_shields=friend.temporary_shields, caster_mana=source.current_mana))
