"""R192 Roar distinguishes preventing a curse from transferring the same loss."""
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AndrewRoarTransfer(MirrorCommonAudit):
    def standard_does_not_trade_equal_curse_damage_but_prevents_it_with_immunity(self):
        owner, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('ellie', 2), ('elite_soldier', 1)))
        board = self.make_board([(owner, 2, 5), (enemy, 8, 5), (ally, 7, 5)], (enemy, ally, owner))
        enemy.base_stats.attack_range = 6
        enemy.current_hp = 2
        for unit in (owner, ally):
            unit.current_hp = unit.max_health = 4
            unit.current_mana = 0
            unit.shields = 0
        hostile = self.skill(enemy, 'curse', target_unit_id=ally.unit_id)
        self.assertTrue(board.unit_target_in_range_and_line(enemy, owner, enemy.targeting_range()))
        board.perform_action(hostile)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.save_board(board, owner, '同一30单位真实诅咒可改向范内4血安德鲁，比较等量转移及有魔免的对照。')

        roar = dict(type='chain_react', unit_id=owner.unit_id, action_code='gladiator_roar')

        def settle(world, response):
            if response is not None:
                world.perform_action(response)
            self.settle(world)
            guard, target = (world.get_unit(unit.unit_id) for unit in (owner, ally))
            marked = (guard.has_status('诅咒'), target.has_status('诅咒'))
            self.advance(world, target)
            self.advance(world, guard)
            return (marked, guard.current_hp, target.current_hp)

        def chosen(world):
            actor = world.get_unit(owner.unit_id)
            options = world.reaction_snapshot_for(actor)['actions']
            self.assertIn('gladiator_roar', [option['action_code'] for option in options])
            return ai.choose_chain_reaction(world, actor, options, 'standard')

        skipped = settle(self.restore(), None)
        transferred = settle(board, roar)
        self.assertEqual((skipped, transferred), (((False, True), 4, 2), ((True, False), 2, 4)))
        base = self.restore()
        skip_choice = chosen(base)
        base_result = settle(base, skip_choice)
        safe_manual = self.restore()
        safe_manual.get_unit(owner.unit_id).magic_immunity = True
        prevented = settle(safe_manual, roar)
        self.assertEqual(prevented, ((False, False), 4, 4))
        safe_standard = self.restore()
        safe_standard.get_unit(owner.unit_id).magic_immunity = True
        safe_choice = chosen(safe_standard)
        safe_result = settle(safe_standard, safe_choice)
        atomic_json(Path('outcome.json'), dict(
            skipped=skipped, transferred=transferred, standard_choice=skip_choice, standard_result=base_result,
            immune_manual=prevented, immune_standard_choice=safe_choice, immune_standard_result=safe_result))
        self.assertIsNone(skip_choice)
        self.assertEqual(base_result, skipped)
        self.assertEqual(safe_choice.get('action_code'), 'gladiator_roar')
        self.assertEqual(safe_result, prevented)
