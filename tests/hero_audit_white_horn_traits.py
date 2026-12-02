"""R190 2-by-2 flight and actual damage-based guard on signed boards."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class WhiteHornTraitsAudit(MirrorCommonAudit):
    guard = '白角龙战意守护'
    attack = staticmethod(JeraTravelAudit.attack)
    walk = staticmethod(JeraTravelAudit.walk)
    choose = staticmethod(JeraTravelAudit.standard_choice)

    @staticmethod
    def spend_specials(board, actor):
        for code in ('white_miracle', 'fatal_horn_drill'):
            skill = actor.get_skill(code)
            skill.sync_turn_scope(board)
            skill.uses_this_turn = 1
        for code in ('silver_gale', 'black_gale'):
            actor.get_skill(code).uses_this_battle = 1

    def compare_native(self, board, actor, label, control, settle):
        self.save_board(board, actor, label)
        manual = settle(board, control, automatic=False)
        world = self.restore()
        action, sample, count = self.choose(world, world.get_unit(actor.unit_id))
        out = dict(manual=control, manual_result=manual, standard_choice=action)
        atomic_json(Path('outcome.json'), out)
        self.assertIsNotNone(action)
        actual = settle(world, action, automatic=True)
        self.assertEqual(actual, manual)
        self.assertGreater(count, 0)
        atomic_json(Path('outcome.json'), out | dict(standard_result=actual))
        return action, sample, count

    def standard_flies_with_all_four_cells_then_hits_from_the_outer_edge(self):
        actor, target = create_hero('excel_r190', 1), create_hero('bard', 2)
        travelers = [create_hero('bard', 1) for _ in range(8)]
        fixtures = [(actor, 2, 4), (target, 8, 5)]
        fixtures.extend((unit, 4, y) for unit, y in zip(travelers, range(1, 9)))
        board = self.make_board(fixtures, (actor, target))
        self.spend_specials(board, actor)
        for unit in board.all_units():
            unit.current_mana = 0
        target.current_hp, target.base_stats.defense = 0.25, 0
        origin, landing = core.Position(2, 4), core.Position(6, 4)
        screen = {unit.position for unit in travelers}
        terrain = {core.Position(5, y) for y in range(0, 10)}
        board.special_terrain_cells.update((cell.x, cell.y) for cell in terrain)
        board.blocked_cells.update((7, y) for y in range(0, 10) if y not in (4, 5))
        board.blocked_cells.add((6, 3))
        first_cells = {core.Position(x, y) for x in (2, 3) for y in (4, 5)}
        end_cells = {core.Position(x, y) for x in (6, 7) for y in (4, 5)}
        self.assertEqual((actor.footprint_width, actor.footprint_height, actor.has_flying), (2, 2, True))
        self.assertEqual(set(board.unit_cells(actor)), first_cells)
        self.assertFalse(board.can_place_unit(actor, core.Position(board.width - 1, 4), ignore=actor))
        self.assertEqual(board.units_at(core.Position(3, 4), ignore=actor), [])
        for destination in (core.Position(3, 4), core.Position(5, 3), core.Position(7, 4)):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.walk(actor, destination))
        strike = self.attack(actor, target)
        with self.assertRaises(core.ActionError):
            board.perform_action(strike)
        movement = self.walk(actor, landing, path=[core.Position(x, 4) for x in range(3, 7)])

        def settle(world, action, *, automatic):
            owner = world.get_unit(actor.unit_id)
            self.assertEqual((action.get('type'), action.get('x'), action.get('y')), ('move', 6, 4))
            paths = []
            native = core.Battle.move_unit

            def observe(live, unit, *args, **kwargs):
                ctx = native(live, unit, *args, **kwargs)
                if live is world and unit.unit_id == owner.unit_id:
                    paths.append(tuple(ctx.path))
                return ctx

            with patch.object(core.Battle, 'move_unit', observe):
                self.play(world, action)
            self.assertEqual(len(paths), 1)
            actual_path = paths[0]
            self.assertEqual((actual_path[0], actual_path[-1], len(actual_path)), (origin, landing, 5))
            crossed = {cell for anchor in actual_path[1:-1] for cell in world.unit_cells_at(owner, anchor)}
            self.assertTrue(crossed & screen)
            self.assertTrue(crossed & terrain)
            self.assertEqual(set(world.unit_cells(owner)), end_cells)
            self.assertEqual((owner.normal_move_actions_used, owner.normal_move_steps_used), (1, 4))
            self.assertEqual([world.get_unit(unit.unit_id).position for unit in travelers],
                             [unit.position for unit in travelers])
            hit = self.choose(world, owner)[0] if automatic else strike
            self.assertEqual((hit.get('type'), hit.get('target_unit_id')), ('attack', target.unit_id))
            self.play(world, hit)
            self.assertNotIn(target.unit_id, world.units)
            return dict(landing=landing.to_dict(), covered=sorted((c.x, c.y) for c in end_cells),
                        crossed_units=True, crossed_terrain=True, target_defeated=True)

        selected, sample, count = self.compare_native(board, actor,
            '30单位。由真实2×2本体飞过一列同伴与一列地形，保持四格足迹并由外缘接普攻击破。',
            movement, settle)
        grounded = self.restore()
        source = grounded.get_unit(actor.unit_id)
        FlyingTrait.refresh_flight_state(source, suppressing=True)
        self.assertFalse(source.has_flying)
        self.assertEqual(set(grounded.unit_cells(source)), first_cells)
        with self.assertRaises(core.ActionError):
            grounded.perform_action(movement)
        self.assertEqual((source.position, source.normal_move_actions_used), (origin, 0))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=count, choice=selected, samples_wall_cpu_ms=[sample],
                    verified_components=['FlyingTrait'], selection='标准飞过占格和地形后从四格身体外沿普攻击破'))

    def standard_double_hit_heals_and_creates_independent_owner_turn_guards(self):
        actor = create_hero('excel_r190', 1)
        first, second, shielded, attacker = [create_hero('bard', 2) for _ in range(4)]
        board = self.make_board([(actor, 4, 5), (first, 6, 5), (second, 7, 5), (shielded, 4, 4),
                                (attacker, 9, 5)], (actor, attacker, shielded))
        self.spend_specials(board, actor)
        actor.current_mana, actor.current_hp, actor.max_health = 1.5, 1, 4
        for unit in (first, second, shielded, attacker):
            unit.current_mana, unit.base_stats.defense = 0, 1
        first.current_hp = second.current_hp = 0.25
        shielded.current_hp, shielded.max_health, shielded.shields = 4, 4, 1
        attacker.base_stats.attack, attacker.base_stats.attack_range = 5, 4
        pierce = self.skill(actor, 'pierce', cells=[dict(x=x, y=5) for x in (6, 7)])
        to_shield = self.attack(actor, shielded)

        def states(source):
            return (source.current_hp, source.stat('defense'),
                    sum(status.name == self.guard for status in source.statuses))

        def settle(world, action, *, automatic):
            owner, foil, attacker_live = [world.get_unit(unit.unit_id) for unit in (actor, shielded, attacker)]
            self.assertEqual(action.get('skill_code'), 'pierce')
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids,
                                  [first.unit_id, second.unit_id])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((states(owner), owner.current_mana), ((1.5, 6, 2), 0))
            self.play(world, to_shield)
            self.assertEqual((foil.total_shields(), foil.current_hp, states(owner)), (0, 4, (1.5, 6, 2)))
            self.advance(world, attacker_live)
            self.assertEqual(states(owner), (1.5, 6, 2))
            self.play(world, self.attack(attacker_live, owner))
            self.assertEqual(states(owner), (1.25, 6, 2))
            self.advance(world, owner)
            self.assertEqual(states(owner), (1.25, 6, 2))
            self.play(world, to_shield)
            self.assertEqual((foil.current_hp, states(owner)), (3.5, (1.5, 7, 3)))
            self.advance(world, attacker_live)
            self.assertEqual(states(owner), (1.5, 5, 1))
            self.advance(world, owner)
            self.assertEqual(states(owner), (1.5, 5, 1))
            self.advance(world, attacker_live)
            self.assertEqual(states(owner), (1.5, 4, 0))
            return dict(double=[1.5, 6, 2], shield_only=[1.5, 6, 2], intervening_damage=0.25,
                        later_hit=[1.5, 7, 3], next_owner_end=[1.5, 5, 1], later_owner_end=[1.5, 4, 0])

        selected, sample, count = self.compare_native(board, actor,
            '30单位。实伤各回1/4血。即使最大血设为4也各回0.25，各叠一层守，实际本人回合分别到期。',
            pierce, settle)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=count, choice=selected, samples_wall_cpu_ms=[sample],
                    verified_components=['WhiteHornSustainTrait'], selection='真实双中技能使白角龙回复两次并实际叠守'))
