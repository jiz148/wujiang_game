"""R195's native two active common skills and flight on signed 30-unit boards."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_strawman_haste_harden import StrawmanHasteHardenAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import FlyingTrait, InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BestiariCommonAudit(StrawmanHasteHardenAudit):
    @staticmethod
    def spend_gale(board, actor):
        gale = actor.get_skill('gladiator_gale')
        gale.sync_turn_scope(board)
        gale.uses_this_turn = 1

    @staticmethod
    def isolate_target(board, actor, target):
        for unit in board.all_units():
            unit.current_mana = 0
            if unit.player_id != actor.player_id and unit is not target:
                unit.cannot_attack = True
                unit.add_status(InvincibleUntilActionStatus(), source=unit)
        target.current_hp, target.base_stats.defense = 0.25, 3
        target.shields = target.dodge_charges = 0

    def standard_native_pierce_double_kills_and_reopens_at_the_next_slot(self):
        owner = create_hero('excel_r195', 1)
        first, second, shielded = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([(owner, 0, 5), (first, 1, 6), (second, 2, 7), (shielded, 0, 4)],
                                (owner, shielded))
        self.spend_gale(board, owner)
        owner.cannot_move = True
        for enemy in (first, second, shielded):
            enemy.current_mana, enemy.base_stats.defense, enemy.dodge_charges = 0, 3, 0
            enemy.shields = 0
        first.current_hp = second.current_hp = 0.25
        shielded.current_hp, shielded.max_health, shielded.shields = 4, 4, 1
        pierce = owner.get_skill('pierce')
        self.assertEqual((pierce.mana_cost, pierce.max_uses_per_turn), (1.5, 2))
        main = self.skill(owner, 'pierce', cells=[dict(x=1, y=6), dict(x=2, y=7)])
        clipped = self.skill(owner, 'pierce', cells=[dict(x=0, y=4)])
        owner.current_mana = 1
        with self.assertRaises(core.ActionError):
            board.perform_action(main)
        self.assertEqual((owner.current_mana, pierce.uses_this_turn), (1, 0))
        owner.current_mana = 3
        for invalid in (self.skill(owner, 'pierce', target_unit_id=first.unit_id),
                        self.skill(owner, 'pierce', cells=[dict(x=1, y=6)]),
                        self.skill(owner, 'pierce', cells=[dict(x=2, y=7), dict(x=3, y=8)])):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((owner.current_mana, pierce.uses_this_turn), (3, 0))

        def poor_line(world):
            owner_live, foil = [world.get_unit(unit.unit_id) for unit in (owner, shielded)]
            self.assertEqual(world.build_queued_action(clipped).target_unit_ids, [foil.unit_id])
            self.play(world, clipped)
            self.assertEqual((owner_live.current_mana, foil.current_hp, foil.total_shields()), (1.5, 4, 0))
            self.assertEqual([world.get_unit(unit.unit_id).current_hp for unit in (first, second)], [0.25, 0.25])
            return dict(clipped=clipped, both_targets_survived=True, shield_consumed=True)

        def settle(world, action, *, automatic):
            caster, foil = [world.get_unit(unit.unit_id) for unit in (owner, shielded)]
            skill = caster.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), 'pierce')
            declared = world.build_queued_action(action)
            self.assertCountEqual(declared.target_unit_ids, [first.unit_id, second.unit_id])
            self.assertCountEqual(declared.target_cells, [core.Position(1, 6), core.Position(2, 7)])
            self.assertFalse(declared.payload['ignore_shield'])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((caster.current_mana, skill.uses_this_turn), (1.5, 1))
            self.play(world, clipped)
            self.assertEqual((caster.current_mana, skill.uses_this_turn, foil.current_hp, foil.total_shields()),
                             (0, 2, 4, 0))
            caster.gain_mana(1.5)
            with self.assertRaises(core.ActionError):
                world.perform_action(clipped)
            self.assertEqual((caster.current_mana, skill.uses_this_turn), (1.5, 2))
            self.advance(world, foil)
            self.advance(world, caster)
            mana = caster.current_mana
            self.play(world, clipped)
            self.assertEqual((caster.current_mana, skill.uses_this_turn, foil.current_hp), (mana - 1.5, 1, 3.5))
            return dict(defeated=[first.unit_id, second.unit_id], third_use_rejected=True, next_turn_hp=foil.current_hp)

        self.compare_buff(board, owner, '30单位。原生斜线穿刺双杀，裁边反例只能破盾；下一本人轮真实重放。',
                          main, settle, poor_line)

    def standard_haste_enables_an_eight_step_approach_and_expires_on_unused_turn(self):
        owner, victim = create_hero('excel_r195', 1), create_hero('bard', 2)
        origin, short, landing = core.Position(3, 5), core.Position(8, 5), core.Position(11, 5)
        board = self.make_board([(owner, origin.x, origin.y), (victim, 12, 5)], (owner, victim))
        self.spend_gale(board, owner)
        self.isolate_target(board, owner, victim)
        haste, hit = self.skill(owner, 'shensu'), self.attack(owner, victim)
        move = self.walk(owner, landing)
        self.assertEqual((owner.normal_move_distance(), owner.targeting_range()), (5, 1))
        owner.current_mana = 0.5
        with self.assertRaises(core.ActionError):
            board.perform_action(haste)
        self.assertEqual((owner.current_mana, owner.position, owner.normal_move_actions_used), (0.5, origin, 0))
        owner.current_mana = 2
        for invalid in (move, hit):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)

        def controls(world):
            source = world.get_unit(owner.unit_id)
            self.play(world, self.walk(source, short))
            self.assertEqual((source.position, source.normal_move_steps_used), (short, 5))
            with self.assertRaises(core.ActionError):
                world.perform_action(hit)
            self.assertEqual(world.get_unit(victim.unit_id).current_hp, 0.25)
            unused = self.restore()
            source = unused.get_unit(owner.unit_id)
            self.play(unused, haste)
            self.assertEqual((source.position, source.current_mana, source.normal_move_distance()), (origin, 1, 8))
            self.advance(unused, source)
            self.assertEqual((source.normal_move_distance(), source.get_skill('shensu').uses_this_turn), (5, 0))
            self.assertIsNone(source.get_status('神速'))
            self.play(unused, haste)
            self.assertEqual((source.normal_move_distance(), source.get_skill('shensu').uses_this_turn), (8, 1))
            return dict(ordinary_five_steps_no_hit=True, unused_haste_expired=True, next_turn_haste_reopened=True)

        def settle(world, selected, *, automatic):
            source = world.get_unit(owner.unit_id)
            buff = source.get_skill('shensu')
            self.assertEqual(selected.get('skill_code'), 'shensu')
            self.play(world, selected)
            self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used,
                              source.normal_move_distance(), buff.uses_this_turn), (origin, 1, 0, 8, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(haste)
            self.assertEqual((source.current_mana, buff.uses_this_turn), (1, 1))
            step = self.choose(world, source)[0] if automatic else move
            self.assertEqual(step.get('type'), 'move')
            self.play(world, step)
            self.assertEqual((source.normal_move_actions_used, source.normal_move_steps_used,
                              source.normal_move_distance()), (1, 8, 5))
            self.assertIsNone(source.get_status('神速'))
            self.assertIn(victim.unit_id, world.basic_attack_target_ids_for_payload(source))
            strike = self.choose(world, source)[0] if automatic else hit
            self.assertEqual((strike.get('type'), strike.get('target_unit_id')), ('attack', victim.unit_id))
            self.play(world, strike)
            self.assertNotIn(victim.unit_id, world.units)
            if automatic:
                atomic_json(Path('settlement.json'), dict(action=step, effects=dict(attack=strike, defeated=victim.unit_id)))
            return dict(target_defeated=True, moved_eight=True, haste_consumed=True, same_turn_reuse_rejected=True)

        self.compare_buff(board, owner, '30单位。普通5步不能攻击，标准与手动先神速再走8步并实际击破。',
                          haste, settle, controls)

    def standard_flight_crosses_blockers_to_the_only_lethal_landing(self):
        owner, victim = create_hero('excel_r195', 1), create_hero('bard', 2)
        screen = [create_hero('bard', 1) for _ in range(9)]
        start, landing = core.Position(2, 4), core.Position(7, 4)
        board = self.make_board([(owner, start.x, start.y), (victim, 8, 4),
                                 *((unit, 3, y) for y, unit in enumerate(screen))], (owner, victim))
        self.spend_gale(board, owner)
        self.isolate_target(board, owner, victim)
        terrain = {(4, y) for y in range(9)}
        occupied = {unit.position for unit in screen}
        board.special_terrain_cells.update(terrain)
        board.blocked_cells.update((7, y) for y in range(9) if y != 4)
        move = self.walk(owner, landing, path=[core.Position(x, 4) for x in range(3, 8)])
        hit = self.attack(owner, victim)
        self.assertEqual((owner.has_flying, owner.normal_move_distance(), owner.targeting_range()), (True, 5, 1))
        for invalid in (self.walk(owner, screen[4].position), self.walk(owner, core.Position(7, 5)),
                        self.walk(owner, core.Position(-1, 4)), self.walk(owner, core.Position(8, 3)), hit):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((owner.position, owner.normal_move_actions_used, victim.current_hp), (start, 0, 0.25))
        self.save_board(board, owner, '30单位。越过占格和地形后，五格内仅(7,4)可实际攻击并击破。')

        ground = self.restore()
        ground_owner = ground.get_unit(owner.unit_id)
        FlyingTrait.refresh_flight_state(ground_owner, suppressing=True)
        self.assertFalse(ground_owner.has_flying)
        with self.assertRaises(core.ActionError):
            ground.perform_action(move)
        self.assertEqual((ground_owner.position, ground_owner.normal_move_actions_used), (start, 0))

        short = self.restore()
        short_owner = short.get_unit(owner.unit_id)
        self.play(short, self.walk(short_owner, core.Position(6, 4)))
        self.assertEqual((short_owner.position, short_owner.normal_move_steps_used), (core.Position(6, 4), 4))
        with self.assertRaises(core.ActionError):
            short.perform_action(hit)
        self.assertEqual(short.get_unit(victim.unit_id).current_hp, 0.25)

        def settle(world, action, *, automatic):
            source = world.get_unit(owner.unit_id)
            native_move = core.Battle.move_unit
            paths = []

            def observe(live, actor, *args, **kwargs):
                context = native_move(live, actor, *args, **kwargs)
                if live is world and actor is source and not context.via_skill:
                    paths.append(tuple(context.path))
                return context

            self.assertEqual((action.get('type'), action.get('x'), action.get('y')), ('move', 7, 4))
            with patch.object(core.Battle, 'move_unit', observe):
                self.play(world, action)
            routes = list(dict.fromkeys(paths))
            self.assertEqual(len(routes), 1)
            route, = routes
            self.assertEqual((len(route), route[0], route[-1]), (6, start, landing))
            self.assertIn(route[1], occupied)
            self.assertIn((route[2].x, route[2].y), terrain)
            self.assertEqual((source.position, source.normal_move_actions_used, source.normal_move_steps_used),
                             (landing, 1, 5))
            strike = self.choose(world, source)[0] if automatic else hit
            self.assertEqual((strike.get('type'), strike.get('target_unit_id')), ('attack', victim.unit_id))
            self.play(world, strike)
            self.assertNotIn(victim.unit_id, world.units)
            return dict(path=[cell.to_dict() for cell in route], landing=source.position.to_dict(),
                        attack=strike, defeated=victim.unit_id)

        manual = settle(board, move, automatic=False)
        standard = self.restore()
        command, sample, candidates = self.choose(standard, standard.get_unit(owner.unit_id))
        result = dict(manual=manual, standard_choice=command, ground_rejected=True, short_rejected=True)
        atomic_json(Path('outcome.json'), result)
        self.assertIsNotNone(command)
        self.assertGreater(candidates, 0)
        actual = settle(standard, command, automatic=True)
        self.assertEqual((actual['landing'], actual['defeated']), (manual['landing'], manual['defeated']))
        atomic_json(Path('outcome.json'), result | dict(standard=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=candidates, choice=command, samples_wall_cpu_ms=[sample],
                    verified_components=['FlyingTrait'], selection='真人与标准从同盘越过占格及地形后实际击破'))
