"""R194's native Flight and Pierce, on signed 30-unit Standard AI boards."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_strawman_haste_harden import StrawmanHasteHardenAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import FlyingTrait, InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AlexanderCommonAudit(StrawmanHasteHardenAudit):
    @staticmethod
    def spend_hurricane(board, actor):
        hurricane = actor.get_skill('battle_hurricane')
        hurricane.sync_turn_scope(board)
        hurricane.uses_this_turn = 1

    def standard_flight_crosses_units_and_terrain_to_a_lethal_attack(self):
        owner, victim = create_hero('excel_r194', 1), create_hero('bard', 2)
        screen = [create_hero('bard', 1) for _ in range(9)]
        board = self.make_board([(owner, 2, 4), (victim, 10, 4), *[(unit, 3, y) for y, unit in enumerate(screen)]],
                                (owner, victim))
        self.spend_hurricane(board, owner)
        for unit in board.all_units():
            unit.current_mana = 0
            if unit.player_id != owner.player_id and unit is not victim:
                unit.cannot_attack = True
                unit.add_status(InvincibleUntilActionStatus(), source=unit)
        victim.current_hp, victim.base_stats.defense = 0.75, 3
        screen_cells = {unit.position for unit in screen}
        terrain = {core.Position(4, y) for y in range(9)}
        board.special_terrain_cells.update((cell.x, cell.y) for cell in terrain)
        board.blocked_cells.update((6, y) for y in range(9) if y != 4)
        start, landing = core.Position(2, 4), core.Position(6, 4)
        control = self.walk(owner, landing, path=[core.Position(x, 4) for x in (3, 4, 5, 6)])
        short = self.walk(owner, core.Position(5, 4))
        hit = self.attack(owner, victim)
        self.assertEqual((owner.has_flying, owner.normal_move_distance(), owner.targeting_range()), (True, 4, 4))
        self.assertTrue(owner.skill_non_damage_effects_blocked())
        for invalid in (self.walk(owner, screen[4].position), self.walk(owner, core.Position(6, 5)),
                        self.walk(owner, core.Position(-1, 4)), self.walk(owner, core.Position(7, 4)), hit):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((owner.position, owner.normal_move_actions_used, victim.current_hp), (start, 0, 0.75))
        self.save_board(board, owner, '30单位，飞过单位及地形，四格内唯一可兑现击破的落点(6,4)。')

        grounded = self.restore()
        ground_owner = grounded.get_unit(owner.unit_id)
        FlyingTrait.refresh_flight_state(ground_owner, suppressing=True)
        self.assertFalse(ground_owner.has_flying)
        with self.assertRaises(core.ActionError):
            grounded.perform_action(control)
        self.assertEqual((ground_owner.position, ground_owner.normal_move_actions_used), (start, 0))

        short_world = self.restore()
        short_owner = short_world.get_unit(owner.unit_id)
        self.play(short_world, short)
        self.assertEqual(short_owner.position, core.Position(5, 4))
        with self.assertRaises(core.ActionError):
            short_world.perform_action(hit)
        self.assertEqual(short_world.get_unit(victim.unit_id).current_hp, 0.75)

        def settle(world, move, *, automatic):
            source = world.get_unit(owner.unit_id)
            native_move = core.Battle.move_unit
            paths = []

            def witness(live, actor, *args, **kwargs):
                ctx = native_move(live, actor, *args, **kwargs)
                if live is world and actor is source and not ctx.via_skill:
                    paths.append(tuple(ctx.path))
                return ctx

            self.assertEqual((move.get('type'), move.get('x'), move.get('y')), ('move', landing.x, landing.y))
            with patch.object(core.Battle, 'move_unit', witness):
                self.play(world, move)
            unique_paths = list(dict.fromkeys(paths))
            self.assertEqual(len(unique_paths), 1)
            route = unique_paths[0]
            self.assertEqual((len(route), route[0], route[-1]), (5, start, landing))
            self.assertIn(route[1], screen_cells)
            self.assertIn(route[2], terrain)
            self.assertEqual((source.position, source.normal_move_actions_used, source.normal_move_steps_used),
                             (landing, 1, 4))
            follow = self.choose(world, source)[0] if automatic else hit
            self.assertEqual((follow.get('type'), follow.get('target_unit_id')), ('attack', victim.unit_id))
            world.perform_action(follow)
            while world.pending_chain is not None and world.pending_damage_choice is None:
                world.perform_action({'type': 'chain_skip'})
            prompt = world.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id']), ('attack_swap', owner.unit_id))
            hand = dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=screen[4].unit_id)
            response = ai.choose_damage_choice_action(world) if automatic else hand
            self.assertIn(response['target_unit_id'], prompt['options'])
            self.play(world, response)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((source.normal_move_actions_used, source.normal_move_steps_used, source.attacks_used), (1, 4, 1))
            return dict(path=[cell.to_dict() for cell in route], moved_to=landing.to_dict(),
                        followup=follow, swap=response, defeated=True)

        hand_result = settle(board, control, automatic=False)
        live = self.restore()
        selected, sample, count = self.choose(live, live.get_unit(owner.unit_id))
        result = dict(manual=control, manual_result=hand_result, standard_choice=selected,
                      grounded_move_rejected=True, nearer_move_cannot_attack=True)
        atomic_json(Path('outcome.json'), result)
        self.assertIsNotNone(selected)
        self.assertGreater(count, 0)
        actual = settle(live, selected, automatic=True)
        self.assertEqual((actual['moved_to'], actual['defeated']), (hand_result['moved_to'], True))
        atomic_json(Path('outcome.json'), result | dict(standard_result=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=count, choice=selected, samples_wall_cpu_ms=[sample],
                    verified_components=['FlyingTrait'], selection='正式跨占格与地形飞行后由唯一攻击位击破'))

    def standard_pierce_chooses_a_two_target_line_and_reopens_only_next_own_turn(self):
        owner, first, second, shielded = [create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('bard', 2), ('bard', 2), ('excel_r191', 2))]
        board = self.make_board([(owner, 0, 5), (first, 1, 6), (second, 2, 7), (shielded, 0, 4)],
                                (owner, shielded))
        self.spend_hurricane(board, owner)
        owner.cannot_move = True
        for unit in (first, second, shielded):
            unit.current_mana, unit.base_stats.defense = 0, 4
        first.current_hp = second.current_hp = 0.25
        shielded.current_hp, shielded.max_health, shielded.shields = 4, 4, 1
        diagonal = self.skill(owner, 'pierce', cells=[dict(x=1, y=6), dict(x=2, y=7)])
        clipped = self.skill(owner, 'pierce', cells=[dict(x=0, y=4)])
        native = owner.get_skill('pierce')
        self.assertEqual((native.mana_cost, native.max_uses_per_turn), (1.5, 2))
        owner.current_mana = 1
        with self.assertRaises(core.ActionError):
            board.perform_action(diagonal)
        self.assertEqual((owner.current_mana, native.uses_this_turn), (1, 0))
        owner.current_mana = 3
        for invalid in (self.skill(owner, 'pierce', target_unit_id=first.unit_id),
                        self.skill(owner, 'pierce', cells=[dict(x=1, y=6)]),
                        self.skill(owner, 'pierce', cells=[dict(x=2, y=7), dict(x=3, y=8)])):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)

        def poor_line(world):
            source, foil = [world.get_unit(unit.unit_id) for unit in (owner, shielded)]
            self.assertEqual(world.build_queued_action(clipped).target_unit_ids, [foil.unit_id])
            self.play(world, clipped)
            self.assertEqual((source.current_mana, foil.current_hp, foil.total_shields()), (1.5, 4, 0))
            self.assertEqual([world.get_unit(unit.unit_id).current_hp for unit in (first, second)], [0.25, 0.25])
            return dict(clipped_shield_removed=True, both_enemies_alive=True)

        def settle(world, action, *, automatic):
            actor, foil = [world.get_unit(unit.unit_id) for unit in (owner, shielded)]
            skill = actor.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), 'pierce')
            queued = world.build_queued_action(action)
            self.assertCountEqual(queued.target_unit_ids, [first.unit_id, second.unit_id])
            self.assertCountEqual(queued.target_cells, [core.Position(1, 6), core.Position(2, 7)])
            self.assertFalse(queued.payload['ignore_shield'])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((actor.current_mana, skill.uses_this_turn, actor.position), (1.5, 1, core.Position(0, 5)))
            self.play(world, clipped)
            self.assertEqual((actor.current_mana, skill.uses_this_turn, foil.current_hp, foil.total_shields()),
                             (0, 2, 4, 0))
            actor.gain_mana(1.5)
            with self.assertRaises(core.ActionError):
                world.perform_action(clipped)
            self.assertEqual((actor.current_mana, skill.uses_this_turn), (1.5, 2))
            self.advance(world, foil)
            foil.current_mana = 1.5
            prior_hp = actor.current_hp
            self.play(world, self.skill(foil, 'pierce', cells=[dict(x=0, y=5), dict(x=0, y=6)]))
            self.assertEqual(actor.current_hp, prior_hp - 0.5)
            self.advance(world, actor)
            self.play(world, clipped)
            self.assertEqual((actor.current_mana, skill.uses_this_turn, foil.current_hp), (0, 1, 3.5))
            return dict(defeated_two=True, shield_blocked=True, third_rejected=True, next_turn_paid_hit=True,
                        skill_damage_received=0.5)

        self.compare_buff(board, owner, '30单位，斜线穿刺双杀优于仅破盾的裁边线，真实敌方穿刺仍对本体造成伤害。',
                          diagonal, settle, poor_line)
