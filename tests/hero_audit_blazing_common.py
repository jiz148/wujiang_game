"""Formal R173 blast, leap, protection and a genuine team-granted skill."""

from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts
from wujiang.tools.ai_stress import atomic_json


class BlazeLaterEntrant(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('爆炎声明受体对照')
        self.evader_id, self.entrant_id = evader.unit_id, entrant.unit_id
        self.vacated = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == 'blaze_breath'
                and reaction.actor_id == self.evader_id and reaction.payload.get('action_code') == 'evasion'):
            battle.move_unit(battle.get_unit(self.entrant_id), self.vacated, via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, max_distance=1)


class BlazingCommonAudit(MirrorCommonAudit):
    @staticmethod
    def square(left, top):
        return [dict(x=x, y=y) for x in (left, left + 1) for y in (top, top + 1)]

    @staticmethod
    def standard(board):
        return ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')[0]

    @staticmethod
    def other_specials_spent(actor):
        actor.get_skill('sky_fire').uses_this_battle = 1
        for code in ('blazing_charge', 'fire_vortex'):
            actor.get_skill(code).cooldown_remaining = 1

    def standard_blaze_hits_two_out_of_direct_range_and_checks_resources(self):
        actor, first, second, ally, guarded = (create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 1), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (first, 9, 5), (second, 9, 6), (ally, 8, 4), (guarded, 7, 8)],
                                (actor, guarded))
        actor.current_mana, actor.cannot_move = 5, True
        self.other_specials_spent(actor)
        for target in (first, second, ally):
            target.current_hp, target.base_stats.defense, target.current_mana = 0.25, 5, 0
        guarded.shields = 1
        cast = self.skill(actor, 'blaze_breath', cells=self.square(8, 5))
        bad = self.skill(actor, 'blaze_breath', cells=self.square(8, 4))
        shield_cast = self.skill(actor, 'blaze_breath', cells=self.square(7, 7))
        self.assertTrue(all(not board.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                            for unit in (first, second)))
        for area in (self.square(9, 5), self.square(8, 5)[:-1]):
            with self.assertRaises(core.ActionError):
                board.perform_action(cast | {'cells': area})
        self.assertEqual(actor.current_mana, 5)
        self.save_board(board, actor, '范3边缘的2×2可击中范外双敌，偏一格误伤友军且漏敌')
        other = self.restore()
        self.play(other, bad)
        self.assertNotIn(first.unit_id, other.units)
        self.assertNotIn(ally.unit_id, other.units)
        self.assertIn(second.unit_id, other.units)

        def resolve(world, selected):
            source = world.get_unit(actor.unit_id)
            guard = world.get_unit(guarded.unit_id)
            skill = source.get_skill('blaze_breath')
            queued = world.build_queued_action(selected)
            self.assertCountEqual(queued.target_unit_ids, (first.unit_id, second.unit_id))
            self.assertFalse(queued.payload['ignore_shield'])
            self.play(world, selected)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((source.current_mana, skill.uses_this_turn, world.get_unit(ally.unit_id).current_hp),
                             (3, 1, 0.25))
            self.play(world, shield_cast)
            self.assertEqual((source.current_mana, skill.uses_this_turn, guard.current_hp, guard.total_shields()),
                             (1, 2, 1, 0))
            source.current_mana = 4
            with self.assertRaises(core.ActionError):
                world.perform_action(shield_cast)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (4, 2))
            self.advance(world, source)
            source.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(shield_cast)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1, 0))
            source.current_mana = 2
            self.play(world, shield_cast)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 1))
            self.assertNotIn(guarded.unit_id, world.units)
            return dict(defeated=list(queued.target_unit_ids), ally_hp=0.25, used_twice=True, next_mana=0)

        self.compare(board, actor, '30单位完整标准AI用爆炎处理范外双敌且不误伤友军', cast, resolve)

    def blaze_keeps_declared_recipients_and_allows_a_clipped_corner(self):
        actor, evader, entrant, immune, plain = (create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('excel_r168', 2), ('elite_soldier', 2),
            ('elite_soldier', 2), ('elite_soldier', 1)))
        board = self.make_board([(actor, 5, 5), (evader, 8, 5), (entrant, 7, 4), (immune, 9, 5), (plain, 8, 6)],
                                (actor, evader))
        actor.traits.append(BlazeLaterEntrant(evader, entrant).bind(actor))
        immune.magic_immunity, immune.shields = True, 1
        evader.current_mana, plain.base_stats.defense = 0.5, 4
        actor.current_mana = 2
        selected = self.skill(actor, 'blaze_breath', cells=self.square(8, 5))
        board.perform_action(selected)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids,
                              [evader.unit_id, immune.unit_id, plain.unit_id])
        evasion = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=8, y=4)
        self.play(board, evasion)
        self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (core.Position(8, 4), 1, 0))
        self.assertEqual((entrant.position, entrant.current_hp), (core.Position(8, 5), 1))
        self.assertEqual((plain.current_hp, immune.current_hp, immune.total_shields(), actor.current_mana),
                         (0.5, 1, 1, 0))

        corner_actor, corner, outside = (create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        edge = self.make_board([(corner_actor, 3, 3), (corner, 0, 0), (outside, 1, 0)], (corner_actor, corner))
        corner_actor.current_mana = 2
        corner.current_hp = 0.25
        control = self.skill(corner_actor, 'blaze_breath', cells=[dict(x=0, y=0)])
        self.assertEqual(edge.build_queued_action(control).target_unit_ids, [corner.unit_id])
        self.play(edge, control)
        self.assertNotIn(corner.unit_id, edge.units)
        self.assertEqual((outside.current_hp, corner_actor.current_mana), (1, 0))
        atomic_json(Path('outcome.json'), dict(cast=selected, evasion=evasion, late_hp=entrant.current_hp,
                    staying_friend_hp=plain.current_hp, immune_hp=immune.current_hp,
                    cut_corner=control, corner_witness_hp=outside.current_hp))

    def standard_uses_the_blaze_made_lethal_by_actual_sun(self):
        actor, enemy, witness = (create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (enemy, 9, 5), (witness, 13, 9)], (actor, witness))
        actor.current_mana, actor.cannot_move = 2, True
        for code in ('blazing_charge', 'fire_vortex'):
            actor.get_skill(code).cooldown_remaining = 1
        enemy.current_hp, enemy.base_stats.defense = 0.25, 6
        cast = self.skill(actor, 'blaze_breath', cells=self.square(8, 5))
        self.save_board(board, actor, '范外敌剩四分之一血，守6。无烈日的爆炎只能伤0.125')
        plain = self.restore()
        self.play(plain, cast)
        self.assertEqual(plain.get_unit(enemy.unit_id).current_hp, 0.125)
        self.play(board, self.skill(actor, 'sky_fire'))
        self.assertTrue(board.unit_in_weather('烈日', actor))
        self.save_board(board, actor, '天火实际结算后，同一发爆炎足够击破守6范外敌人')
        self.play(board, cast)
        self.assertNotIn(enemy.unit_id, board.units)
        ready = self.restore()
        chosen = self.standard(ready)
        atomic_json(Path('outcome.json'), dict(manual=cast, standard=chosen, no_sun_hp=0.125,
                    manual_defeated=enemy.unit_id not in board.units))
        self.assertEqual(chosen.get('skill_code'), 'blaze_breath')
        self.play(ready, chosen)
        self.assertNotIn(enemy.unit_id, ready.units)

    def standard_leaps_over_an_ally_to_reach_a_real_attack(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('elite_soldier', 1), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (ally, 6, 5), (enemy, 11, 5)], (actor, enemy))
        board.blocked_cells.update((x, y) for x in range(4, 12) for y in (4, 6))
        board.blocked_cells.add((4, 5))
        actor.current_mana, enemy.current_hp = 1, 0.25
        self.other_specials_spent(actor)
        origin, landing = actor.position, core.Position(8, 5)
        control = self.skill(actor, 'fly_leap', **landing.to_dict())
        attack = dict(type='attack', unit_id=actor.unit_id, target_unit_id=enemy.unit_id)
        with self.assertRaises(core.ActionError):
            board.perform_action(dict(type='move', unit_id=actor.unit_id, **landing.to_dict()))
        with self.assertRaises(core.ActionError):
            board.perform_action(attack)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(actor, 'fly_leap', x=7, y=5))
        self.assertEqual((actor.position, actor.current_mana), (origin, 1))
        self.save_board(board, actor, '直道同队挡住普通移动。飞跃穿过后实到三格外站位，进入普攻范围')

        def land(world, selected, free_choice=False):
            source, target, helper = [world.get_unit(unit.unit_id) for unit in (actor, enemy, ally)]
            skill = source.get_skill('fly_leap')
            self.assertEqual(selected.get('skill_code'), 'fly_leap')
            self.play(world, selected)
            self.assertEqual((source.position, helper.position, source.current_mana, skill.uses_this_turn),
                             (landing, core.Position(6, 5), 0, 1))
            source.current_mana = 1
            back = self.skill(source, 'fly_leap', **origin.to_dict())
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1, 1))
            follow = self.standard(world) if free_choice else attack
            self.assertEqual((follow.get('type'), follow.get('target_unit_id')), ('attack', target.unit_id))
            self.play(world, follow)
            self.assertNotIn(enemy.unit_id, world.units)
            self.advance(world, source)
            self.play(world, back)
            self.assertEqual((source.position, source.current_mana, skill.uses_this_turn), (origin, 0, 1))
            return dict(leap=selected, attack=follow, eliminated=target.unit_id, landing=landing.to_dict())

        manual = land(board, control)
        standard = self.restore()
        selected = self.standard(standard)
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=selected))
        actual = land(standard, selected, free_choice=True)
        self.assertEqual(actual['eliminated'], manual['eliminated'])
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=actual))

    def standard_protects_self_in_two_real_hostile_turns(self):
        actor, friendly, first, later = (create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('elite_soldier', 1), ('n', 2), ('bard', 2)))
        board = self.make_board([(actor, 4, 3), (friendly, 3, 3), (first, 2, 3), (later, 4, 2)],
                                (first, later, actor))
        actor.current_hp, actor.current_mana = 0.25, 2
        friendly.current_hp = friendly.max_health = 4
        first.base_stats.attack = later.base_stats.attack = 9
        later.base_attack_actions_per_turn = 2
        incoming = self.skill(first, 'pierce', cells=[dict(x=3, y=3), dict(x=4, y=3)])
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [actor.unit_id, friendly.unit_id])
        self.assertEqual(actor.get_skill('protection').chain_speed, 2)
        self.save_board(board, actor, '30单位，甲先真实区域致命击打两人，乙随后再攻，保护只覆盖本人')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)
        control = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')

        def resolve(world, payload):
            owner, ally, attacker = [world.get_unit(unit.unit_id) for unit in (actor, friendly, later)]
            skill = owner.get_skill('protection')
            original = world.pending_chain.queued_action
            self.assertEqual(payload.get('action_code'), 'protection')
            self.play(world, payload)
            self.assertEqual((owner.current_hp, ally.current_hp, owner.current_mana, owner.total_shields(),
                              ally.total_shields(), skill.uses_this_turn), (0.25, 3, 1, 1, 0, 1))
            self.assertFalse(skill.can_react_to(world, owner, original)[0])
            self.advance(world, attacker)
            self.assertEqual(owner.total_shields(), 0)
            action = dict(type='attack', unit_id=later.unit_id, target_unit_id=owner.unit_id)
            world.perform_action(action)
            self.assertIn('protection', {r['action_code'] for r in world.reaction_snapshot_for(owner)['actions']})
            self.play(world, control)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), skill.uses_this_battle),
                             (0.25, 0, 1, 2))
            self.play(world, action)
            self.assertEqual((owner.current_hp, owner.total_shields(), skill.uses_this_turn), (0.25, 0, 1))
            return dict(own_hp=owner.current_hp, friend_hp=ally.current_hp, mana=owner.current_mana, uses=skill.uses_this_battle)

        expected = resolve(board, control)
        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        choices = restored.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(restored, owner, choices, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=control, expected=expected, chosen=selected))
        self.assertIsNotNone(selected)
        self.assertEqual(resolve(restored, selected), expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(choices), choice=selected,
                    verified_components=['protection'], samples_wall_cpu_ms=[sample],
                    selection='真实区域致命攻击中标准AI用保护保存本人'))

    def swordsman_teammates_grant_the_mage_one_free_pierce(self):
        actor, one, two = (create_hero('excel_r173', 1), create_hero('elite_soldier', 2), create_hero('elite_soldier', 2))
        swordsmen = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r172')]
        witness = create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (one, 6, 5), (two, 7, 5), (witness, 10, 10),
                                 *((unit, 1 + i, 0) for i, unit in enumerate(swordsmen))], (actor, witness))
        profiles = {u.hero_code: {key: getattr(u, key) for key in ('role', 'race', 'attribute')}
                    for u in (*swordsmen, actor)}
        pieces = [SimpleNamespace(code=hero.hero_code) for hero in (*swordsmen, actor)]

        def sword_row(team):
            return next(row for row in synergy_counts(team, profiles) if (row['category'], row['name']) == ('role', '剑士'))

        code = 'chess_synergy_pierce'
        self.assertEqual(actor.role, '法师')
        self.assertEqual((sword_row(pieces[1:])['tier'], sword_row(pieces)['tier']), (0, 1))
        self.assertNotIn(code, actor.skill_map())
        field = SynergyField({1: [sword_row(pieces)]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(code, actor.skill_map())
        self.assertNotIn(code, one.skill_map())
        actor.current_mana, actor.cannot_move = 0, True
        actor.attacks_used = actor.attack_actions_per_turn()
        self.other_specials_spent(actor)
        one.current_hp = two.current_hp = 0.25
        control = self.skill(actor, code, cells=[dict(x=6, y=5), dict(x=7, y=5)])

        def resolve(world, selected):
            owner = world.get_unit(actor.unit_id)
            skill = owner.get_skill(code)
            self.assertCountEqual(world.build_queued_action(selected).target_unit_ids, (one.unit_id, two.unit_id))
            self.play(world, selected)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (one, two)))
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.advance(world, owner)
            self.play(world, control)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 1))
            return dict(victims=[one.unit_id, two.unit_id], mana=owner.current_mana)

        self.compare(board, actor, '本体是法师，己侧三名真剑士令本体获得羁绊穿刺，零魔双杀', control, resolve)
