"""R188's native flight and the dynamically granted Companion Travel."""

from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class JeraTravelAudit(MirrorCommonAudit):
    travel_code = 'companion_travel'

    @staticmethod
    def walk(source, destination, *, path=()):
        action = dict(type='move', unit_id=source.unit_id, **destination.to_dict())
        if path:
            action['path'] = [cell.to_dict() for cell in path]
        return action

    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    def isolate(self, board, actor, pieces):
        actor.current_mana = 0
        actor.get_skill('sky_sanctuary').uses_this_battle = 1
        for unit in board.all_units():
            unit.current_mana = 0
            if unit not in pieces:
                unit.cannot_attack = True

    @staticmethod
    def standard_choice(board, actor):
        reports = []
        wall, cpu = perf_counter(), process_time()
        with prediction_observer(reports.append):
            choice, _ = ai.choose_turn_bundle_action(board, board.current_turn_bundle_units(), 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        candidates = [len(item['actions']) + len(item['moves']) for report in reports for item in report['candidates']
                      if item['actor'] == actor.unit_id]
        return choice, sample, candidates[-1] if candidates else 0

    def standard_flies_over_a_unit_and_terrain_to_reach_the_only_lethal_line(self):
        actor, victim = create_hero('excel_r188', 1), create_hero('bard', 2)
        screen = [create_hero('bard', 1) for _ in range(3)]
        pieces = [(actor, 2, 4), (victim, 8, 4), *((unit, 3, y) for unit, y in zip(screen, (3, 4, 5)))]
        board = self.make_board(pieces, (actor, victim))
        self.isolate(board, actor, [actor, victim, *screen])
        victim.current_hp, victim.base_stats.defense = 0.75, 2
        terrain = {core.Position(4, y) for y in range(1, 8)}
        board.special_terrain_cells.update((cell.x, cell.y) for cell in terrain)
        board.blocked_cells.update((5, y) for y in range(1, 8) if y != 4)
        start, landing = core.Position(2, 4), core.Position(5, 4)
        witness_path = [core.Position(x, 4) for x in (3, 4, 5)]
        move = self.walk(actor, landing, path=witness_path)
        attack = self.attack(actor, victim)
        self.assertEqual((actor.has_flying, actor.normal_move_distance(), actor.targeting_range()), (True, 3, 3))
        self.assertIn(landing, board.reachable_positions(actor, max_distance=3, use_movement_cost=True))
        for illegal in (self.walk(actor, screen[1].position), self.walk(actor, core.Position(5, 3)),
                        self.walk(actor, core.Position(-1, 4)), self.walk(actor, core.Position(6, 4)), attack):
            with self.assertRaises(core.ActionError):
                board.perform_action(illegal)
        self.assertEqual((actor.position, actor.normal_move_actions_used, victim.current_hp), (start, 0, 0.75))
        self.save_board(board, actor, '30单位，三格移动必跨过友军与地形；唯一出击落格为(5,4)')

        ground = self.restore()
        grounded = ground.get_unit(actor.unit_id)
        FlyingTrait.refresh_flight_state(grounded, suppressing=True)
        self.assertFalse(grounded.has_flying)
        self.assertNotIn(landing, ground.reachable_positions(grounded, max_distance=3, use_movement_cost=True))
        with self.assertRaises(core.ActionError):
            ground.perform_action(move)
        self.assertEqual((grounded.position, grounded.normal_move_actions_used), (start, 0))

        def resolve(world, action, *, automatic):
            source = world.get_unit(actor.unit_id)
            self.assertEqual((action['type'], action['x'], action['y']), ('move', landing.x, landing.y))
            traveled = []
            native_move = core.Battle.move_unit

            def observe(live, unit, *args, **kwargs):
                context = native_move(live, unit, *args, **kwargs)
                if live is world and unit.unit_id == source.unit_id:
                    traveled.append(tuple(context.path))
                return context

            with patch.object(core.Battle, 'move_unit', observe):
                self.play(world, action)
            self.assertEqual(len(traveled), 1)
            path = traveled[0]
            self.assertEqual((len(path), path[0], path[-1]), (4, start, landing))
            self.assertIn(path[1], [unit.position for unit in screen])
            self.assertIn(path[2], terrain)
            self.assertEqual((source.position, source.normal_move_actions_used, source.normal_move_steps_used),
                             (landing, 1, 3))
            self.assertIn(victim.unit_id, world.basic_attack_target_ids_for_payload(source))
            finish = self.standard_choice(world, source)[0] if automatic else attack
            self.assertEqual((finish.get('type'), finish.get('target_unit_id')), ('attack', victim.unit_id))
            self.play(world, finish)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual([(world.get_unit(unit.unit_id).position, world.get_unit(unit.unit_id).current_hp)
                              for unit in screen], [(unit.position, unit.current_hp) for unit in screen])
            return dict(landing=source.position.to_dict(), crossed=[cell.to_dict() for cell in path[1:3]],
                        attacks=source.attacks_used, target_defeated=True)

        hand = resolve(board, move, automatic=False)
        chosen_board = self.restore()
        chosen, elapsed, candidates = self.standard_choice(chosen_board, chosen_board.get_unit(actor.unit_id))
        atomic_json(Path('outcome.json'), dict(manual=move, control=hand, standard_choice=chosen, ground_rejected=True))
        self.assertIsNotNone(chosen)
        self.assertGreater(candidates, 0)
        actual = resolve(chosen_board, chosen, automatic=True)
        self.assertEqual((actual['landing'], actual['attacks'], actual['target_defeated']),
                         (hand['landing'], hand['attacks'], hand['target_defeated']))
        atomic_json(Path('outcome.json'), dict(manual=move, control=hand, standard_choice=chosen,
                    standard=actual, ground_rejected=True))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=candidates, verified_components=['FlyingTrait'], choice=chosen,
                    samples_wall_cpu_ms=[elapsed], selection='标准AI真实飞越友方与地形并接普攻击破'))

    def standard_uses_current_allied_companion_travel_then_loses_the_grant_with_its_donor(self):
        actor, donor, opponent, victim, hunter = [create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('excel_r061', 1), ('excel_r061', 2), ('bard', 2), ('bard', 2))]
        self.assertNotIn(self.travel_code, actor.skill_map())
        board = self.make_board([(actor, 0, 4), (donor, 7, 4), (opponent, 1, 0), (victim, 11, 4), (hunter, 7, 1)],
                                (actor, hunter, donor, opponent))
        self.isolate(board, actor, [actor, donor, opponent, victim, hunter])
        good, bad = core.Position(8, 4), core.Position(6, 4)
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(donor.position)
                                   if cell not in (good, bad))
        victim.current_hp, victim.base_stats.defense = 0.75, 2
        donor.current_hp = 0.25
        hunter.base_stats.attack, hunter.base_stats.attack_range = 12, 3
        self.assertNotIn(self.travel_code, donor.skill_map())
        self.assertIn(self.travel_code, actor.skill_map())

        def travel(anchor, cell):
            return self.skill(actor, self.travel_code, target_unit_id=anchor.unit_id, dest_x=cell.x, dest_y=cell.y)

        attack = self.attack(actor, victim)
        forward, retreat = travel(donor, good), travel(donor, bad)
        self.assertEqual(board.distance_between_units(actor, donor), 7)
        with self.assertRaises(core.ActionError):
            board.perform_action(forward)
        self.assertEqual((actor.position, actor.get_skill(self.travel_code).uses_this_turn), (core.Position(0, 4), 0))
        self.play(board, self.walk(actor, core.Position(1, 4)))
        self.assertEqual((actor.normal_move_actions_used, board.distance_between_units(actor, donor)), (1, 6))
        self.assertTrue(board.unit_target_in_range_and_line(actor, opponent, 6))
        preview = next(item['preview'] for item in board.action_snapshot_for(actor)['actions']
                       if item['code'] == self.travel_code)
        self.assertEqual((preview['selection']['mode'], preview['target_unit_ids']),
                         ('unit_then_destination', [donor.unit_id]))
        self.assertCountEqual(preview['destinations_by_target'][donor.unit_id], [good.to_dict(), bad.to_dict()])
        for rejected in (travel(opponent, core.Position(2, 0)), travel(donor, donor.position),
                         travel(donor, core.Position(7, 3)), travel(donor, core.Position(9, 4)), attack):
            with self.assertRaises(core.ActionError):
                board.perform_action(rejected)
        self.save_board(board, actor, '30单位，洁拉已用尽普通移动动作，范6内同伴仅为真实己方豹头人，东侧才进入合法攻击线。')

        near = self.restore()
        self.play(near, retreat)
        self.assertEqual(near.get_unit(actor.unit_id).position, bad)
        with self.assertRaises(core.ActionError):
            near.perform_action(attack)

        def resolve(world, action, *, automatic):
            owner, anchor, enemy = (world.get_unit(unit.unit_id) for unit in (actor, donor, hunter))
            self.assertEqual((action.get('skill_code'), action.get('target_unit_id')),
                             (self.travel_code, anchor.unit_id))
            destination = core.Position(action['dest_x'], action['dest_y'])
            self.assertIn(destination, (good, bad))
            grant = owner.get_skill(self.travel_code)
            self.play(world, action)
            self.assertEqual((owner.position, owner.current_mana, owner.normal_move_actions_used,
                              owner.normal_move_steps_used, grant.uses_this_turn), (destination, 0, 1, 1, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(retreat if destination == good else forward)
            attack_targets = world.basic_attack_target_ids_for_payload(owner)
            finish = self.standard_choice(world, owner)[0] if automatic else attack
            if finish is not None:
                self.play(world, finish)
            if automatic:
                target_still_alive = victim.unit_id in world.units
                target_hp = world.get_unit(victim.unit_id).current_hp if target_still_alive else 0
                atomic_json(Path('outcome.json'), dict(manual=forward, control=hand, standard_choice=action,
                            observed_landing=destination.to_dict(), committed_followup=finish,
                            actual_attack_candidates=attack_targets, intended_target_hp=target_hp,
                            intended_target_defeated=not target_still_alive))
            self.assertIn(victim.unit_id, attack_targets)
            self.assertIsNotNone(finish)
            self.assertEqual((finish.get('type'), finish.get('target_unit_id')), ('attack', victim.unit_id))
            self.assertNotIn(victim.unit_id, world.units)
            self.advance(world, owner)
            self.assertEqual(grant.uses_this_turn, 0)
            self.play(world, retreat)
            self.assertEqual((owner.position, owner.normal_move_actions_used, grant.uses_this_turn), (bad, 0, 1))
            self.advance(world, enemy)
            self.play(world, self.attack(enemy, anchor))
            self.assertNotIn(anchor.unit_id, world.units)
            self.assertEqual(grant.choices(world, owner), {})
            self.play(world, dict(type='end_turn'))
            self.assertNotIn(self.travel_code, owner.skill_map())
            return dict(landing=good.to_dict(), alternate=bad.to_dict(), target_defeated=True, grant_expired=True)

        hand = resolve(board, forward, automatic=False)
        chosen_board = self.restore()
        chosen, elapsed, candidates = self.standard_choice(chosen_board, chosen_board.get_unit(actor.unit_id))
        atomic_json(Path('outcome.json'), dict(manual=forward, control=hand, standard_choice=chosen))
        self.assertIsNotNone(chosen)
        actual = resolve(chosen_board, chosen, automatic=True)
        self.assertEqual(actual, hand)
        atomic_json(Path('outcome.json'), dict(manual=forward, control=hand, standard_choice=chosen, standard=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=candidates, verified_components=[self.travel_code], choice=chosen,
                    samples_wall_cpu_ms=[elapsed], selection='标准AI选同伴东侧落格并实际接普攻击破'))
