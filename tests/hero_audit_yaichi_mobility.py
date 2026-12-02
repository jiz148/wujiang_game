"""R180 formal movement, wooden terrain, and instant teleport opportunities."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.yaichi import YaichiWoodFence
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class YaichiMobilityAudit(MirrorCommonAudit):
    teleport = 'yaichi_teleport'

    @staticmethod
    def move(actor, *steps):
        return dict(type='move', unit_id=actor.unit_id, path=[dict(x=x, y=y) for x, y in steps])

    @staticmethod
    def movement(actor):
        return actor.normal_move_actions_used, actor.normal_move_steps_used, actor.move_used

    @staticmethod
    def cooldown(actor):
        return actor.get_skill('yaichi_teleport').cooldown_remaining

    @staticmethod
    def fence(actor):
        fence = YaichiWoodFence(actor.player_id)
        fence.summoner_id = actor.unit_id
        return fence

    def terrain_entry_exit_and_crossing_have_distinct_move_costs(self):
        actor, ground, flyer = (create_hero(code, side) for code, side in
                                (('excel_r180', 1), ('bard', 2), ('elite_soldier', 2)))
        first_fence, second_fence = self.fence(actor), self.fence(actor)
        flyer.has_flying = True
        board = self.make_board([(actor, 2, 5), (ground, 3, 4), (flyer, 8, 4),
                                 (first_fence, 3, 5), (second_fence, 8, 5)], (ground, flyer, actor))
        for path in (((3, 5),), ((3, 5), (4, 5))):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.move(ground, *path))
        self.assertEqual((ground.position, self.movement(ground)), (core.Position(3, 4), (0, 0, False)))
        self.play(board, self.move(ground, (4, 4)))
        self.assertEqual(ground.position, core.Position(4, 4))
        self.advance(board, flyer)
        self.play(board, self.move(flyer, (8, 5), (8, 6)))
        self.assertEqual((flyer.position, self.movement(flyer)), (core.Position(8, 6), (1, 2, True)))
        self.advance(board, actor)
        self.play(board, self.move(actor, (3, 5)))
        self.assertEqual((actor.position, self.movement(actor)), (core.Position(3, 5), (1, 1, True)))
        self.assertCountEqual(board.units_at(actor.position), [actor, first_fence])
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(actor, (4, 5)))
        self.advance(board, actor)
        self.play(board, self.move(actor, (4, 5)))
        self.assertEqual((actor.position, self.movement(actor)), (core.Position(4, 5), (1, 1, True)))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(actor, (5, 5)))
        self.advance(board, actor)
        rock = core.Position(5, 5)
        board.special_terrain_cells.add((rock.x, rock.y))
        self.assertFalse(board.units_at(rock))
        self.play(board, self.move(actor, (5, 5), (6, 5)))
        self.assertEqual((actor.position, self.movement(actor)), (core.Position(6, 5), (0, 0, False)))
        self.play(board, self.move(actor, (7, 5)))
        self.assertEqual((actor.position, self.movement(actor)), (core.Position(7, 5), (1, 1, True)))

    def standard_crosses_terrain_to_reuse_the_normal_move(self):
        actor, target = create_hero('excel_r180', 1), create_hero('bard', 2)
        fence = self.fence(actor)
        guards = [(create_hero('elite_soldier', 1), 4, y) for y in range(1, 10) if y != 5]
        allies = [(create_hero('bard', 1), 1 + i % 13, 12 + i // 13) for i in range(19)]
        board = self.make_board([(actor, 3, 5), (fence, 4, 5), (target, 13, 5), *guards, *allies],
                                (actor, target))
        actor.current_mana = 0
        for code in (self.teleport, 'yaichi_wood_bow'):
            actor.get_skill(code).cooldown_remaining = 2
        target.current_hp = 0.125
        target.level = 8
        self.assertEqual(board.enemy_units(actor.player_id), [target])
        self.assertGreater(board.distance_between_units(actor, target),
                           actor.normal_move_distance() + actor.targeting_range())
        self.save_board(board, actor, '木篱挡在唯一短路。首移之后仍够不到目标，穿越并重置后能再移动射杀。')
        records = {}
        for mode in ('manual', 'standard'):
            trial = board if mode == 'manual' else self.restore()
            owner, victim = (trial.get_unit(unit.unit_id) for unit in (actor, target))
            controls = (
                self.move(owner, (4, 5), (5, 5), (6, 5), (7, 5)),
                self.move(owner, (8, 5), (9, 5)),
                dict(type='attack', unit_id=owner.unit_id, target_unit_id=victim.unit_id),
            )
            records[mode] = []
            for index, manual in enumerate(controls):
                chosen = manual if mode == 'manual' else ai.choose_turn_bundle_action(
                    trial, trial.current_turn_bundle_units(), 'standard')[0]
                records[mode].append({'action': chosen})
                atomic_json(Path('outcome.json'), records)
                if index < 2:
                    self.assertEqual(chosen.get('type'), 'move')
                else:
                    self.assertEqual((chosen.get('type'), chosen.get('target_unit_id')), ('attack', victim.unit_id))
                wall, cpu = perf_counter(), process_time()
                self.play(trial, chosen)
                elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
                records[mode][-1].update(position=owner.position.to_dict(), movement=self.movement(owner))
                if index == 0:
                    self.assertGreater(owner.position.x, 4)
                    self.assertEqual(self.movement(owner), (0, 0, False))
                    self.assertGreater(trial.distance_between_units(owner, victim), owner.targeting_range())
                    if mode == 'manual':
                        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(trial.all_units()),
                            selection=chosen, samples_wall_cpu_ms=[elapsed],
                            verified_components=['WallGhostTerrainTrait', 'WallGhostResetTrait']))
                elif index == 1:
                    self.assertEqual(owner.normal_move_actions_used, 1)
                    self.assertGreater(owner.normal_move_steps_used, 0)
                    self.assertLessEqual(trial.distance_between_units(owner, victim), owner.targeting_range())
            self.assertNotIn(victim.unit_id, trial.units)
            atomic_json(Path('outcome.json'), records)

    def escape_board(self):
        actor, enemy, ally = (create_hero(code, side) for code, side in
                             (('excel_r180', 1), ('elite_soldier', 2), ('bard', 1)))
        enemy.base_stats.attack = 12
        board = self.make_board([(actor, 2, 3), (enemy, 3, 3), (ally, 2, 7)], (enemy, ally, actor))
        actor.current_hp, actor.current_mana = 0.25, 0
        open_cells = {(0, 3), (1, 3), (2, 4), (4, 3), (14, 2), (15, 2)}
        open_cells.update((u.position.x, u.position.y) for u in board.all_units())
        board.blocked_cells.update((x, y) for x in range(board.width) for y in range(board.height)
                                   if (x, y) not in open_cells)
        return board, actor, enemy, ally

    def instant_repositions_off_turn_and_refreshes_after_four_owner_turns(self):
        board, actor, enemy, ally = self.escape_board()
        for opposing in board.enemy_units(actor.player_id):
            opposing.base_stats.attack_range = 2 if opposing is enemy else 1
        origin = actor.position
        manual = self.skill(actor, self.teleport, x=14, y=2)
        for x, y in ((2, 3), (3, 3), (13, 2), (16, 2)):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(actor, self.teleport, x=x, y=y))
        self.assertEqual((actor.position, actor.current_mana, self.cooldown(actor)), (origin, 0, 0))
        self.save_board(board, actor, '敌将行动中，矢一近身残血，只有远端两格安全。正式瞬移后推进四次本人交班。')
        results = {}
        for mode in ('manual', 'standard'):
            trial = board if mode == 'manual' else self.restore()
            owner, hostile, friend = (trial.get_unit(unit.unit_id) for unit in (actor, enemy, ally))
            self.assertIs(trial.current_turn_unit(), hostile)
            eligible = trial.instant_action_units_for_player(owner.player_id)
            self.assertIn(owner, eligible)
            chosen = manual if mode == 'manual' else ai.choose_instant_action(trial, eligible, 'standard')
            results[mode] = dict(choice=chosen, cooldowns=[])
            atomic_json(Path('outcome.json'), results)
            self.assertIsNotNone(chosen)
            self.assertEqual((chosen.get('skill_code'), trial.build_queued_action(chosen).speed), (self.teleport, 3))
            self.play(trial, chosen)
            self.assertIn(owner.position, (core.Position(14, 2), core.Position(15, 2)))
            self.assertGreater(origin.distance_to(owner.position), owner.normal_move_distance())
            self.assertEqual((owner.current_hp, owner.current_mana, self.movement(owner), self.cooldown(owner)),
                             (0.25, 0, (0, 0, False), 4))
            recast = self.skill(owner, self.teleport, x=1, y=3)
            with self.assertRaises(core.ActionError):
                trial.perform_action(recast)
            for before in (4, 3, 2, 1):
                self.advance(trial, friend)
                self.assertEqual(self.cooldown(owner), before)
                self.advance(trial, owner)
                self.assertEqual(self.cooldown(owner), before)
                with self.assertRaises(core.ActionError):
                    trial.perform_action(recast)
                self.advance(trial, hostile)
                self.assertEqual(self.cooldown(owner), before - 1)
                results[mode]['cooldowns'].append(before - 1)
            mana = owner.current_mana
            self.play(trial, recast)
            self.assertEqual((owner.position, owner.current_mana, self.cooldown(owner),
                              owner.get_skill(self.teleport).uses_this_battle), (core.Position(1, 3), mana, 4, 2))
            results[mode].update(recast=recast, final=owner.position.to_dict())
            atomic_json(Path('outcome.json'), results)

    def instant_teleport_exposes_legal_reaction_landing_and_escapes(self):
        board, actor, enemy, _ = self.escape_board()
        incoming = self.skill(enemy, 'machine_gun', cells=[dict(x=x, y=3) for x in (2, 1, 0)])
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertIn(actor.unit_id, board.pending_chain.queued_action.target_unit_ids)
        self.save_board(board, actor, '真实机枪马上命中残血矢一，瞬移作为速度3连锁可以脱离原区。')
        passing = self.restore()
        self.settle(passing)
        self.assertNotIn(actor.unit_id, passing.units)
        options = board.reaction_snapshot_for(actor)['actions']
        option = next(item for item in options if item['action_code'] == self.teleport)
        manual = dict(type='chain_react', unit_id=actor.unit_id, action_code=self.teleport, x=14, y=2)
        self.play(board, manual)
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana, self.cooldown(actor)),
                         (core.Position(14, 2), 0.25, 0, 4))
        trial = self.restore()
        owner = trial.get_unit(actor.unit_id)
        offered = trial.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(trial, owner, offered, 'standard')
        selection_ms = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        actual = dict(manual=manual, manual_hp=actor.current_hp, chains=options,
                      standard=chosen, skipped_destroyed=True)
        atomic_json(Path('outcome.json'), actual)
        self.assertEqual(option['chain_speed'], 3)
        self.assertTrue(option['preview']['requires_target'])
        self.assertIn(core.Position(14, 2).to_dict(), option['preview']['cells'])
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.get('action_code'), self.teleport)
        wall, cpu = perf_counter(), process_time()
        self.play(trial, chosen)
        resolution_ms = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertIn(owner.position, (core.Position(14, 2), core.Position(15, 2)))
        self.assertEqual((owner.current_hp, owner.current_mana, self.cooldown(owner)), (0.25, 0, 4))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(trial.all_units()),
            selection=chosen, candidates=len(offered), samples_wall_cpu_ms=[selection_ms],
            resolution_wall_cpu_ms=resolution_ms, verified_components=[self.teleport]))
        atomic_json(Path('outcome.json'), actual | dict(standard_hp=owner.current_hp, position=owner.position.to_dict()))
