"""R160 formal action resets and standard AI's choice to pay a permanent stat."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class DeadSoulSacrifice(GreatGodChoices):
    code = 'forbidden_magus_sin'
    stats = ('attack', 'defense', 'speed', 'attack_range')

    def fixture(self):
        actor = create_hero('excel_r160', 1)
        enemy = create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 3, 5), (enemy, 6, 5)], (actor, enemy))
        enemy.max_health = enemy.current_hp = 2
        enemy.base_stats.defense = 0
        return battle, actor, enemy

    def perform(self, battle, payload):
        battle.perform_action(payload)
        self.settle(battle)

    def sacrifice(self, actor, option):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=self.code, option_code=option)

    def move(self, actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    def reset_attack_free_choice(self):
        self.compare_attack_reset(consume_machine_gun=True)

    def saves_stat_if_free_attack_exists(self):
        self.compare_attack_reset(consume_machine_gun=False)

    def compare_attack_reset(self, *, consume_machine_gun):
        battle, actor, enemy = self.fixture()
        actor.current_mana = 0
        enemy.current_mana = 0
        attack = dict(type='attack', unit_id=actor.unit_id, target_unit_id=enemy.unit_id)
        self.perform(battle, self.move(actor, 4, 5))
        gun = dict(type='skill', unit_id=actor.unit_id, skill_code='machine_gun',
                   cells=[core.Position(x, 5).to_dict() for x in range(5, 8)])
        if consume_machine_gun:
            enemy.shields = 1
            self.perform(battle, gun)
            self.assertEqual((actor.get_skill('machine_gun').uses_this_turn,
                              enemy.current_hp, enemy.total_shields()), (1, 2, 0))
        self.perform(battle, attack)
        self.assertEqual((enemy.current_hp, actor.attacks_used, actor.normal_move_actions_used), (1, 1, 1))
        with self.assertRaises(core.ActionError):
            battle.perform_action(attack)
        self.save_board(battle, actor, '本人已实际普攻及移动，相距两格的敌军还剩1血。付出一项能力能再次攻击并击破',
                        target=enemy.unit_id, machine_gun_already_spent=consume_machine_gun)

        def finish(board, action):
            source = board.get_unit(actor.unit_id)
            self.assertEqual(action.get('skill_code'), self.code)
            stat, reset = action['option_code'].split('|')
            self.assertIn(stat, self.stats)
            self.assertEqual(reset, 'attack')
            before = {name: source.stat(name) for name in self.stats}
            self.perform(board, action)
            after = {name: source.stat(name) for name in self.stats}
            self.assertEqual(after, {name: value - (name == stat) for name, value in before.items()})
            self.assertEqual((source.attacks_used, source.normal_move_actions_used, source.current_mana), (0, 1, 0))
            self.perform(board, attack)
            self.assertNotIn(enemy.unit_id, board.units)
            self.assertEqual(source.attacks_used, 1)
            return dict(stat=stat, before=before, after=after, finished=enemy.unit_id)

        manual = self.sacrifice(actor, 'speed|attack')
        manual_result = finish(battle, manual)
        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        record = dict(manual=manual, manual_result=manual_result, standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        if consume_machine_gun:
            record['standard_result'] = finish(restored, chosen)
        else:
            self.assertEqual(chosen.get('skill_code'), 'machine_gun')
            source = restored.get_unit(actor.unit_id)
            before = {name: source.stat(name) for name in self.stats}
            self.perform(restored, chosen)
            self.assertNotIn(enemy.unit_id, restored.units)
            self.assertEqual({name: source.stat(name) for name in self.stats}, before)
            self.assertEqual(source.get_skill(self.code).uses_this_battle, 0)
            record['standard_result'] = dict(before=before, after=before, finished=enemy.unit_id)
        atomic_json(Path('outcome.json'), record)

    def reset_move_and_hold_floor(self):
        battle, actor, enemy = self.fixture()
        initial_mana = actor.current_mana
        initial_capacity = actor.max_mana()
        range_payment = self.sacrifice(actor, 'attack_range|move')
        with self.assertRaises(core.ActionError):
            battle.perform_action(range_payment)
        self.perform(battle, self.move(actor, 4, 5))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.move(actor, 4, 6))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.sacrifice(actor, 'mana|move'))
        self.assertEqual((actor.stat('attack_range'), actor.normal_move_actions_used), (2, 1))
        self.perform(battle, range_payment)
        self.assertEqual((actor.stat('attack_range'), actor.move_used, actor.normal_move_actions_used,
                          actor.normal_move_steps_used, actor.attacks_used), (1, False, 0, 0, 0))
        self.perform(battle, self.move(actor, 4, 6))
        with self.assertRaises(core.ActionError):
            battle.perform_action(range_payment)
        self.assertEqual((actor.stat('attack_range'), actor.normal_move_actions_used), (1, 1))
        self.perform(battle, self.sacrifice(actor, 'defense|move'))
        self.perform(battle, self.move(actor, 4, 7))
        self.assertEqual((actor.stat('defense'), actor.stat('attack_range')), (2, 1))
        self.assertEqual((actor.current_mana, actor.max_mana()), (initial_mana, initial_capacity))
        battle.perform_action({'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), enemy)
        self.assertIsNone(battle.pending_damage_choice)
        battle.perform_action({'type': 'end_turn'})
        self.assertIsNotNone(battle.pending_damage_choice)
        battle.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='decline'))
        self.assertEqual((actor.stat('defense'), actor.stat('attack_range')), (2, 1))
        self.assertEqual(actor.get_skill(self.code).uses_this_battle, 2)
