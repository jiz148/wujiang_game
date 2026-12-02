"""R183 formal Burst and Justice choices, turn clocks, and evasion receipts."""

from pathlib import Path

from hero_audit_iro_eye_choices import IroEyeChoices
from wujiang.tactical.engine import core
from wujiang.tactical.engine.army import army_slot_id
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class NizoBuffAudit(IroEyeChoices):
    burst = 'nizo_burst'
    justice = 'nizo_justice'
    burst_status = '六武冢的爆发'
    justice_status = '六武冢的正义执行'

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    @staticmethod
    def moves_left(actor):
        return actor.normal_move_actions_per_turn() - actor.normal_move_actions_used

    @staticmethod
    def stats(actor):
        return tuple(actor.stat(stat) for stat in ('attack', 'defense', 'speed'))

    def standard_bursts_for_a_real_kill_and_keeps_defense_through_enemy_hero(self):
        actor, target, enemy, ally, army = (create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('bard', 2), ('bard', 2), ('bard', 1), ('strategy_infantry', 2)))
        board = self.allied_board(actor, [(actor, 4, 5), (target, 9, 5), (enemy, 11, 5),
                                          (ally, 4, 8), (army, 15, 15)], (enemy, actor, ally))
        self.advance(board, actor)
        actor.current_hp = actor.max_health = 12
        actor.current_mana = target.current_mana = enemy.current_mana = 0
        enemy.base_stats.attack = 5
        target.base_stats.defense, target.current_hp = 4, 0.75
        self.assertEqual(self.stats(actor), (4, 4, 3))
        self.assertIn(army_slot_id(2), board.turn_order_unit_ids)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(actor, 8, 5))
        self.save_board(board, actor, '无爆发不能走到击破点；自己的回合之后有友军、敌方军队及真实敌方英雄。')
        outcomes = {}
        for mode in ('manual', 'standard'):
            world = board if mode == 'manual' else self.restore()
            owner, weak, foe, friend = (world.get_unit(unit.unit_id) for unit in (actor, target, enemy, ally))
            chosen = self.skill(owner, self.burst) if mode == 'manual' else ai.choose_turn_bundle_action(
                world, world.current_turn_bundle_units(), 'standard')[0]
            outcomes[mode] = dict(action=chosen)
            atomic_json(Path('outcome.json'), outcomes)
            self.assertEqual(chosen.get('skill_code'), self.burst)
            self.play(world, chosen)
            burst = owner.get_skill(self.burst)
            self.assertEqual((self.stats(owner), owner.current_mana, burst.cooldown_remaining), ((5, 5, 4), 0, 3))
            with self.assertRaises(core.ActionError):
                world.perform_action(chosen)
            self.assertLess(world.damage_rule.calculate_damage(4, weak.stat('defense')), weak.current_hp)
            self.play(world, self.move(owner, 8, 5))
            self.play(world, self.attack(owner, weak))
            self.assertNotIn(weak.unit_id, world.units)
            self.advance(world, friend)
            self.assertEqual((self.stats(owner), burst.cooldown_remaining), ((5, 5, 4), 2))
            before_army = world.turn_number
            self.advance(world, foe)
            self.assertGreaterEqual(world.turn_number - before_army, 2)
            self.assertEqual((self.stats(owner), burst.cooldown_remaining), ((5, 5, 4), 2))
            before_hp = owner.current_hp
            damage = world.damage_rule.calculate_damage(foe.stat('attack'), 5)
            self.assertLess(damage, world.damage_rule.calculate_damage(foe.stat('attack'), 4))
            self.play(world, self.attack(foe, owner))
            self.assertEqual(owner.current_hp, before_hp - damage)
            self.advance(world, owner)
            self.assertFalse(owner.has_status(self.burst_status))
            self.assertEqual(self.stats(owner), (4, 4, 3))
            for remaining in (2, 1):
                self.assertEqual(burst.cooldown_remaining, remaining)
                with self.assertRaises(core.ActionError):
                    world.perform_action(chosen)
                self.advance(world, owner)
            self.assertEqual(burst.cooldown_remaining, 0)
            self.play(world, chosen)
            self.assertEqual((burst.uses_this_battle, self.stats(owner)), (2, (5, 5, 4)))
            outcomes[mode].update(lethal=weak.unit_id, incoming_hp_loss=damage, restored_and_recast=True)
            atomic_json(Path('outcome.json'), outcomes)

    def standard_uses_justice_to_reopen_spent_attacks_for_a_real_kill(self):
        actor, target, alternate = (create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('bard', 2), ('bard', 2)))
        board = self.allied_board(actor, [(actor, 4, 5), (target, 6, 5), (alternate, 5, 4)], (actor, alternate))
        actor.current_mana = target.current_mana = alternate.current_mana = 0
        alternate.current_hp = alternate.max_health = 12
        self.play(board, self.skill(actor, self.burst))
        self.play(board, self.move(actor, 5, 5))
        damage = board.damage_rule.calculate_damage(actor.stat('attack'), target.stat('defense'))
        target.current_hp, target.shields = damage + 0.25, 1
        for _ in range(2):
            self.play(board, self.attack(actor, target))
        self.assertEqual((actor.attacks_used, actor.attack_actions_per_turn(), target.current_hp,
                          self.moves_left(actor), target.total_shields()), (2, 2, 0.25, 0, 0))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.attack(actor, target))
        self.save_board(board, actor, '爆发、普通移动和两次基础普攻都已正式使用。正义执行能再攻击两次，第一次可击破残血。')
        evidence = {}
        for mode in ('manual', 'standard'):
            world = board if mode == 'manual' else self.restore()
            owner, weak, other = (world.get_unit(unit.unit_id) for unit in (actor, target, alternate))
            selected = self.skill(owner, self.justice) if mode == 'manual' else ai.choose_turn_bundle_action(
                world, world.current_turn_bundle_units(), 'standard')[0]
            evidence[mode] = dict(action=selected)
            atomic_json(Path('outcome.json'), evidence)
            self.assertEqual(selected.get('skill_code'), self.justice)
            self.play(world, selected)
            self.assertEqual((owner.attacks_used, owner.attack_actions_per_turn(), owner.current_mana), (2, 4, 0))
            self.play(world, self.attack(owner, weak))
            self.assertNotIn(weak.unit_id, world.units)
            before = other.current_hp
            self.play(world, self.attack(owner, other))
            fourth_hp = other.current_hp
            self.assertEqual(owner.attacks_used, 4)
            self.assertLess(fourth_hp, before)
            with self.assertRaises(core.ActionError):
                world.perform_action(self.attack(owner, other))
            self.advance(world, other)
            self.assertFalse(owner.has_status(self.justice_status))
            justice = owner.get_skill(self.justice)
            self.assertEqual((owner.attack_actions_per_turn(), justice.cooldown_remaining), (2, 2))
            for remaining in (2, 1):
                self.advance(world, owner)
                self.assertEqual(justice.cooldown_remaining, remaining)
                with self.assertRaises(core.ActionError):
                    world.perform_action(selected)
                self.advance(world, other)
            self.advance(world, owner)
            self.assertEqual(justice.cooldown_remaining, 0)
            self.play(world, selected)
            self.assertEqual((justice.uses_this_battle, owner.attack_actions_per_turn()), (2, 4))
            evidence[mode].update(lethal=weak.unit_id, fourth_hp=fourth_hp, expired_and_recast=True)
            atomic_json(Path('outcome.json'), evidence)

    def evasion(self, battle, actor, target, x, y):
        battle.perform_action(self.attack(actor, target))
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != target.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.assertIn('evasion', [item['action_code'] for item in battle.reaction_snapshot_for(target)['actions']])
        hp = target.current_hp
        self.play(battle, dict(type='chain_react', unit_id=target.unit_id, action_code='evasion', x=x, y=y))
        self.assertEqual((target.position, target.current_hp), (core.Position(x, y), hp))

    def real_evasions_restore_one_available_move_at_a_time_and_can_restore_again(self):
        actor, first, second = (create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('excel_r180', 2), ('excel_r181', 2)))
        board = self.allied_board(actor, [(actor, 4, 5), (first, 6, 5), (second, 4, 4)], (actor, first, second))
        actor.current_mana, first.current_mana, second.current_mana = 0, 2, 2
        for target in (first, second):
            target.current_hp = target.max_health = 12
        self.play(board, self.skill(actor, self.justice))
        self.play(board, self.move(actor, 5, 5))
        self.assertEqual(self.moves_left(actor), 0)
        self.evasion(board, actor, first, 6, 6)
        self.assertEqual((self.moves_left(actor), actor.attacks_used), (1, 1))
        self.evasion(board, actor, first, 6, 5)
        self.assertEqual((self.moves_left(actor), actor.attacks_used), (1, 2))
        self.play(board, self.move(actor, 5, 4))
        self.assertEqual(self.moves_left(actor), 0)
        self.evasion(board, actor, second, 4, 5)
        self.assertEqual((self.moves_left(actor), actor.attacks_used), (1, 3))
        self.play(board, self.move(actor, 5, 5))
        self.assertEqual((self.moves_left(actor), actor.normal_move_actions_used), (0, 3))
        self.play(board, self.attack(actor, second))
        self.assertEqual((self.moves_left(actor), actor.attacks_used), (0, 4))
        self.assertLess(second.current_hp, 12)
        atomic_json(Path('outcome.json'), dict(actual_ordinary_moves=actor.normal_move_actions_used,
                    actual_attacks=actor.attacks_used, first_evasions=2, second_evasions=1))

    def ordinary_shield_and_dodge_charge_misses_do_not_restore_movement(self):
        actor, shielded, dodge = (create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('bard', 2), ('bard', 2)))
        board = self.allied_board(actor, [(actor, 4, 5), (shielded, 6, 5), (dodge, 5, 4)], (actor, dodge))
        actor.current_mana = shielded.current_mana = dodge.current_mana = 0
        shielded.shields, dodge.dodge_charges = 1, 1
        self.play(board, self.skill(actor, self.justice))
        self.play(board, self.move(actor, 5, 5))
        for target in (shielded, dodge):
            hp = target.current_hp
            self.play(board, self.attack(actor, target))
            self.assertEqual((target.current_hp, self.moves_left(actor)), (hp, 0))
        self.assertEqual((shielded.total_shields(), dodge.dodge_charges, actor.attacks_used), (0, 0, 2))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(actor, 5, 6))

    def both_buffs_reopen_only_inside_the_live_castle_on_each_own_turn(self):
        actor, castle, enemy = (create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('excel_r177', 1), ('bard', 2)))
        board = self.allied_board(actor, [(actor, 5, 3), (castle, 11, 3), (enemy, 1, 9)], (actor, enemy, castle))
        actor.current_mana = 0
        self.assertTrue(board.unit_in_weather('紫炎的霞城', castle))
        self.assertFalse(board.unit_in_weather('紫炎的霞城', actor))
        spells = [self.skill(actor, code) for code in (self.burst, self.justice)]
        for spell in spells:
            self.play(board, spell)
        self.advance(board, actor)
        for spell in spells:
            with self.assertRaises(core.ActionError):
                board.perform_action(spell)
        self.play(board, self.move(actor, 6, 3))
        self.assertTrue(board.unit_in_weather('紫炎的霞城', actor))
        for used in (2, 3):
            for spell in spells:
                self.play(board, spell)
                self.assertEqual((actor.get_skill(spell['skill_code']).uses_this_battle, actor.current_mana), (used, 0))
                with self.assertRaises(core.ActionError):
                    board.perform_action(spell)
            self.advance(board, actor)
        self.play(board, self.move(actor, 5, 3))
        self.assertFalse(board.unit_in_weather('紫炎的霞城', actor))
        for spell in spells:
            with self.assertRaises(core.ActionError):
                board.perform_action(spell)
