"""R179 open-board Rush candidate omission regression."""

from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_hero


class SpearRushOpen(ZiyanCommonAudit):
    def standard_finds_a_profitable_rush_after_the_first_sixty_four_payloads(self):
        actor, enemy = create_hero('excel_r179', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 4, 4), (enemy, 12, 4)], (actor, enemy))
        actor.current_mana, enemy.current_mana, enemy.current_hp = 0, 0, 1
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        enemy.base_stats.defense = 1
        board.blocked_cells.update((x, y) for x in range(16) for y in (2, 6))
        for other in board.enemy_units(actor.player_id):
            if other is not enemy:
                other.physical_immunity = True
        skill = actor.get_skill('spear_rush')
        payloads = skill.ai_payload_candidates(board, actor, {})
        self.assertGreater(len(payloads), 64)
        self.assertTrue(all(enemy.position not in skill.get_target_cells_for_payload(board, actor, action)
                            for action in payloads[:64]))
        manual = self.skill(actor, 'spear_rush', x=10, y=4, direction=dict(dx=1, dy=0))
        self.assertIn(manual, payloads[64:])

        def resolve(world, action):
            owner, victim = (world.get_unit(unit.unit_id) for unit in (actor, enemy))
            self.assertEqual(action.get('skill_code'), 'spear_rush')
            landing = Position(action['x'], action['y'])
            self.assertEqual(owner.position.distance_to(landing), 6)
            self.assertIn(victim.position, skill.get_target_cells_for_payload(world, owner, action))
            self.play(world, action)
            self.assertEqual(owner.position, landing)
            self.assertNotIn(enemy.unit_id, world.units)
            return dict(target=enemy.unit_id, distance=6)

        self.compare(board, actor, '开阔棋局，唯一可伤敌的六格速攻落点都在原候选前64条之外', manual, resolve)
