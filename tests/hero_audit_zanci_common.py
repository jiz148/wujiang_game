"""R178 common actions exercised through the native declaration and settlement paths."""

import json
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_protection import Protection
from hero_audit_sword_synergy import Swords
from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ZanciCommonAudit(ZiyanCommonAudit):
    @staticmethod
    def standard(board):
        return ai.choose_turn_bundle_action(board, board.current_turn_bundle_units(), 'standard')[0]

    @staticmethod
    def basic(actor, target, direction):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id,
                    choice_code=direction, x=target.position.x, y=target.position.y)

    def pierce_checks_two_targets_and_grid_limits(self):
        actor, first, second, shield = (create_hero(code, side) for code, side in (
            ('excel_r178', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (first, 6, 6), (second, 7, 7), (shield, 5, 7)], (actor, shield))
        actor.current_mana = 4
        actor.get_skill('zanci_ambush').cooldown_remaining = 1
        for unit in (first, second, shield):
            unit.current_mana = 0
        first.current_hp = second.current_hp = 0.25
        shield.shields = 1
        cast = self.skill(actor, 'pierce', cells=self.cells((6, 6), (7, 7)))
        south = self.skill(actor, 'pierce', cells=self.cells((5, 6), (5, 7)))

        def resolve(world, action):
            owner, ward = (world.get_unit(u.unit_id) for u in (actor, shield))
            skill = owner.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), 'pierce')
            queued = world.build_queued_action(action)
            self.assertCountEqual(queued.target_unit_ids, [first.unit_id, second.unit_id])
            self.assertFalse(queued.payload.get('ignore_shield', False))
            self.play(world, action)
            self.assertTrue(all(u.unit_id not in world.units for u in (first, second)))
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (2.5, 1))
            self.play(world, south)
            self.assertEqual((owner.current_mana, ward.current_hp, ward.total_shields(), skill.uses_this_turn), (1, 1, 0, 2))
            owner.current_mana = 2
            with self.assertRaises(core.ActionError):
                world.perform_action(south)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (2, 2))
            self.advance(world, owner)
            owner.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(south)
            owner.current_mana = 1.5
            self.play(world, south)
            self.assertNotIn(ward.unit_id, world.units)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 1))
            return dict(victims=sorted(queued.target_unit_ids), mana=owner.current_mana)

        self.compare(board, actor, '同一斜线能立即击破两敌，南线受体只有一层可挡伤护盾', cast, resolve)

        def setup_casting_hero(code, side):
            return create_hero('excel_r178' if code == 'excel_r177' else code, side)

        with patch('hero_audit_ziyan_common.create_hero', side_effect=setup_casting_hero):
            self.pierce_keeps_grid_declaration_and_clips_at_the_edge()

    def protection_reuses_real_windows(self):
        Protection.successive(self)
        board = self.restore()
        owner = board.get_unit(board.pending_chain.current_unit_id())
        self.assertEqual(owner.hero_code, 'excel_r178')
        options = board.reaction_snapshot_for(owner)['actions']
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(owner.unit_id, skipped.units)
        hp, mana = owner.current_hp, owner.current_mana
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(board, owner, options, 'standard') or {'type': 'chain_skip'}
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(standard=selected, skip_destroyed=True))
        self.assertEqual((selected.get('action_code'), selected.get('unit_id')), ('protection', owner.unit_id))
        wall, cpu = perf_counter(), process_time()
        self.play(board, selected)
        resolution = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((owner.current_hp, owner.current_mana, owner.protection_shields), (hp, mana - 1, 1))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(options), choice=selected,
                    verified_components=['protection'], samples_wall_cpu_ms=[elapsed], resolution_wall_cpu_ms=resolution,
                    selection='30单位真实致命穿刺窗口，完整标准AI正式选择保护'))

    def fly_leap_opens_an_actual_attack(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r178', 1), ('elite_soldier', 1), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (ally, 6, 5), (enemy, 9, 5)], (actor, enemy))
        board.blocked_cells.update((x, y) for x in range(4, 10) for y in (4, 6))
        board.blocked_cells.add((4, 5))
        actor.current_mana, enemy.current_mana, enemy.current_hp = 1, 0, 0.25
        actor.get_skill('zanci_ambush').cooldown_remaining = 1
        jump = self.skill(actor, 'fly_leap', x=8, y=5)
        attack = self.basic(actor, enemy, 'right')
        for invalid in (dict(type='move', unit_id=actor.unit_id, x=8, y=5),
                        self.skill(actor, 'fly_leap', x=7, y=5), attack):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((actor.position, actor.current_mana), (core.Position(5, 5), 1))

        def resolve(world, action):
            owner, friend = (world.get_unit(u.unit_id) for u in (actor, ally))
            jump_skill = owner.get_skill('fly_leap')
            self.assertEqual((action.get('skill_code'), action.get('x'), action.get('y')), ('fly_leap', 8, 5))
            self.play(world, action)
            self.assertEqual((owner.position, friend.position, owner.current_mana, jump_skill.uses_this_turn),
                             (core.Position(8, 5), core.Position(6, 5), 0, 1))
            owner.current_mana = 1
            back = self.skill(owner, 'fly_leap', x=5, y=5)
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.play(world, attack)
            self.assertNotIn(enemy.unit_id, world.units)
            self.advance(world, owner)
            self.play(world, back)
            self.assertEqual((owner.position, owner.current_mana, jump_skill.uses_this_turn), (core.Position(5, 5), 0, 1))
            return dict(landed=True, defeated=enemy.unit_id, later_return=True)

        self.compare(board, actor, '友军占据唯一通路，飞跃三格后有可直接击破的敌人，奇袭仍在冷却', jump, resolve)

    def chain_pull_respects_first_hit_and_defenses(self):
        actor, first, outside = (create_hero(code, side) for code, side in (
            ('excel_r178', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (first, 8, 5), (outside, 10, 5)], (actor, outside))
        actor.current_mana, actor.cannot_move = 0.5, True
        actor.get_skill('zanci_ambush').cooldown_remaining = 1
        first.current_mana = outside.current_mana = 0
        line = self.cells(*((x, 5) for x in range(6, 11)))
        pull = self.skill(actor, 'chain_pull', cells=line)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(actor, 'chain_pull', cells=line[:-1]))

        def resolve(world, action):
            owner, victim, second = (world.get_unit(u.unit_id) for u in (actor, first, outside))
            self.assertEqual(action.get('skill_code'), 'chain_pull')
            self.assertEqual(world.build_queued_action(action).target_unit_ids, [victim.unit_id])
            hp = (victim.current_hp, second.current_hp)
            self.play(world, action)
            self.assertEqual((victim.position, second.position, owner.current_mana), (core.Position(6, 5), core.Position(10, 5), 0))
            self.assertEqual((victim.current_hp, second.current_hp), hp)
            owner.current_mana = 0.5
            self.assertEqual(owner.get_skill('chain_pull').uses_this_turn, 1)
            with self.assertRaises(core.ActionError):
                world.perform_action(pull)
            return dict(victim=victim.unit_id, landing=victim.position.to_dict())

        self.compare(board, actor, '零点五魔，两个敌方受体同线。无普通移动，奇袭仍在冷却', pull, resolve)
        result = Path('outcome.json')
        report = json.loads(result.read_text(encoding='utf-8'))
        for defense in ('protection', 'blocked_landing'):
            restored = self.restore()
            owner, victim, second = (restored.get_unit(unit.unit_id) for unit in (actor, first, outside))
            if defense == 'protection':
                victim.current_mana = 1
                restored.perform_action(pull)
                self.assertEqual(restored.pending_chain.current_unit_id(), victim.unit_id)
                self.assertIn('protection', [o['action_code'] for o in restored.reaction_snapshot_for(victim)['actions']])
                self.play(restored, dict(type='chain_react', unit_id=victim.unit_id, action_code='protection'))
                self.assertEqual((victim.current_mana, victim.protection_shields), (0, 1))
            else:
                victim.set_footprint_offsets([(0, 0), (0, 1)])
                restored.add_unit(create_hero('bard', 1), core.Position(6, 6))
                self.assertFalse(restored.can_place_unit(victim, core.Position(6, 5), ignore=victim))
                self.assertEqual(restored.build_queued_action(pull).target_unit_ids, [victim.unit_id])
                self.play(restored, pull)
            self.assertEqual((victim.position, second.position, owner.current_mana), (core.Position(8, 5), core.Position(10, 5), 0))
            report[defense] = dict(first=victim.position.to_dict(), second=second.position.to_dict())
        atomic_json(result, report)

    def standard_prefers_team_granted_pierce(self):
        Swords.granted_pierce(self)
        board = self.restore()
        owner = board.current_turn_unit()
        self.assertEqual((owner.hero_code, owner.role), ('excel_r178', '剑士'))
        mana = owner.current_mana
        selected = self.standard(board)
        atomic_json(Path('outcome.json'), dict(standard=selected, mana_before=mana))
        self.assertEqual(selected.get('skill_code'), 'chess_synergy_pierce')
        targets = board.build_queued_action(selected).target_unit_ids
        self.assertEqual(len(targets), 2)
        self.play(board, selected)
        self.assertTrue(all(uid not in board.units for uid in targets))
        self.assertEqual((owner.current_mana, owner.get_skill('pierce').uses_this_turn,
                          owner.get_skill('chess_synergy_pierce').uses_this_turn), (mana, 0, 1))
        self.advance(board, owner)
        self.play(board, selected)
        self.assertEqual((owner.current_mana, owner.get_skill('chess_synergy_pierce').uses_this_turn), (mana, 1))
        atomic_json(Path('outcome.json'), dict(standard=selected, victims=targets, mana_before=mana, reset=True))

    def arc_resolves_a_real_directional_area(self):
        actor, corner, center, friend, outside = (create_hero(code, side) for code, side in (
            ('excel_r178', 1), ('bard', 2), ('elite_soldier', 2), ('bard', 1), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (corner, 6, 4), (center, 6, 5), (friend, 6, 6),
                                  (outside, 4, 5)], (actor, outside))
        actor.current_mana, actor.cannot_move = 0, True
        actor.get_skill('zanci_ambush').cooldown_remaining = 1
        for unit in (corner, center, friend, outside):
            unit.current_mana, unit.current_hp, unit.max_health = 0, 8, 8
        corner.base_stats.defense = outside.base_stats.defense = 7
        declared = self.basic(actor, center, 'right')
        preview = next(a['preview'] for a in board.action_snapshot_for(actor)['actions'] if a['code'] == 'attack')
        self.assertEqual(preview['selection']['mode'], 'choice_pattern')
        self.assertEqual(len(preview['selection']['choices']), 8)
        with self.assertRaises(core.ActionError):
            board.perform_action({k: v for k, v in declared.items() if k != 'choice_code'})
        manual = {k: v for k, v in declared.items() if k != 'target_unit_id'}
        self.assertCountEqual(board.build_queued_action(manual).target_cells, [core.Position(6, y) for y in (4, 5, 6)])
        self.assertCountEqual(board.build_queued_action(self.basic(actor, center, 'up_right')).target_cells,
                              [core.Position(x, y) for x, y in ((5, 4), (6, 4), (6, 5))])
        self.save_board(board, actor, '正右和右上均能实际攻击正东两敌，东南有友军，西侧重防目标')

        def resolve(world, action, measure=False):
            owner, a, b, ally_body, other = (world.get_unit(u.unit_id) for u in (actor, corner, center, friend, outside))
            self.assertEqual(action.get('type'), 'attack')
            receipt = world.build_queued_action(action)
            self.assertCountEqual(receipt.target_unit_ids, [a.unit_id, b.unit_id])
            expected = [world.damage_rule.calculate_damage(owner.stat('attack'), t.stat('defense')) for t in (a, b)]
            if measure:
                wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            if measure:
                elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                            selection=action, verified_components=['ArcAttackTrait'], samples_wall_cpu_ms=[elapsed]))
            self.assertEqual([8 - t.current_hp for t in (a, b)], expected)
            self.assertEqual((ally_body.current_hp, other.current_hp, owner.attacks_used), (8, 8, 1))
            return dict(targets=sorted(receipt.target_unit_ids), damage=expected)

        hand = resolve(board, manual)
        automatic = self.restore()
        selected = self.standard(automatic)
        atomic_json(Path('outcome.json'), dict(manual=manual, hand=hand, standard=selected))
        observed = resolve(automatic, selected, measure=True)
        self.assertEqual(observed, hand)
        atomic_json(Path('outcome.json'), dict(manual=manual, hand=hand, standard=selected, verified=observed))
