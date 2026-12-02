"""R180 replays for true timber exit and a separately granted team attack."""

from pathlib import Path
from time import perf_counter, process_time

from wujiang.tactical.rooms.synergy import synergy_counts
from hero_audit_yaichi_fence import YaichiFenceAudit
from hero_audit_zanci_traits import ZanciTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class YaichiGapsAudit(YaichiFenceAudit):
    def real_wood_fence_prevents_ordinary_exit_but_a_flyer_exits(self):
        actor, ground, flyer = [create_hero(code, side) for code, side in (
            ('excel_r180', 1), ('excel_r178', 2), ('excel_r188', 2))]
        board = self.board([(actor, 2, 5), (ground, 1, 4), (flyer, 5, 7)], (actor, ground, flyer))
        self.assertFalse(ground.has_flying)
        self.assertTrue(flyer.has_flying)
        cast = self.lay(actor, 4, 4, 3)
        self.play(board, cast)
        fence = self.fences(board, actor)
        self.assertEqual(set(fence), set(self.border(4, 4, 3)))

        self.advance(board, ground)
        ground.current_mana = 1
        leap = self.skill(ground, 'fly_leap', x=4, y=4)
        self.play(board, leap)
        self.assertEqual((ground.position, ground.has_flying, ground.current_mana,
                          ground.normal_move_actions_used, ground.normal_move_steps_used),
                         (core.Position(4, 4), False, 0, 0, 0))
        self.assertCountEqual(board.units_at(ground.position), [ground, fence[ground.position]])
        leave = self.walk(ground, 4, 3)
        self.assertNotIn(core.Position(4, 3), board.reachable_positions(
            ground, max_distance=ground.normal_move_distance(), use_movement_cost=True))
        with self.assertRaises(core.ActionError):
            board.perform_action(leave)
        self.assertEqual((ground.position, ground.normal_move_actions_used, ground.normal_move_steps_used),
                         (core.Position(4, 4), 0, 0))

        self.advance(board, flyer)
        self.play(board, self.walk(flyer, 5, 6))
        self.assertCountEqual(board.units_at(flyer.position), [flyer, fence[flyer.position]])
        self.advance(board, flyer)
        self.assertEqual((flyer.position, flyer.normal_move_actions_used, flyer.normal_move_steps_used),
                         (core.Position(5, 6), 0, 0))
        self.assertIn(fence[flyer.position], board.units_at(flyer.position))
        flight = self.walk(flyer, 5, 7)
        self.play(board, flight)
        self.assertEqual((flyer.position, flyer.normal_move_actions_used, flyer.normal_move_steps_used),
                         (core.Position(5, 7), 1, 1))
        atomic_json(Path('outcome.json'), dict(cast=cast, grounded_leap=leap, ground_exit=leave,
                    ground_exit_rejected=True, flyer_exit=flight, flyer_final=flyer.position.to_dict()))

    def archer_gets_and_standard_uses_the_teamwide_free_pierce(self):
        from types import SimpleNamespace
        from wujiang.tactical.rooms.synergy_effects import SynergyField

        actor, first, second, decoy = (create_hero(code, side) for code, side in (
            ('excel_r180', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        sponsors = [create_hero('excel_r' + code, 1) for code in ('041', '047', '055')]
        pieces = [(actor, 4, 3), (first, 3, 3), (second, 2, 3), (decoy, 4, 5)]
        pieces.extend((sponsor, 6, i) for i, sponsor in enumerate(sponsors))
        board = self.board(pieces, (actor, first), width=9, height=9, thirty=True)
        self.assertEqual((actor.hero_code, actor.role), ('excel_r180', '弓箭'))
        roster = [SimpleNamespace(code=u.hero_code) for u in sponsors]
        tags = {u.hero_code: {name: getattr(u, name) for name in ('role', 'race', 'attribute')} for u in sponsors}

        def sword_tier(members):
            return next(e for e in synergy_counts(members, tags) if (e['category'], e['name']) == ('role', '剑士'))

        ability = 'chess_synergy_pierce'
        self.assertEqual(sword_tier(roster[:2])['tier'], 0)
        active = sword_tier(roster)
        self.assertEqual(active['tier'], 1)
        self.assertNotIn(ability, actor.skill_map())
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(ability, actor.skill_map())
        self.assertNotIn(ability, first.skill_map())
        for foe in (first, second):
            foe.base_stats.defense, foe.current_hp = 1, 0.25
            foe.current_mana = 0
        decoy.max_health = decoy.current_hp = 1.25
        decoy.base_stats.defense = 1
        decoy.current_mana = 0
        self.play(board, self.attack(actor, decoy))
        self.assertEqual(actor.attacks_used, actor.attack_actions_per_turn())
        witnesses = [first, second, decoy]
        self.assertEqual([unit.current_hp for unit in witnesses], [0.25, 0.25, 0.25])
        actor.current_mana, actor.cannot_move = 0, True
        actor.get_skill('yaichi_wood_bow').cooldown_remaining = 2
        actor.get_skill('yaichi_teleport').cooldown_remaining = 3
        cells = [dict(x=x, y=3) for x in (3, 2)]
        hand = self.skill(actor, ability, cells=cells)
        alternative = self.skill(actor, ability, cells=[dict(x=4, y=y) for y in (4, 5)])
        self.assertFalse(actor.get_skill('remote_pierce').can_use(board, actor)[0])
        self.save_board(board, actor, '实到30。普攻已实用，三个同等级敌人各剩0.25血，西线可击破两个，南线可击破一个。')

        def act(world, choice):
            owner = world.get_unit(actor.unit_id)
            self.assertEqual(choice.get('skill_code'), ability)
            targets = world.build_queued_action(choice).target_unit_ids
            self.play(world, choice)
            self.assertEqual((owner.current_mana, owner.get_skill('remote_pierce').uses_this_turn,
                              owner.get_skill(ability).uses_this_turn), (0, 0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(hand)
            survivors = {unit.unit_id: world.get_unit(unit.unit_id).current_hp for unit in witnesses
                         if unit.unit_id in world.units}
            return dict(targets=sorted(targets), survivors=survivors,
                        defeated=sorted(unit.unit_id for unit in witnesses if unit.unit_id not in survivors))

        worse = act(self.restore(), alternative)
        self.assertEqual(worse, dict(targets=[decoy.unit_id], defeated=[decoy.unit_id],
                                     survivors={first.unit_id: 0.25, second.unit_id: 0.25}))
        better = act(board, hand)
        expected = sorted([first.unit_id, second.unit_id])
        self.assertEqual(better, dict(targets=expected, defeated=expected, survivors={decoy.unit_id: 0.25}))
        record = dict(manual=hand, manual_result=better, inferior=alternative, inferior_result=worse)
        atomic_json(Path('outcome.json'), record)
        standard = self.restore()
        source = standard.get_unit(actor.unit_id)
        initial_units = len(standard.all_units())
        wall, cpu = perf_counter(), process_time()
        chosen, candidates = ZanciTraitsAudit.standard_turn(standard, source)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        record['standard'] = chosen
        atomic_json(Path('outcome.json'), record)
        self.assertGreaterEqual(candidates, 2)
        record['standard_result'] = act(standard, chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(record['standard_result'], better)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=initial_units, candidates=candidates,
                    seed=self.audit_spec['seed'], verified_components=[ability], choice=chosen,
                    samples_wall_cpu_ms=[elapsed], selection='三剑士羁绊授予弓箭矢一，标准AI实用免费穿刺'))
