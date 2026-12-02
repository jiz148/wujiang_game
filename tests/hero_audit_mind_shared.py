"""R152's shared active skills through formal declarations and the standard AI."""

from hero_audit_mind_choices import MindChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai


class MindShared(MindChoices):
    def breath_free_choice(self):
        actor = create_hero('excel_r152', 1)
        first, second, witness, outside = (create_hero('elite_soldier', 2) for _ in range(4))
        battle = self.make_board([(actor, 5, 5), (first, 8, 5), (second, 9, 6),
                                  (witness, 8, 6), (outside, 11, 5)], (actor, first, second, witness, outside))
        actor.current_mana = 6
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        actor.get_skill('hyper_perception').uses_this_battle = 1
        actor.get_skill('mental_drive').cooldown_remaining = 1
        first.current_hp = second.current_hp = 0.125
        witness.max_health = witness.current_hp = 12
        witness.base_stats.defense = 4
        outside_hp = outside.current_hp
        base_attack = actor.stat('attack')
        actor.add_status(StatModifierStatus('审计临时加攻', attack_delta=2), source=actor)
        damage = battle.damage_rule.calculate_damage(base_attack + 2, witness.stat('defense'))
        self.assertGreater(damage, battle.damage_rule.calculate_damage(base_attack, witness.stat('defense')))
        code = 'remote_dragon_breath'
        chosen_cells = {(x, y) for x in (8, 9) for y in (5, 6)}
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': code,
                'cells': [core.Position(x, y).to_dict() for x, y in sorted(chosen_cells)]}
        too_far = cast | {'cells': [core.Position(x, y).to_dict() for x in (10, 11) for y in (5, 6)]}
        with self.assertRaises(core.ActionError):
            battle.perform_action(too_far)
        self.assertEqual((outside.current_hp, actor.current_mana), (outside_hp, 6))

        def play(board, action):
            source, measured, untouched = (board.get_unit(unit.unit_id) for unit in (actor, witness, outside))
            skill = source.get_skill(code)
            self.assertEqual({(cell['x'], cell['y']) for cell in action['cells']}, chosen_cells)
            board.perform_action(action)
            self.settle(board)
            self.assertNotIn(first.unit_id, board.units)
            self.assertNotIn(second.unit_id, board.units)
            self.assertEqual((measured.current_hp, untouched.current_hp), (12 - damage, outside_hp))
            self.assertEqual((source.current_mana, skill.uses_this_turn), (4, 1))
            board.perform_action(cast)
            self.settle(board)
            self.assertEqual((measured.current_hp, source.current_mana, skill.uses_this_turn), (12 - 2 * damage, 2, 2))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            self.assertEqual(source.current_mana, 2)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            self.assertTrue(skill.can_use(board, source, cast)[0])
            before = source.current_mana
            board.perform_action(cast)
            self.settle(board)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (before - 2, 1))
            return dict(victims=[first.unit_id, second.unit_id], witness_hp=measured.current_hp, mana=source.current_mana)

        self.compare(battle, actor, '远程2×2两敌残血、第三敌可核伤害，越出整块射程的格被拒', cast, play)

    def breath_clips_at_edge(self):
        actor, hit, beside = (create_hero(code, side) for code, side in
                              (('excel_r152', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 2, 5), (hit, 0, 5), (beside, 1, 5)], (actor, hit, beside))
        actor.current_mana = 2
        hit.max_health = hit.current_hp = 12
        hp = beside.current_hp
        damage = battle.damage_rule.calculate_damage(actor.stat('attack'), hit.stat('defense'))
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'remote_dragon_breath',
                'cells': [core.Position(0, y).to_dict() for y in (5, 6)]}
        malformed = cast | {'cells': [core.Position(x, y).to_dict() for x, y in ((0, 5), (1, 5), (0, 6))]}
        with self.assertRaises(core.ActionError):
            battle.perform_action(malformed)
        self.assertEqual(actor.current_mana, 2)
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual((hit.current_hp, beside.current_hp, actor.current_mana), (12 - damage, hp, 0))

    def haste_free_choice(self):
        actor, enemy = create_hero('excel_r152', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 4, 5), (enemy, 13, 5)], (actor, enemy))
        actor.current_mana = 2
        actor.get_skill('hyper_perception').uses_this_battle = 1
        actor.get_skill('mental_drive').cooldown_remaining = 1
        enemy.current_hp = 0.125
        enemy.base_stats.defense = 1
        battle.blocked_cells.update((x, y) for x in range(3, 12) for y in (4, 6))
        origin, base_distance = actor.position, actor.normal_move_distance()
        landing = core.Position(10, 5)
        self.assertGreater(origin.distance_to(enemy.position), base_distance + actor.targeting_range())
        self.assertEqual(origin.distance_to(landing), base_distance + 3)
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'shensu'}
        walk = {'type': 'move', 'unit_id': actor.unit_id, **landing.to_dict()}
        attack = {'type': 'attack', 'unit_id': actor.unit_id, 'target_unit_id': enemy.unit_id}
        with self.assertRaises(core.ActionError):
            battle.perform_action(walk)

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            skill = source.get_skill('shensu')
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.current_mana, source.position, source.normal_move_actions_used), (1, origin, 0))
            self.assertEqual(source.normal_move_distance(), base_distance + 3)
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1, 1))
            movement = walk if board is battle else ai.choose_turn_bundle_action(
                board, list(board.current_turn_bundle_units()), 'standard')[0]
            self.assertEqual(movement['type'], 'move')
            board.perform_action(movement)
            self.settle(board)
            self.assertEqual((source.position, source.normal_move_distance()), (landing, base_distance))
            self.assertFalse(source.has_status('神速'))
            finishing = attack if board is battle else ai.choose_turn_bundle_action(
                board, list(board.current_turn_bundle_units()), 'standard')[0]
            self.assertEqual((finishing['type'], finishing.get('target_unit_id')), ('attack', enemy.unit_id))
            board.perform_action(finishing)
            self.settle(board)
            self.assertNotIn(enemy.unit_id, board.units)
            return dict(landing=source.position.to_dict(), defeated=enemy.unit_id, mana=source.current_mana)

        self.compare(battle, actor, '九格以外残血敌将，直道普通移动差三格，神速后正好能走入攻击范围', cast, play)
