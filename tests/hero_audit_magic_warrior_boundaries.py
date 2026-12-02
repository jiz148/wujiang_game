"""R158 actual recipient, hidden target, and saving a temporary buff."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MagicWarriorBoundaries(GreatGodChoices):
    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def protects_and_enhances_mounted_recipient(self):
        actor, mount, foe = (create_hero(code, side) for code, side in (
            ('excel_r158', 1), ('elite_soldier', 1), ('bard', 2)))
        mount.is_mount, mount.mount_owner_id = True, actor.unit_id
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        battle = self.make_board([(actor, 6, 5), (mount, 5, 5), (foe, 5, 4)],
                                 (actor, foe))
        battle.set_mounted_state(actor, mount)
        mount.max_health, mount.current_hp = 2, 0.25
        mount.current_mana, actor.current_mana = 0, 1
        foe.base_stats.attack = 10
        seal = actor.get_skill('martial_god_seal')
        self.assertEqual(seal.preview(battle, actor)['target_unit_ids'], [mount.unit_id])
        original = mount.stat('defense')
        self.play(battle, dict(type='skill', unit_id=actor.unit_id, skill_code=seal.code))
        self.assertTrue(mount.has_status('魔界武神之印'))
        self.assertFalse(actor.has_status('魔界武神之印'))
        self.assertEqual((mount.current_hp, mount.stat('defense'), mount.current_mana),
                         (0.75, original + 2, 0))
        self.play(battle, {'type': 'end_turn'})
        attack = dict(type='attack', unit_id=foe.unit_id, target_unit_id=mount.unit_id)
        battle.perform_action(attack)
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != actor.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        control = dict(type='chain_react', unit_id=actor.unit_id,
                       action_code='protection', target_unit_id=mount.unit_id)
        self.play(battle, control)
        self.assertEqual((mount.current_hp, mount.protection_shields, actor.current_mana), (0.75, 1, 0))
        self.assertEqual(actor.protection_shields, 0)
        self.play(battle, {'type': 'end_turn'})
        self.assertEqual((mount.stat('defense'), mount.protection_shields), (original, 0))

    def slash_mount_once_and_hidden_still_hit(self):
        warrior, rider, mount, hidden = (create_hero(code, side) for code, side in (
            ('excel_r158', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('dark_human', 2)))
        mount.is_mount, mount.mount_owner_id = True, rider.unit_id
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        battle = self.make_board([(warrior, 1, 5), (rider, 3, 5), (mount, 2, 5), (hidden, 5, 5)],
                                 (hidden, warrior, rider))
        battle.set_mounted_state(rider, mount)
        for unit in (mount, rider, hidden):
            unit.max_health = unit.current_hp = 12
            unit.base_stats.defense = 5
        self.play(battle, dict(type='skill', unit_id=hidden.unit_id, skill_code='stealth'))
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), warrior)
        self.assertTrue(hidden.is_stealthed())
        skill = warrior.get_skill('hell_slash')
        self.assertNotIn(hidden.unit_id, skill.preview(battle, warrior)['target_unit_ids'])
        self.play(battle, dict(type='skill', unit_id=warrior.unit_id, skill_code=skill.code,
                               cells=[dict(x=x, y=5) for x in range(2, 12)]))
        self.assertEqual((mount.current_hp, rider.current_hp, hidden.current_hp), (11.75, 12, 11.875))

    def standard_saves_seal_in_empty_window(self):
        actor, foe = create_hero('excel_r158', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 1, 1), (foe, 14, 8)], (actor, foe))
        for unit in battle.enemy_units(actor.player_id):
            unit.magic_immunity = True
        actor.current_hp, actor.current_mana = actor.max_health, actor.max_mana()
        self.save_board(battle, actor, '满血满魔，无敌人能在这轮的短增幅内被命中')
        seal = actor.get_skill('martial_god_seal')
        control = dict(type='skill', unit_id=actor.unit_id, skill_code=seal.code)
        self.play(battle, control)
        self.assertEqual((actor.current_hp, actor.current_mana, seal.cooldown_remaining),
                         (actor.max_health, 3, 2))
        board = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        source = board.get_unit(actor.unit_id)
        chosen, _ = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
        self.assertNotEqual(chosen.get('skill_code'), seal.code)
        self.play(board, chosen)
        self.assertEqual(source.get_skill(seal.code).uses_this_battle, 0)
        atomic_json(Path('outcome.json'), dict(manual=control, standard_choice=chosen, standard_battle_uses=0))
