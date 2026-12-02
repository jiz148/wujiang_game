"""Chainsaw Rose's shared actions compared on 30-unit tactical boards."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class RoseCommon(GoldHornAudit):
    compare = GreatGodChoices.compare

    def rose_board(self, origin, placements):
        actor = create_hero('excel_r155', 1)
        fighters = [unit for unit, _, _ in placements]
        battle = self.make_board([(actor, *origin), *placements], (actor, *fighters))
        actor.get_skill('chainsaw_storm').uses_this_battle = 1
        return battle, actor

    @staticmethod
    def line(actor, skill, columns, row=5):
        return {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': skill,
                'cells': [core.Position(x, row).to_dict() for x in columns]}

    def machine_gun_free_choice(self):
        first, second, third, outside = (create_hero('elite_soldier', 2) for _ in range(4))
        ally = create_hero('elite_soldier', 1)
        battle, actor = self.rose_board((1, 5), [(first, 2, 5), (second, 3, 5), (third, 4, 5),
                                               (outside, 5, 5), (ally, 0, 5)])
        actor.current_hp, actor.current_mana = 0.5, 0
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        for victim in (first, second, third):
            victim.current_hp = 0.25
        ally.current_hp = ally.max_health = 12
        outside_hp = outside.current_hp
        control = self.line(actor, 'machine_gun', (2, 3, 4))
        clipped = self.line(actor, 'machine_gun', (0,))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.line(actor, 'machine_gun', (2, 3)))
        self.assertEqual(actor.current_mana, 0)

        def play(board, action):
            source, friend, bystander = (board.get_unit(unit.unit_id) for unit in (actor, ally, outside))
            victims = (first.unit_id, second.unit_id, third.unit_id)
            self.assertEqual({(cell['x'], cell['y']) for cell in action['cells']}, {(2, 5), (3, 5), (4, 5)})
            board.perform_action(action)
            self.settle(board)
            self.assertTrue(all(uid not in board.units for uid in victims))
            self.assertEqual((source.current_mana, source.current_hp, friend.current_hp, bystander.current_hp),
                             (0, 0.5, 12, outside_hp))
            with self.assertRaises(core.ActionError):
                board.perform_action(clipped)
            self.assertEqual(friend.current_hp, 12)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            cost = source.current_mana
            damage = board.damage_rule.calculate_damage(source.stat('attack'), friend.stat('defense'))
            board.perform_action(clipped)
            self.settle(board)
            self.assertEqual((friend.current_hp, source.current_mana), (12 - damage, cost))
            return dict(defeated=list(victims), clipped_ally_hp=friend.current_hp, unaffected_enemy_hp=bystander.current_hp)

        self.compare(battle, actor, '东向三格可击破三名残血敌将，西侧边缘友军可作单格截断对照', control, play)

    def fly_leap_free_choice(self):
        friend, victim = create_hero('elite_soldier', 1), create_hero('elite_soldier', 2)
        battle, actor = self.rose_board((5, 5), [(victim, 9, 5), (friend, 6, 5)])
        actor.current_mana = 1
        victim.current_hp, victim.base_stats.defense = 0.25, 1
        battle.blocked_cells.update((x, y) for x in range(4, 10) for y in (4, 6))
        ordinary = battle.reachable_positions(actor, max_distance=actor.normal_move_distance(), use_movement_cost=True)
        self.assertTrue(all(cell.distance_to(victim.position) > actor.targeting_range() for cell in ordinary))
        landing = core.Position(8, 5)
        control = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'fly_leap', **landing.to_dict()}
        with self.assertRaises(core.ActionError):
            battle.perform_action(control | {'x': 7})
        self.assertEqual((actor.position, actor.current_mana), (core.Position(5, 5), 1))

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            board.perform_action(action)
            self.settle(board)
            skill = source.get_skill('fly_leap')
            self.assertEqual((source.position, source.current_mana, skill.uses_this_turn), (landing, 0, 1))
            self.assertEqual(board.get_unit(friend.unit_id).position, core.Position(6, 5))
            source.current_mana = 1
            with self.assertRaises(core.ActionError):
                board.perform_action(control | {'x': 11})
            self.assertEqual((source.position, source.current_mana, skill.uses_this_turn), (landing, 1, 1))
            board.perform_action({'type': 'attack', 'unit_id': source.unit_id, 'target_unit_id': victim.unit_id})
            self.settle(board)
            self.assertNotIn(victim.unit_id, board.units)
            first_turn = board.turn_number
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            self.assertGreater(board.turn_number, first_turn)
            mana_before_second_turn_leap = source.current_mana
            board.perform_action(control | {'x': 11})
            self.settle(board)
            self.assertEqual((source.position, source.current_mana, skill.uses_this_turn),
                             (core.Position(11, 5), mana_before_second_turn_leap - 1, 1))
            return dict(landing=landing.to_dict(), defeated=victim.unit_id,
                        next_landing=source.position.to_dict(), mana=source.current_mana)

        self.compare(battle, actor, '窄道友军挡住普移，飞跃越过友军三格可立刻普攻击破', control, play)

    def chain_pull_free_choice(self):
        first, farther = (create_hero('elite_soldier', 2) for _ in range(2))
        battle, actor = self.rose_board((4, 5), [(first, 8, 5), (farther, 9, 5)])
        actor.current_mana = 0.5
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        first.current_hp, first.base_stats.defense = 0.25, 1
        original = [first.position, farther.position]
        control = self.line(actor, 'chain_pull', range(5, 10))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.line(actor, 'chain_pull', range(5, 9)))
        self.assertEqual(actor.current_mana, 0.5)

        def play(board, action):
            source, pulled, untouched = (board.get_unit(unit.unit_id) for unit in (actor, first, farther))
            board.perform_action(action)
            self.settle(board)
            skill = source.get_skill('chain_pull')
            self.assertEqual((pulled.position, untouched.position, pulled.current_hp), (core.Position(5, 5), original[1], 0.25))
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 1))
            source.current_mana = 0.5
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            self.assertEqual(source.current_mana, 0.5)
            board.perform_action({'type': 'attack', 'unit_id': source.unit_id, 'target_unit_id': first.unit_id})
            self.settle(board)
            self.assertNotIn(first.unit_id, board.units)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            board.perform_action(control)
            self.settle(board)
            self.assertEqual((untouched.position, source.current_mana, skill.uses_this_turn), (core.Position(5, 5), 0, 1))
            return dict(defeated=first.unit_id, second_pulled_on_next_turn=untouched.unit_id, mana=0)

        self.compare(battle, actor, '普移已用，四格外残血先被五格直线锁链拉近，第五格的敌人不随行', control, play)
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        for block in ('shield', 'landing'):
            restored = CatChoiceAudit.restore(raw)
            source, a, b = (restored.get_unit(unit.unit_id) for unit in (actor, first, farther))
            if block == 'shield':
                a.shields = 1
            else:
                restored.blocked_cells.add((5, 5))
            restored.perform_action(control)
            self.settle(restored)
            self.assertEqual([a.position, b.position], original)
            self.assertEqual((source.current_mana, a.current_hp, a.total_shields()), (0, 0.25, 0))
