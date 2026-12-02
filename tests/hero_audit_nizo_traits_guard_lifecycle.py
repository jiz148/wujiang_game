"""One hostile hit cannot relay through two real clan guards."""

from pathlib import Path

from hero_audit_spear_left_traits import SpearLeftTraitsAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class NizoGuardLifecycleAudit(SpearLeftTraitsAudit):
    def a_lethal_guard_cost_cannot_be_passed_on_and_dead_nizo_drops_out(self):
        actor, reserve, friend, enemy = [create_hero(code, side) for code, side in (
            ('excel_r183', 1), ('excel_r181', 1), ('bard', 1), ('excel_r283', 2))]
        friend.name = '五格紫炎'
        board = self.make_board([(actor, 5, 5), (reserve, 6, 7), (friend, 10, 5), (enemy, 11, 5)],
                                (enemy, actor, reserve, friend))
        actor.max_health, actor.current_hp = 2, 0.5
        reserve.max_health = reserve.current_hp = 2
        friend.current_hp, friend.current_mana = 0.25, 0
        enemy.current_mana, enemy.base_stats.attack = 0, 5
        self.assertLessEqual(board.distance_between_units(reserve, actor), 5)
        self.assertLessEqual(board.distance_between_units(reserve, friend), 5)
        incoming, prompt = self.real_lethal_window(board, enemy, friend)
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['unit_id'], prompt['choice_context']['target_unit_id']), (actor.unit_id, friend.unit_id))
        self.save_board(board, actor, '30单位，两名同族护卫均在范围，二藏代受将会真的阵亡')
        first = self.choice(actor, 'protect')
        board.perform_action(first)
        self.assertIsNone(board.pending_damage_choice)
        self.settle(board)
        self.assertIn(actor, board.destroyed_units)
        self.assertEqual((actor.current_hp, reserve.current_hp, friend.current_hp), (0, 2, 0.25))
        second, prompt = self.real_lethal_window(board, enemy, friend)
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['unit_id'], prompt['choice_context']['target_unit_id']), (reserve.unit_id, friend.unit_id))
        second_choice = self.choice(reserve, 'protect')
        self.play(board, second_choice)
        self.assertEqual((reserve.current_hp, friend.current_hp), (1, 0.25))
        self.assertNotIn(actor.unit_id, board.units)
        atomic_json(Path('outcome.json'), dict(first_incoming=incoming, first_guard=first,
                    second_incoming=second, second_guard=second_choice, actor_destroyed=True,
                    second_guard_untouched_on_first_hit=True, second_guard_hp=reserve.current_hp,
                    preserved_friend_hp=friend.current_hp))
