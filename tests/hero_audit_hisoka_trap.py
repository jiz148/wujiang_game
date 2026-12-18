"""Naraka placement, real turn-end damage and source attribution."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_hisoka_controls import HisokaControls
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.hisoka_completion import HisokaNarakaTrap
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class HisokaTrapAudit(HisokaControls):
    def trap(self, battle):
        return next((effect for effect in battle.field_effects if isinstance(effect, HisokaNarakaTrap)), None)

    @staticmethod
    def placement(actor, x, y):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='hisoka_naraka', x=x, y=y)

    def naraka_free_choice_and_timed_effect(self):
        actor, target, ally, followup = (create_hero(code, side) for code, side in (
            ('excel_r156', 1), ('excel_r156', 2), ('bard', 1), ('bard', 1)))
        battle = self.make_board([(actor, 4, 5), (target, 7, 5), (ally, 4, 8), (followup, 6, 7)],
                                 (actor, target, ally, followup))
        target.current_mana = 4
        target.current_hp = target.max_health = 12
        self.isolate(battle, actor, 'hisoka_naraka')
        control = self.placement(actor, 6, 5)
        for destination in ((7, 5), (8, 5)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.placement(actor, *destination))
        self.assertIsNone(self.trap(battle))

        def play(board, action):
            source, foe, friend, attacker = (board.get_unit(unit.unit_id)
                                             for unit in (actor, target, ally, followup))
            self.resolve(board, action)
            trap = self.trap(board)
            self.assertIsNotNone(trap)
            self.assertEqual((trap.cell, source.current_mana), (core.Position(action['x'], action['y']), 0))
            self.assertEqual(foe.position.distance_to(trap.cell), 1)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            source.base_stats.attack = 4
            self.advance(board, foe)
            self.assertEqual(foe.current_hp, 12)
            self.resolve(board, dict(type='move', unit_id=foe.unit_id, **trap.cell.to_dict()))
            self.advance(board, friend)
            self.assertEqual(foe.current_hp, 12)
            self.assertIs(self.trap(board), trap)
            board.perform_action({'type': 'end_turn'})
            pulse = board.pending_chain.queued_action
            self.assertEqual((pulse.display_name, pulse.target_unit_ids), ('奈落陷阱', [foe.unit_id]))
            self.assertTrue(pulse.payload['ignore_shield'])
            self.assertIn('protection', {option['action_code'] for option in board.reaction_snapshot_for(foe)['actions']})
            mana = foe.current_mana
            with patch.object(board, 'resolve_damage', wraps=board.resolve_damage) as observer:
                self.resolve(board, dict(type='chain_react', unit_id=foe.unit_id, action_code='protection'))
            contexts = [call.args[0] for call in observer.call_args_list if call.args[0].action_name == '奈落陷阱']
            self.assertEqual([(ctx.source.unit_id, ctx.attack_power, ctx.raw_damage_was_explicit, ctx.ignore_shield) for ctx in contexts],
                             [(trap.trap_source.unit_id, 4, False, True)])
            damage = board.damage_rule.calculate_damage(4, foe.stat('defense'))
            self.assertEqual((foe.current_hp, foe.current_mana), (12 - damage, mana - 1))
            self.assertTrue(foe.has_status('奈落禁移'))
            self.assertTrue(foe.cannot_move)
            self.assertIsNone(self.trap(board))
            self.assertIs(board.current_turn_unit(), attacker)
            flying = foe.get_skill('fly_leap')
            bind = foe.get_status('奈落禁移')
            self.assertTrue(bind.blocks_skill_use(board, foe, flying)[0])
            self.assertTrue(bind.blocks_skill_use(board, foe, foe.get_skill('evasion'))[0])
            self.assertFalse(bind.blocks_skill_use(board, foe, foe.get_skill('protection'))[0])
            self.advance(board, foe)
            self.assertFalse(foe.has_status('奈落禁移'))
            self.assertFalse(foe.cannot_move)
            self.assertTrue(flying.can_use(board, foe)[0])
            return dict(traps_remaining=0, attack_power=4, enemy_hp=foe.current_hp, moves_released=True)

        self.compare(battle, actor, '范内有空格紧邻高收益敌将，只剩合法奈落进攻选择', control, play)

    def trap_keeps_original_source_after_destruction(self):
        actor, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r156', 1), ('bard', 2), ('bard', 1)))
        battle = self.make_board([(actor, 4, 5), (enemy, 6, 5), (ally, 4, 8)],
                                 (actor, enemy, ally))
        actor.current_hp = 0.25
        enemy.current_hp = enemy.max_health = 12
        enemy.base_stats.attack = 10
        self.resolve(battle, self.placement(actor, 5, 5))
        trap = self.trap(battle)
        self.assertIsNotNone(trap)
        self.advance(battle, enemy)
        self.resolve(battle, dict(type='move', unit_id=enemy.unit_id, x=5, y=5))
        self.resolve(battle, dict(type='attack', unit_id=enemy.unit_id, target_unit_id=actor.unit_id))
        self.assertNotIn(actor.unit_id, battle.units)
        self.assertIsNone(battle.winner)
        self.advance(battle, ally)
        with patch.object(battle, 'resolve_damage', wraps=battle.resolve_damage) as observer:
            self.resolve(battle, {'type': 'end_turn'})
        contexts = [call.args[0] for call in observer.call_args_list if call.args[0].action_name == '奈落陷阱']
        observed = [(ctx.source.unit_id, ctx.attack_power) for ctx in contexts]
        atomic_json(Path('outcome.json'), dict(expected_trap=trap.trap_source.unit_id,
                    actual=observed, target_hp=enemy.current_hp))
        self.assertEqual(observed, [(trap.trap_source.unit_id, trap.attack_at_placement)])
        self.assertEqual(enemy.current_hp, 12 - battle.damage_rule.calculate_damage(
            trap.attack_at_placement, enemy.stat('defense')))
