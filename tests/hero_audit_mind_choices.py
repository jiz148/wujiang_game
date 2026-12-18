"""Formal manual controls and standard AI choices for R152's active spells."""

from hero_audit_great_god_choices import GreatGodChoices
from hero_audit_mind_suppression import MindSuppressionAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class MindChoices(MindSuppressionAudit):
    compare = GreatGodChoices.compare

    def smallest_profitable_suppress(self):
        actor, first, second, ally = (create_hero(code, side) for code, side in
                                     (('excel_r152', 1), ('bard', 2), ('bard', 2), ('bard', 1)))
        battle = self.make_board([(actor, 5, 5), (first, 6, 5), (second, 7, 6), (ally, 8, 6)], (actor, first, second, ally))
        actor.current_mana = 3
        actor.attacks_used = actor.attack_actions_per_turn()
        choice = self.cast_at(battle, actor, second.position, 2)

        def play(board, action):
            source, a, b, friend = (board.get_unit(unit.unit_id) for unit in (actor, first, second, ally))
            self.assertEqual(action['choice_code'], '2')
            board.perform_action(action)
            self.settle(board)
            self.assertEqual(source.current_mana, 1)
            self.assertTrue(a.has_status('精神压制') and b.has_status('精神压制'))
            self.assertFalse(friend.has_status('精神压制'))
            return dict(affected=[a.unit_id, b.unit_id], mana=source.current_mana)

        self.compare(battle, actor, '一档只控一敌，两档控两敌，三档同时压住友军', choice, play)

    def burst_damages_current_suppressed(self):
        actor, first, second, free = (create_hero(code, side) for code, side in
                                     (('excel_r152', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (first, 8, 5), (second, 9, 4), (free, 10, 5)], (actor, first, second, free))
        actor.current_mana = 4
        for unit in (first, second, free):
            unit.current_hp = unit.max_health = 8
        second.shields = 1
        battle.perform_action(self.cast_at(battle, actor, second.position, 4))
        self.settle(battle)
        self.assertTrue(first.has_status('精神压制') and second.has_status('精神压制'))
        self.assertFalse(free.has_status('精神压制'))
        second.shields = 1
        actor.attacks_used = actor.attack_actions_per_turn()
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'mental_burst'}

        def play(board, choice):
            source, a, b, other = (board.get_unit(unit.unit_id) for unit in (actor, first, second, free))
            board.perform_action(choice)
            self.settle(board)
            self.assertEqual((a.current_hp, b.current_hp, other.current_hp), (7.5, 8, 8))
            self.assertEqual((b.total_shields(), source.current_mana), (0, 0))
            for _ in range(2):
                with self.assertRaises(core.ActionError):
                    board.perform_action(cast)
                board.perform_action({'type': 'end_turn'})
                self.settle(board)
                self.advance(board, source)
            self.assertTrue(source.get_skill('mental_burst').can_use(board, source, cast)[0])
            return dict(hp=a.current_hp, protected_hp=b.current_hp, untreated_hp=other.current_hp)

        self.compare(battle, actor, '四档正式压制两名远处敌将，旁边第三名没中，一名受体结算时有盾', cast, play)

    def drive_stops_before_obstruction(self):
        actor, target = create_hero('excel_r152', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (target, 6, 5)], (actor, target))
        actor.current_mana = 0
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        target.shields = 1
        battle.blocked_cells.update({(6, 4), (6, 6), (9, 5)})
        hp = target.current_hp
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'mental_drive',
                'target_unit_id': target.unit_id, 'direction': {'dx': 1, 'dy': 0}}

        def play(board, choice):
            source, defender = board.get_unit(actor.unit_id), board.get_unit(target.unit_id)
            self.assertEqual((choice['target_unit_id'], choice['direction']), (target.unit_id, cast['direction']))
            board.perform_action(choice)
            self.settle(board)
            self.assertEqual((defender.position, defender.current_hp, defender.total_shields()), (core.Position(8, 5), hp, 0))
            for _ in range(2):
                own = cast | {'target_unit_id': source.unit_id, 'direction': {'dx': -1, 'dy': 0}}
                with self.assertRaises(core.ActionError):
                    board.perform_action(own)
                board.perform_action({'type': 'end_turn'})
                self.settle(board)
                self.advance(board, source)
            board.perform_action(own)
            self.settle(board)
            self.assertEqual(source.position, core.Position(2, 5))
            return dict(own_x=source.position.x, victim_x=defender.position.x)

        self.compare(battle, actor, '零魔且攻动已用，邻敌有盾且只有东向能推，第三格有障碍', cast, play)
