"""R151 spear declarations, targets and attached effects."""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from hero_audit_l_mobility import LMobility
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.foundation import NaturalRecoveryTrait, PermanentMagicImmunityTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LSpears(LMobility):
    compare = GreatGodChoices.compare

    def spears_can_hit_an_ally(self):
        actor, ally, enemy = (create_hero('excel_r151', 1), create_hero('bard', 1), create_hero('bard', 2))
        battle = self.make_board([(actor, 4, 4), (ally, 5, 4), (enemy, 4, 5)], (actor, enemy, ally))
        ally.max_health = ally.current_hp = 12
        ally.current_mana = 3
        ally.base_stats.defense = 2
        action = {'type': 'skill', 'unit_id': actor.unit_id, 'target_unit_id': ally.unit_id}
        red = actor.get_skill('red_spear')
        self.assertIn(ally.unit_id, red.preview(battle, actor)['target_unit_ids'])
        battle.perform_action(action | {'skill_code': red.code})
        self.settle(battle)
        self.assertEqual((ally.current_hp, ally.current_mana), (11, 0))
        gold = actor.get_skill('cursed_gold_spear')
        self.assertIn(ally.unit_id, gold.preview(battle, actor)['target_unit_ids'])
        battle.perform_action(action | {'skill_code': gold.code})
        self.settle(battle)
        self.assertEqual(ally.current_hp, 10)
        self.assertTrue(ally.cannot_heal)

    def red_shield_and_cooldown(self):
        battle, actor, enemy = self.duel()
        enemy.traits.append(PermanentMagicImmunityTrait().bind(enemy))
        enemy.current_mana = 4
        enemy.shields = 1
        actor.get_skill('cursed_gold_spear').uses_this_battle = 1
        actor.attacks_used = actor.attack_actions_per_turn()
        action = {'type': 'skill', 'unit_id': actor.unit_id, 'target_unit_id': enemy.unit_id, 'skill_code': 'red_spear'}

        def play(board, choice):
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            skill = source.get_skill('red_spear')
            before_mana = source.current_mana
            self.assertEqual(choice['target_unit_id'], target.unit_id)
            board.perform_action(choice)
            self.settle(board)
            self.assertLess(target.current_hp, 12)
            self.assertTrue(target.magic_immunity)
            self.assertEqual((target.current_mana, target.total_shields()), (0, 0))
            self.assertEqual(source.current_mana, min(source.max_mana(), before_mana + 1))
            for _ in range(2):
                with self.assertRaises(core.ActionError):
                    board.perform_action(action)
                board.perform_action({'type': 'end_turn'})
                self.settle(board)
                self.advance(board, source)
            hp = target.current_hp
            board.perform_action(action)
            self.settle(board)
            self.assertLess(target.current_hp, hp)
            return dict(target_hp=target.current_hp, target_mana=target.current_mana, target_shields=target.total_shields())

        self.compare(battle, actor, '邻接有盾魔免敌将还剩四魔，优先用破魔红枪清空资源', action, play)

    def gold_dodge_and_healing(self):
        battle, actor, enemy = self.duel()
        actor.get_skill('red_spear').cooldown_remaining = 1
        enemy.traits.extend([NaturalRecoveryTrait().bind(enemy), PermanentMagicImmunityTrait().bind(enemy)])
        enemy.current_hp = 8
        enemy.dodge_charges = 1
        enemy.current_mana = 0
        actor.current_mana = 0
        actor.attacks_used = actor.attack_actions_per_turn()
        action = {'type': 'skill', 'unit_id': actor.unit_id, 'target_unit_id': enemy.unit_id, 'skill_code': 'cursed_gold_spear'}

        def play(board, choice):
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            self.assertEqual(choice['target_unit_id'], target.unit_id)
            board.perform_action(choice)
            self.settle(board)
            self.assertLess(target.current_hp, 8)
            self.assertEqual(target.dodge_charges, 1)
            self.assertTrue(target.magic_immunity)
            self.assertTrue(target.cannot_heal)
            self.assertEqual(source.current_mana, 1)
            self.assertEqual(source.get_skill('cursed_gold_spear').uses_this_battle, 1)
            hp = target.current_hp
            for _ in range(2):
                with self.assertRaises(core.ActionError):
                    board.perform_action(action)
                board.perform_action({'type': 'end_turn'})
                self.settle(board)
                self.advance(board, target)
                self.assertEqual(target.current_hp, hp)
                self.assertTrue(target.cannot_heal)
                board.perform_action({'type': 'end_turn'})
                self.settle(board)
                self.advance(board, source)
            return dict(hp=target.current_hp, dodge=target.dodge_charges, heal_locked=target.cannot_heal)

        self.compare(battle, actor, '残血机动敌将有回避和自然回复，金枪可越过回避并封治疗', action, play)

    def gold_is_stopped_by_shield(self):
        battle, actor, enemy = self.duel()
        actor.current_mana = 0
        enemy.dodge_charges = 1
        enemy.shields = 1
        battle.perform_action({'type': 'skill', 'unit_id': actor.unit_id, 'target_unit_id': enemy.unit_id,
                               'skill_code': 'cursed_gold_spear'})
        self.settle(battle)
        self.assertEqual((enemy.current_hp, enemy.total_shields(), enemy.dodge_charges, actor.current_mana), (12, 0, 1, 0))
        self.assertFalse(enemy.cannot_heal)

    def gold_lock_after_repair(self):
        actor, target, factory = (
            create_hero('excel_r151', 1), create_hero('excel_r221', 2), create_hero('excel_r222', 2))
        battle = self.make_board([(actor, 4, 4), (target, 5, 4), (factory, 7, 4)], (actor, factory, target))
        target.max_health = target.current_hp = 12
        target.base_stats.defense = 2
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'target_unit_id': target.unit_id}
        battle.perform_action(cast | {'skill_code': 'cursed_gold_spear'})
        self.settle(battle)
        self.assertTrue(target.has_status('金枪禁疗') and target.cannot_heal)
        target.current_hp = 0.125
        battle.perform_action({'type': 'attack', 'unit_id': actor.unit_id, 'target_unit_id': target.unit_id})
        self.settle(battle)
        self.assertNotIn(target.unit_id, battle.units)
        self.assertIn(target, battle.destroyed_units)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), factory)
        battle.perform_action({'type': 'skill', 'unit_id': factory.unit_id, 'skill_code': 'electronic_repair',
                               'revive_unit_id': target.unit_id, 'x': 6, 'y': 4})
        self.settle(battle)
        self.assertIs(battle.get_unit(target.unit_id), target)
        self.assertTrue(target.alive)
        self.assertEqual(target.current_hp, target.max_health)
        self.assertEqual(target.has_status('金枪禁疗'), target.cannot_heal)
        atomic_json(Path('outcome.json'), dict(gold_lock_when_back=target.cannot_heal, hp=target.current_hp,
                                               same_unit=True, defeated_between=True))
