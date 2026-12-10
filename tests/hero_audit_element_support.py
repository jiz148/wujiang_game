"""Formal Element Hunter support moves and thirty-unit standard choices."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ElementSupportAudit(MirrorCommonAudit):
    @staticmethod
    def spent_other_actions(actor, *, keep):
        for skill in actor.action_skills():
            if skill.code == keep:
                continue
            if skill.max_uses_per_turn is not None:
                skill.uses_this_turn = skill.max_uses_per_turn
            elif skill.max_uses_per_battle is not None:
                skill.uses_this_battle = skill.max_uses_per_battle
            elif skill.cooldown_turns:
                skill.cooldown_remaining = skill.cooldown_turns

    def standard_light_wall_preserves_a_vulnerable_ally(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in
                            (('element_hunter', 1), ('elite_soldier', 1), ('bard', 2)))
        board = self.make_board([(actor, 4, 5), (ally, 6, 5), (enemy, 6, 4)], (enemy, actor, ally))
        actor.current_mana, ally.current_hp, enemy.base_stats.attack = 1, 0.25, 10
        incoming = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(actor.get_skill('light_wall').chain_speed, 2)
        self.save_board(board, actor, '范2内友军面临致命普通攻击，光墙已可正式使用')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(ally.unit_id, skipped.units)
        manual_action = dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall',
                             target_unit_ids=[ally.unit_id])

        def settle(world, action):
            caster, ward = (world.get_unit(unit.unit_id) for unit in (actor, ally))
            self.play(world, action)
            self.assertEqual((ward.current_hp, ward.total_shields(), caster.current_mana), (0.25, 0, 0))
            self.assertEqual(caster.get_skill('light_wall').uses_this_battle, 1)
            return dict(health=ward.current_hp, remaining_shields=ward.total_shields(), mana=caster.current_mana)

        manual = settle(board, manual_action)
        standard = self.restore()
        actor_copy = standard.get_unit(actor.unit_id)
        choice = ai.choose_chain_reaction(standard, actor_copy, standard.reaction_snapshot_for(actor_copy)['actions'],
                                          'standard')
        self.assertEqual(choice, manual_action)
        chosen = settle(standard, choice)
        self.assertEqual(chosen, manual)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=manual, standard=choice, settled=chosen,
                                               skipped_destroyed=True))

    def standard_haste_opens_a_real_ranged_attack(self):
        actor, enemy = create_hero('element_hunter', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 4, 5), (enemy, 11, 5)], (actor, enemy))
        actor.current_mana, enemy.current_hp = 1, 0.25
        self.spent_other_actions(actor, keep='shensu')
        landing = Position(9, 5)
        self.assertNotIn(landing, board.reachable_positions(actor, max_distance=actor.normal_move_distance()))
        control = self.skill(actor, 'shensu')

        def settle(world, action):
            caster, target = (world.get_unit(unit.unit_id) for unit in (actor, enemy))
            self.play(world, action)
            self.assertEqual((caster.position, caster.current_mana, caster.normal_move_distance()),
                             (Position(4, 5), 0, 5))
            caster.gain_mana(1)
            with self.assertRaises(ActionError):
                world.perform_action(control)
            self.assertEqual(caster.current_mana, 1)
            self.play(world, dict(type='move', unit_id=caster.unit_id, **landing.to_dict()))
            self.assertEqual((caster.position, caster.normal_move_distance(), caster.normal_move_actions_used),
                             (landing, 2, 1))
            self.play(world, dict(type='attack', unit_id=caster.unit_id, target_unit_id=target.unit_id))
            self.assertNotIn(target.unit_id, world.units)
            return dict(landing=landing.to_dict(), defeated=target.unit_id, mana=caster.current_mana)

        self.compare(board, actor, '从正常范外五格走到实际射程内，神速可把五格步数用于击破', control, settle)

    def light_wall_self_line_and_unused_shield(self):
        for x, y, self_target, allowed in ((5, 5, True, True), (6, 7, False, False), (5, 8, False, False)):
            actor, enemy = create_hero('element_hunter', 1), create_hero('bard', 2)
            target = actor if self_target else create_hero('elite_soldier', 1)
            pieces = [(actor, 5, 5), (enemy, x, y - 1)]
            if not self_target:
                pieces.append((target, x, y))
            board = self.make_board(pieces, (enemy, actor))
            actor.current_mana, target.current_hp, enemy.base_stats.attack = 1, 0.25, 10
            board.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=target.unit_id))
            window = board.pending_chain
            options = [] if window is None else window.options_by_unit.get(actor.unit_id, ())
            self.assertEqual(any(option.action_code == 'light_wall' for option in options), allowed)
            if allowed:
                self.play(board, dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall',
                                      target_unit_ids=[actor.unit_id]))
                self.assertEqual((target.current_hp, target.total_shields(), actor.current_mana), (0.25, 0, 0))
            else:
                self.settle(board)
                self.assertNotIn(target.unit_id, board.units)
                self.assertEqual(actor.current_mana, 1)

        actor, ally, enemy = (create_hero(code, side) for code, side in
                             (('element_hunter', 1), ('excel_r164', 1), ('excel_r165', 2)))
        board = self.make_board([(actor, 5, 5), (ally, 7, 5), (enemy, 10, 5)], (enemy, actor, ally))
        actor.current_mana = ally.current_mana = 1
        incoming = self.skill(enemy, 'remote_dragon_breath', cells=[dict(x=x, y=y) for x in (7, 8) for y in (5, 6)])
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), ally.unit_id)
        evasion = dict(type='chain_react', unit_id=ally.unit_id, action_code='evasion', x=7, y=4)
        board.perform_action(evasion)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        shield = dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall', target_unit_ids=[ally.unit_id])
        hp = ally.current_hp
        self.play(board, shield)
        self.assertEqual((ally.position, ally.current_hp, ally.total_shields(), actor.current_mana),
                         (Position(7, 4), hp, 0, 0))
        self.assertEqual(actor.get_skill('light_wall').uses_this_battle, 1)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, evasion=evasion, shield=shield,
                                               hp=hp, shield_after_chain=ally.total_shields()))

    def standard_water_wave_reaches_a_target_and_resets_on_owner_turns(self):
        actor, enemy = create_hero('element_hunter', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 4, 5), (enemy, 7, 5)], (actor, enemy))
        actor.cannot_normal_move = True
        actor.current_mana, enemy.current_hp = 1, 0.25
        self.spent_other_actions(actor, keep='water_wave')
        self.assertEqual(tuple(actor.stat(key) for key in ('attack', 'defense', 'speed', 'attack_range', 'mana')),
                         (3, 3, 2, 2, 5))
        self.assertEqual(set(actor.skill_map()), {'light_wall', 'shensu', 'complete_burn', 'blizzard',
                         'thunder_god', 'water_wave', 'earth_walker', 'plant_growth'})
        self.assertNotIn(enemy.unit_id, board.basic_attack_target_ids_for_payload(actor))
        control = self.skill(actor, 'water_wave')

        def settle(world, action):
            caster, target = (world.get_unit(unit.unit_id) for unit in (actor, enemy))
            skill = caster.get_skill('water_wave')
            keys = ('attack', 'defense', 'speed', 'attack_range', 'mana')
            base = tuple(caster.stat(key) for key in keys)
            self.play(world, action)
            self.assertEqual(tuple(caster.stat(key) for key in keys), tuple(value + 1 for value in base))
            self.assertEqual((caster.current_mana, skill.cooldown_remaining), (1, 4))
            self.play(world, dict(type='attack', unit_id=caster.unit_id, target_unit_id=target.unit_id))
            self.assertNotIn(target.unit_id, world.units)
            caster.gain_mana(99)
            self.assertEqual(caster.current_mana, 6)
            history = []
            for remaining in (3, 2, 1, 0):
                self.advance(world, caster)
                self.assertEqual(skill.cooldown_remaining, remaining)
                self.assertEqual(caster.current_mana, 6 if remaining == 3 else 5)
                self.assertEqual(caster.has_status('水之波动'), remaining == 3)
                if remaining:
                    with self.assertRaises(ActionError):
                        world.perform_action(action)
                history.append((skill.cooldown_remaining, caster.current_mana))
            self.assertEqual(tuple(caster.stat(key) for key in keys), base)
            self.play(world, action)
            self.assertEqual((skill.uses_this_battle, skill.cooldown_remaining, caster.current_mana), (2, 4, 5))
            return dict(defeated=target.unit_id, cooldown_mana=history)

        self.compare(board, actor, '不能普通移动，水波增加一范后可击破三格外敌人', control, settle)
