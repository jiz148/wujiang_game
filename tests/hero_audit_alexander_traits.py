"""R194 rules exercised through regular declarations, reactions, and turn order."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AlexanderTraitsAudit(MirrorCommonAudit):
    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def respond(actor, choice):
        return dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=choice)

    def resolve_windows(self, world):
        while world.pending_chain is not None and world.pending_damage_choice is None:
            world.perform_action({'type': 'chain_skip'})

    def formation(self, world, donor, actor, witness, destinations):
        for step, (target, cell) in enumerate(zip((actor, witness), destinations), 1):
            prompt = world.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['action_name']),
                             ('formation', donor.unit_id, f'剑斗布阵第{step}位'))
            selection = f'{target.unit_id}@{cell.x},{cell.y}'
            self.assertIn(selection, prompt['options'])
            world.perform_action(self.respond(donor, selection))
            self.resolve_windows(world)
        self.assertIsNone(world.pending_damage_choice)

    @staticmethod
    def stats(actor):
        status = actor.get_status('亚历山大协同增益')
        return dict(attack=actor.stat('attack'), defense=actor.stat('defense'),
                    duration=status.duration if status is not None else 0,
                    hurricane=actor.get_skill('battle_hurricane').uses_this_turn,
                    position=actor.position.to_dict())

    def allied_off_turn_formation_expires_at_the_end_of_the_following_owner_turn(self):
        actor, donor, gale, enemy = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('excel_r193', 1), ('excel_r195', 1), ('bard', 2)))
        world = self.make_board([(actor, 10, 6), (donor, 3, 6), (gale, 7, 6), (enemy, 12, 6)],
                                (gale, actor, enemy, donor))
        base = self.stats(actor)
        action = self.skill(gale, 'gladiator_gale', choice_code=f'swap:{donor.unit_id}',
                            cells=[dict(x=7, y=y) for y in range(5, 0, -1)])
        self.save_board(world, actor, '队友暴风接真实布阵，在其他武将回合移动亚历山大')
        wall, cpu = perf_counter(), process_time()
        world.perform_action(action)
        self.resolve_windows(world)
        self.formation(world, donor, actor, enemy, (core.Position(8, 6), core.Position(7, 7)))
        elapsed = [[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]]
        moved = self.stats(actor)
        self.assertIs(world.current_turn_unit(), gale)
        self.advance(world, actor)
        following = self.stats(actor)
        self.advance(world, enemy)
        expired = self.stats(actor)
        atomic_json(Path('outcome.json'), dict(base=base, moved=moved, following=following, expired=expired,
                    enemy=enemy.position.to_dict(), opening=action))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                    candidates=1, seed=self.audit_spec['seed'], action=action,
                    samples_wall_cpu_ms=elapsed, selection='真实暴风与两次手动布阵触发协同',
                    verified_components=['AlexanderMovedByAllyTrait']))
        self.assertEqual((moved['attack'], moved['defense']), (base['attack'] + 1, base['defense'] + 1))
        self.assertEqual(moved['position'], dict(x=8, y=6))
        self.assertEqual(following, moved)
        self.assertEqual(expired, base | dict(position=dict(x=8, y=6)))

    def allied_formation_reopens_an_already_spent_hurricane_in_the_same_owner_turn(self):
        actor, donor, friend, enemy = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('excel_r193', 1), ('bard', 1), ('bard', 2)))
        world = self.make_board([(actor, 3, 6), (donor, 7, 6), (friend, 2, 8), (enemy, 3, 5)],
                                (actor, enemy, donor, friend))
        hurricane = actor.get_skill('battle_hurricane')

        def cast_payload():
            occupied = {unit.position for unit in world.all_units()}
            cells = next(pattern for pattern in hurricane.patterns(world, actor) if occupied.isdisjoint(pattern))
            return self.skill(actor, hurricane.code, cells=[cell.to_dict() for cell in cells])

        spell = cast_payload()
        base = self.stats(actor)
        self.play(world, spell)
        self.assertEqual(hurricane.uses_this_turn, 1)
        with self.assertRaises(core.ActionError):
            world.perform_action(spell)
        before = self.stats(actor)
        enemy.dodge_charges = 1
        hp = enemy.current_hp
        world.perform_action(self.attack(actor, enemy))
        self.resolve_windows(world)
        prompt = world.pending_damage_choice
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('attack_swap', actor.unit_id))
        self.assertIn(donor.unit_id, prompt['options'])
        world.perform_action(self.respond(actor, donor.unit_id))
        self.resolve_windows(world)
        self.formation(world, donor, actor, enemy, (core.Position(4, 6), core.Position(2, 6)))
        self.assertIs(world.current_turn_unit(), actor)
        reopened = self.stats(actor)
        self.assertEqual((actor.position, donor.position, enemy.current_hp), (core.Position(4, 6), core.Position(3, 6), hp))
        spells = [spell, cast_payload()]
        self.play(world, spells[-1])
        self.assertEqual((hurricane.uses_this_turn, hurricane.uses_this_battle), (1, 2))
        self.advance(world, enemy)
        survives_first = self.stats(actor)
        self.advance(world, actor)
        following = self.stats(actor)
        self.advance(world, enemy)
        expired = self.stats(actor)
        atomic_json(Path('outcome.json'), dict(spells=spells, before=before, reopened=reopened,
                    survives_first=survives_first, following=following, expired=expired))
        self.assertEqual(reopened, before | dict(position=dict(x=4, y=6), attack=base['attack'] + 1,
                         defense=base['defense'] + 1, duration=2, hurricane=0))
        self.assertEqual((survives_first['duration'], following['duration'], following['attack']),
                         (1, 1, base['attack'] + 1))
        self.assertEqual((expired['duration'], expired['attack'], expired['defense']),
                         (0, base['attack'], base['defense']))

    def forced_attack_swap_offers_a_mounted_body_once_and_checks_the_rider_landing(self):
        actor, rider, enemy = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('excel_r177', 1), ('bard', 2)))
        world = self.make_board([(actor, 3, 5), (rider, 9, 8), (enemy, 4, 5)], (actor, enemy, rider))
        actor.current_mana = 0
        enemy.dodge_charges = 1
        health = enemy.current_hp
        mount = world.mounted_unit_for(rider)
        self.assertIsNotNone(mount)
        original_offset = (rider.position.x - mount.position.x, rider.position.y - mount.position.y)
        initial_actor, initial_mount = actor.position, mount.position
        footprint = world.unit_cells_at(mount, initial_actor)
        extra_cell = next(cell for cell in footprint if cell != initial_actor)
        world.blocked_cells.add((extra_cell.x, extra_cell.y))
        attack = self.attack(actor, enemy)
        world.perform_action(attack)
        self.resolve_windows(world)
        prompt = world.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('attack_swap', actor.unit_id))
        options = list(prompt['options'])
        self.assertIn(mount.unit_id, options)
        with self.assertRaises(core.ActionError):
            world.perform_action(self.respond(actor, 'decline'))
        if rider.unit_id in options:
            with core.battle_state_rollback(world, ai_probe=False):
                self.play(world, self.respond(actor, rider.unit_id))
                broken = world.mounted_unit_for(rider) is mount and rider.position not in world.unit_cells(mount)
        else:
            broken = False
        self.play(world, self.respond(actor, mount.unit_id))
        actual = [unit.position.to_dict() for unit in (actor, mount, rider)]
        atomic_json(Path('outcome.json'), dict(attack=attack, options=options, illegal=extra_cell.to_dict(),
                    initial=[initial_actor.to_dict(), initial_mount.to_dict()], actual=actual,
                    split_rider_movement=broken, remaining_enemy_hp=enemy.current_hp))
        self.assertNotIn(rider.unit_id, options)
        self.assertEqual(actor.position, initial_mount)
        self.assertNotEqual(mount.position, initial_actor)
        self.assertEqual(rider.position, mount.position.offset(*original_offset))
        self.assertIs(world.mounted_unit_for(rider), mount)
        self.assertIn(rider.position, world.unit_cells(mount))
        self.assertEqual(enemy.current_hp, health)
        self.assertEqual(self.stats(actor)['duration'], 0)

    def skill_guard_blocks_self_buff_reaction_and_enemy_control_but_allows_damage(self):
        actor, enemy, bystander, support = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('excel_r181', 2), ('bard', 1), ('excel_r192', 1)))
        world = self.make_board([(actor, 5, 5), (enemy, 5, 4), (bystander, 8, 4), (support, 2, 5)],
                                (actor, enemy, bystander, support))
        actor.max_health = actor.current_hp = 5
        actor.current_mana = 3
        actor.shields = enemy.shields = bystander.shields = 0
        initial = (actor.current_hp, actor.current_mana, actor.stat('defense'), actor.total_shields())
        harden = self.skill(actor, 'harden')
        with self.assertRaises(core.ActionError):
            world.perform_action(harden)
        self.assertEqual((actor.current_hp, actor.current_mana, actor.stat('defense'), actor.total_shields()), initial)
        self.assertFalse(actor.has_status('变硬'))
        self.advance(world, enemy)
        eye = self.skill(enemy, 'iro_eye', target_unit_id=actor.unit_id)
        self.save_board(world, actor, '受定向控制及技能伤害，非伤害免疫只抵消束缚和自身技能增益')
        guard_boundary = []
        wall, cpu = perf_counter(), process_time()
        try:
            self.play(world, eye)
        except core.ActionError as exc:
            guard_boundary.append(str(exc))
        elapsed = [[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]]
        self.assertFalse(actor.has_status('六武冢之眼束缚'))
        for _ in range(3):
            self.advance(world, enemy)
        self.play(world, self.skill(enemy, 'iro_eye', target_unit_id=bystander.unit_id))
        self.assertTrue(bystander.has_status('六武冢之眼束缚'))
        enemy.base_stats.attack = 9
        enemy.current_mana = 2
        world.perform_action(self.attack(enemy, actor))
        chain = world.pending_chain
        self.assertIsNotNone(chain)
        self.assertIn(actor.unit_id, chain.queued_action.target_unit_ids)
        self.assertEqual(chain.current_unit_id(), support.unit_id)
        options = [option.action_code for option in world.available_reaction_options(actor, chain.queued_action)]
        self.assertNotIn('protection', options)
        self.assertFalse(actor.get_skill('protection').can_react_to(world, actor, chain.queued_action)[0])
        with self.assertRaises(core.ActionError):
            world.perform_action(dict(type='chain_react', unit_id=actor.unit_id, action_code='protection'))
        self.resolve_windows(world)
        after_attack = actor.current_hp
        pierce = self.skill(enemy, 'pierce', cells=[dict(x=5, y=y) for y in (5, 6)])
        self.play(world, pierce)
        actual = (actor.current_hp, actor.current_mana, actor.stat('defense'), actor.total_shields())
        atomic_json(Path('outcome.json'), dict(eye=eye, skill_block=guard_boundary, harden=harden, pierce=pierce,
                    chain_options=options, initial=initial, after=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                    candidates=1, seed=self.audit_spec['seed'], action=eye,
                    samples_wall_cpu_ms=elapsed, selection='敌方实际六武冢之眼遭非伤害免疫',
                    verified_components=['AlexanderSkillEffectGuardTrait']))
        self.assertLess(actual[0], after_attack)
        self.assertEqual(actual[1:], initial[1:])

    def diagonal_aura_blocks_real_skill_damage_only_for_allies_in_current_square(self):
        actor, inside, outside, enemy = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('bard', 1), ('bard', 1), ('excel_r191', 2)))
        world = self.make_board([(actor, 4, 4), (inside, 6, 6), (outside, 7, 7), (enemy, 5, 5)],
                                (enemy, inside, actor, outside))
        for target in (actor, inside, outside):
            target.max_health = target.current_hp = 8
            target.shields = 0
        enemy.base_stats.attack = 9
        enemy.current_mana = 3
        first = self.skill(enemy, 'pierce', cells=[dict(x=x, y=x) for x in (6, 7)])
        self.assertEqual((inside.magic_immunity, outside.magic_immunity, actor.magic_immunity, enemy.magic_immunity),
                         (True, False, False, False))
        self.save_board(world, actor, '敌人实际穿刺同时命中5×5角内及外一格的两位友军')
        wall, cpu = perf_counter(), process_time()
        self.play(world, first)
        elapsed = [[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]]
        hp = (inside.current_hp, outside.current_hp)
        self.assertEqual(hp[0], 8)
        self.assertLess(hp[1], 8)
        self.play(world, self.attack(enemy, inside))
        physical = inside.current_hp
        self.assertLess(physical, hp[0])
        self.advance(world, inside)
        self.play(world, dict(type='move', unit_id=inside.unit_id, x=6, y=7))
        self.assertFalse(inside.magic_immunity)
        self.advance(world, enemy)
        enemy.current_mana = 3
        second = self.skill(enemy, 'pierce', cells=[dict(x=6, y=y) for y in (6, 7)])
        self.play(world, second)
        final = inside.current_hp
        self.play(world, self.skill(enemy, 'pierce', cells=[dict(x=x, y=x) for x in (4, 3)]))
        atomic_json(Path('outcome.json'), dict(first=first, second=second, inside_hp=hp[0], outside_hp=hp[1],
                    after_physical=physical, after_leaving=final, owner_hp=actor.current_hp))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                    candidates=1, seed=self.audit_spec['seed'], action=first, samples_wall_cpu_ms=elapsed,
                    verified_components=['AlexanderMagicAuraTrait'], selection='真实穿刺对光环内外两名友军结算'))
        self.assertLess(final, physical)
        self.assertLess(actor.current_hp, 8)

    def attack_swap_cannot_move_a_friend_held_by_a_real_eye_bind(self):
        actor, bound, free, enemy = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('bard', 1), ('bard', 1), ('excel_r181', 2)))
        world = self.make_board([(actor, 4, 5), (bound, 8, 5), (free, 2, 3), (enemy, 5, 5)],
                                (enemy, actor, bound, free))
        enemy.current_mana = bound.shields = 0
        eye = self.skill(enemy, 'iro_eye', target_unit_id=bound.unit_id)
        self.play(world, eye)
        self.assertTrue(bound.has_status('六武冢之眼束缚'))
        self.advance(world, actor)
        enemy.dodge_charges = 1
        world.perform_action(self.attack(actor, enemy))
        self.resolve_windows(world)
        prompt = world.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt['kind'], 'attack_swap')
        bound_start = bound.position
        if bound.unit_id in prompt['options']:
            with core.battle_state_rollback(world, ai_probe=False):
                self.play(world, self.respond(actor, bound.unit_id))
                bound_was_moved = bound.position != bound_start
        else:
            bound_was_moved = False
        options = list(prompt['options'])
        self.assertIn(free.unit_id, options)
        self.play(world, self.respond(actor, free.unit_id))
        atomic_json(Path('outcome.json'), dict(eye=eye, offered=options, bound_moved_in_counterexample=bound_was_moved,
                    bound=bound.position.to_dict(), owner=actor.position.to_dict()))
        self.assertNotIn(bound.unit_id, options)
        self.assertEqual((bound.position, actor.position), (bound_start, core.Position(2, 3)))
