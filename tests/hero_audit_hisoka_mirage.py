"""R156 马戏幻影的出招、共魔、到期和敌轮正式用例。"""

import random
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from test_r156_completion import R156Completion
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.hisoka_completion import HisokaMirageLink, HisokaMirageUnit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


MIRAGE = 'hisoka_circus_mirage'
STICK = 'hisoka_stick'
POKER = 'hisoka_poker_bomb'
SHENSU = 'shensu'


class HisokaMirageAudit(GreatGodChoices):
    @staticmethod
    def skill_action(actor, code, **payload):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code, **payload)

    def play(self, battle, action):
        battle.perform_action(action)
        R156Completion.settle(battle)

    def mirage(self, battle):
        copies = [unit for unit in battle.all_units() if isinstance(unit, HisokaMirageUnit) and unit.alive]
        self.assertEqual(len(copies), 1)
        return copies[0]

    def turn_count(self, battle):
        links = [effect for effect in battle.field_effects if isinstance(effect, HisokaMirageLink)]
        self.assertEqual(len(links), 1)
        return links[0].owner_turn_ends

    def seek_chain_reactor(self, battle, actor):
        while battle.pending_chain is not None:
            if battle.pending_chain.current_unit_id() == actor.unit_id:
                return battle.pending_chain.queued_action
            battle.perform_action({'type': 'chain_skip'})
        self.fail(f'{actor.name} 没有获得真实连锁窗口')

    def copy_and_shared_usage(self):
        actor = create_hero('excel_r156', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 7, 5)], (actor, enemy))
        actor.current_hp, actor.current_mana = 0.75, 2
        action = self.skill_action(actor, MIRAGE, x=6, y=6)
        self.save_board(battle, actor, '西索在合法范内复制，复制前已使用粘着力，双方可实际消耗同一魔池')
        self.play(battle, self.skill_action(actor, STICK, target_unit_id=enemy.unit_id))
        self.assertEqual((actor.get_skill(STICK).uses_this_turn, actor.get_skill(STICK).uses_this_battle), (1, 1))
        for invalid in (self.skill_action(actor, MIRAGE, x=7, y=5), self.skill_action(actor, MIRAGE, x=9, y=5)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(invalid)
        self.play(battle, action)
        reflection = self.mirage(battle)
        self.assertEqual({actor.position, reflection.position}, {core.Position(5, 5), core.Position(6, 6)})
        self.assertEqual((reflection.name, reflection.current_hp, reflection.current_mana,
                          reflection.race, reflection.player_id), (actor.name, 0.75, 2, actor.race, actor.player_id))
        self.assertEqual(set(reflection.skill_map()), set(actor.skill_map()))
        self.assertEqual([trait.name for trait in reflection.traits], [trait.name for trait in actor.traits])
        self.assertIn(reflection, battle.current_turn_bundle_units())
        self.assertEqual((reflection.get_skill(STICK).uses_this_turn,
                          reflection.get_skill(STICK).uses_this_battle), (1, 1))
        self.assertIsNot(reflection.get_skill(STICK), actor.get_skill(STICK))
        self.assertEqual(reflection.get_skill(MIRAGE).cooldown_remaining, 3)
        for invalid in (self.skill_action(reflection, STICK, target_unit_id=enemy.unit_id),
                        self.skill_action(reflection, MIRAGE, x=7, y=7)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(invalid)

        self.play(battle, self.skill_action(reflection, SHENSU))
        self.assertEqual((actor.current_mana, reflection.current_mana), (1, 1))
        self.assertEqual((actor.get_skill(SHENSU).uses_this_turn,
                          reflection.get_skill(SHENSU).uses_this_turn), (0, 1))
        self.play(battle, self.skill_action(actor, SHENSU))
        self.assertEqual((actor.current_mana, reflection.current_mana), (0, 0))
        self.assertEqual((actor.get_skill(SHENSU).uses_this_turn,
                          reflection.get_skill(SHENSU).uses_this_turn), (1, 1))
        self.advance(battle, actor)
        self.assertEqual((actor.get_skill(SHENSU).uses_this_turn,
                          reflection.get_skill(SHENSU).uses_this_turn), (0, 0))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill_action(reflection, SHENSU))
        self.play(battle, self.skill_action(reflection, POKER, target_unit_id=enemy.unit_id))
        self.assertTrue(enemy.has_status('扑克炸弹封被动'))
        self.assertEqual((actor.get_skill(POKER).uses_this_battle,
                          reflection.get_skill(POKER).uses_this_battle), (0, 1))
        atomic_json(Path('outcome.json'), dict(action=action, created=reflection.unit_id,
                    cloned_sticky_uses=[1, 1], shared_mana_after_each_payment=[1, 0],
                    copy_poker_uses=1, original_poker_uses=0, hp=reflection.current_hp))

    def third_turn_choice_preserves_mirage_and_current_mana(self):
        actor = create_hero('excel_r156', 1)
        ally = create_hero('bard', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (ally, 10, 5), (enemy, 8, 5)], (actor, ally, enemy))
        actor.current_mana = 3
        self.save_board(battle, actor, '三次本体轮末后选择毁掉弱本体，较强幻影保留当前共用魔并接手轮序')
        self.play(battle, self.skill_action(actor, MIRAGE, x=6, y=6))
        reflection = self.mirage(battle)
        self.play(battle, self.skill_action(reflection, SHENSU))
        self.play(battle, self.skill_action(actor, SHENSU))
        actor.current_hp = 0.25
        reflection.current_hp = 1
        survivor_position = reflection.position
        self.assertEqual((actor.current_mana, reflection.current_mana), (1, 1))
        for owner_end in (1, 2):
            self.play(battle, {'type': 'end_turn'})
            self.assertIsNone(battle.pending_damage_choice)
            self.assertIs(battle.current_turn_unit(), ally)
            self.assertEqual(self.turn_count(battle), owner_end)
            self.play(battle, {'type': 'end_turn'})
            self.assertIsNone(battle.pending_damage_choice)
            self.assertIs(battle.current_turn_unit(), enemy)
            self.assertEqual(self.turn_count(battle), owner_end)
            self.play(battle, {'type': 'end_turn'})
            self.assertIsNone(battle.pending_damage_choice)
            self.assertIs(battle.current_turn_unit(), actor)
            self.assertEqual(self.turn_count(battle), owner_end)

        battle.perform_action({'type': 'end_turn'})
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_unit_selection', actor.unit_id))
        self.assertEqual(set(prompt['options']), {actor.unit_id, reflection.unit_id})
        self.assertTrue(actor.alive and reflection.alive)
        manual = dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=actor.unit_id)
        counters = core._id_counter.peek(), base._unit_counter.peek()
        before_choice = snapshots.dumps((battle, actor.unit_id, {}, random.getstate(), counters))

        def choose_and_check(board, choice):
            self.play(board, choice)
            self.assertNotIn(actor.unit_id, board.units)
            survivor = board.get_unit(reflection.unit_id)
            self.assertTrue(survivor.alive)
            self.assertEqual(survivor.current_mana, 1)
            self.assertEqual(survivor.position, survivor_position)
            self.assertEqual(survivor.current_hp, 1)
            self.assertFalse(any(isinstance(effect, HisokaMirageLink) for effect in board.field_effects))
            self.advance(board, survivor)
            self.assertIs(board.current_turn_unit(), survivor)
            self.play(board, self.skill_action(survivor, SHENSU))
            self.assertEqual(survivor.current_mana, 0)
            return dict(survivor=survivor.unit_id, hp=survivor.current_hp, mana_at_expiry=1,
                        mana_after_own_skill=survivor.current_mana, next_turn=survivor.unit_id)

        manual_result = choose_and_check(battle, manual)
        restored = CatChoiceAudit.restore(before_choice)
        standard = ai.choose_damage_choice_action(restored)
        self.assertEqual(standard['target_unit_id'], actor.unit_id)
        standard_result = choose_and_check(restored, standard)
        self.assertEqual(manual_result, standard_result)
        atomic_json(Path('outcome.json'), dict(expiry_owner_end=3, choice_live_units=31,
                    manual=manual, manual_result=manual_result, standard_choice=standard,
                    standard_result=standard_result))

    def off_turn_copy_and_free_skill_timing(self):
        actor = create_hero('excel_r156', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 7, 5)], (actor, enemy))
        actor.current_mana = 0
        enemy.base_attack_actions_per_turn = 2
        self.save_board(battle, actor, '敌将有两次普攻，西索无魔，先在连锁复制，再由分身免费封敌被动')
        self.advance(battle, enemy)
        self.assertEqual(actor.get_skill(MIRAGE).timing, 'instant')
        for skill in (SHENSU, 'fly_leap'):
            self.assertEqual(actor.get_skill(skill).timing, 'active')
            self.assertFalse(actor.get_skill(skill).can_use(battle, actor)[0])
        battle.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=actor.unit_id))
        first = self.seek_chain_reactor(battle, actor)
        action = dict(type='chain_react', unit_id=actor.unit_id, action_code=MIRAGE, x=6, y=6)
        self.assertTrue(actor.get_skill(MIRAGE).can_react_with_payload(battle, actor, first, action)[0])
        self.play(battle, action)
        reflection = self.mirage(battle)
        self.assertEqual((actor.current_mana, reflection.current_mana), (0, 0))
        self.assertEqual((actor.get_skill(POKER).timing, reflection.get_skill(POKER).timing), ('instant', 'instant'))
        self.assertEqual((actor.get_skill(POKER).uses_this_turn, reflection.get_skill(POKER).uses_this_turn), (0, 0))
        self.assertEqual(reflection.get_skill(MIRAGE).cooldown_remaining, 3)

        battle.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=reflection.unit_id))
        second = self.seek_chain_reactor(battle, reflection)
        free_skill = dict(type='chain_react', unit_id=reflection.unit_id, action_code=POKER,
                          target_unit_id=enemy.unit_id)
        self.assertTrue(reflection.get_skill(POKER).can_react_with_payload(battle, reflection, second, free_skill)[0])
        self.play(battle, free_skill)
        self.assertTrue(enemy.has_status('扑克炸弹封被动'))
        self.assertEqual((actor.current_mana, reflection.current_mana), (0, 0))
        self.assertEqual((actor.get_skill(POKER).uses_this_turn, reflection.get_skill(POKER).uses_this_turn), (0, 1))
        self.assertFalse(reflection.get_skill(POKER).can_use(battle, reflection)[0])
        self.assertEqual(self.turn_count(battle), 0)
        self.advance(battle, actor)
        self.assertEqual(self.turn_count(battle), 0)
        self.assertEqual((actor.get_skill(POKER).timing, reflection.get_skill(POKER).timing), ('active', 'active'))
        self.assertEqual(reflection.get_skill(POKER).uses_this_turn, 0)
        self.assertTrue(reflection.get_skill(POKER).can_use(battle, reflection)[0])
        self.assertEqual(reflection.get_skill(MIRAGE).cooldown_remaining, 3)
        atomic_json(Path('outcome.json'), dict(off_turn_placement=action, free_response=free_skill,
                    mana_after_responses=0, copied_uses=[0, 1], resets_to_active=True,
                    owner_turn_ends_due_to_enemy_turn=0))

    def standard_places_profitable_copy(self):
        actor = create_hero('excel_r156', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 9, 5)], (actor, enemy))
        for unit in battle.all_units():
            if unit is not actor:
                unit.base_stats.attack_range = 1
        enemy.magic_immunity = True
        actor.current_mana = 0
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        control = self.skill_action(actor, MIRAGE, x=7, y=5)

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            opposing = board.get_unit(enemy.unit_id)
            self.play(board, action)
            reflection = self.mirage(board)
            self.assertEqual({source.position, reflection.position},
                             {core.Position(5, 5), core.Position(action['x'], action['y'])})
            distances = sorted(board.distance_between_units(unit, opposing) for unit in (source, reflection))
            self.assertEqual(distances, [2, 4])
            self.assertGreater(distances[0], opposing.targeting_range())
            self.assertEqual((source.current_mana, reflection.current_mana), (0, 0))
            self.assertIn(reflection, board.current_turn_bundle_units())
            return dict(copy=reflection.unit_id, ready=reflection.turn_ready, enemy_distances=distances,
                        enemy_in_basic_range=False, shared_mana=0)

        self.compare(battle, actor, '对魔免近战敌将缩短距离并避开范1，手动和标准 AI 允许等效落格', control, play)
