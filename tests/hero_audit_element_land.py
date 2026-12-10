"""R007's Thunder God and Plant Growth through the public battle actions."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.element_hunter import PlantGrowthFieldEffect, ThunderGodSummon
from wujiang.tactical.heroes.mechanics.li import ChainPullSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class EnemyThunderField(core.BattleFieldEffect):
    def __init__(self, source_id, target_id, *, damage):
        super().__init__('场地伤害对照', '来源实际轮初结算场地伤害。')
        self.source_id, self.target_id = source_id, target_id
        self.damage = damage

    def on_turn_start(self, battle, active):
        if active.unit_id == self.source_id:
            target = battle.get_unit(self.target_id)
            if self.damage:
                battle.resolve_damage(core.DamageContext(source=active, target=target, attack_power=0,
                                      raw_damage=4, is_skill=True, from_field_effect=True, action_name=self.name))
            else:
                target.alive = False
                battle.cleanup_dead_units()
            battle.remove_field_effect(self)


class ElementLandAudit(MirrorCommonAudit):
    def small_field_board(self, pieces, turn_order):
        random.seed(self.audit_spec['seed'])
        board = core.Battle(width=16, height=16)
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        board.chess_rng = random.Random(self.audit_spec['seed'])
        for unit, x, y in pieces:
            board.add_unit(unit, core.Position(x, y))
        board.configure_turn_order([unit.unit_id for unit in turn_order])
        board.start_battle()
        return board

    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(source, *points):
        return dict(type='move', unit_id=source.unit_id, path=[dict(x=x, y=y) for x, y in points])

    @staticmethod
    def rectangle(x, y):
        return [dict(x=i, y=j) for j in range(y, y + 5) for i in range(x, x + 5)]

    @staticmethod
    def plants(board):
        return [field for field in board.field_effects if isinstance(field, PlantGrowthFieldEffect)]

    def summon_thunder(self, board, actor, payload):
        initial_mana = actor.current_mana
        self.play(board, payload)
        (body,) = [unit for unit in board.all_units()
                   if isinstance(unit, ThunderGodSummon) and unit.summoner_id == actor.unit_id]
        self.assertEqual(body.position, core.Position(payload['x'], payload['y']))
        self.assertEqual((body.player_id, body.summoner_id), (actor.player_id, actor.unit_id))
        self.assertEqual(tuple(body.stat(key) for key in ('attack', 'defense', 'speed', 'attack_range', 'mana')),
                         (4, 5, 4, 3, 0))
        self.assertEqual((len(board.unit_cells(body)), body.current_mana, body.skills, body.traits), (1, 0, [], []))
        self.assertEqual((body.get_status('召唤持续').duration, actor.current_mana), (5, initial_mana))
        self.assertEqual(actor.get_skill('thunder_god').uses_this_battle, 1)
        self.assertFalse(body.can_take_turn_actions(board))
        return body

    def standard_deploys_thunder_where_it_can_attack_next_turn(self):
        actor, enemy = create_hero('element_hunter', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 3), (enemy, 12, 3)], (actor, enemy))
        self.assertEqual(board.distance_between_units(actor, enemy), 7)
        actor.current_mana = enemy.current_mana = 0
        best = self.skill(actor, 'thunder_god', x=7, y=3)
        weak = self.skill(actor, 'thunder_god', x=3, y=3)
        self.save_board(board, actor, '敌人在范外七格，近侧召出的雷神可在下一本体轮接敌', target=enemy.unit_id)

        alternate = self.restore()
        owner, target = (alternate.get_unit(unit.unit_id) for unit in (actor, enemy))
        distant = self.summon_thunder(alternate, owner, weak)
        self.advance(alternate, owner)
        self.play(alternate, self.move(distant, (4, 4), (5, 4), (6, 4), (7, 4)))
        with self.assertRaises(core.ActionError):
            alternate.perform_action(self.attack(distant, target))
        self.assertEqual(target.current_hp, enemy.current_hp)

        def attack_next_turn(world, action):
            source, target = (world.get_unit(unit.unit_id) for unit in (actor, enemy))
            thunder = self.summon_thunder(world, source, action)
            with self.assertRaises(core.ActionError):
                world.perform_action(self.move(thunder, (8, thunder.position.y)))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(source, 'thunder_god', x=6, y=3))
            self.advance(world, source)
            self.assertTrue(thunder.can_take_turn_actions(world))
            target_hp = target.current_hp
            wall, cpu = perf_counter(), process_time()
            self.play(world, dict(type='move', unit_id=thunder.unit_id, x=9, y=3))
            self.play(world, self.attack(thunder, target))
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((thunder.position, thunder.attacks_used), (core.Position(9, 3), 1))
            self.assertLess(target.current_hp, target_hp)
            return dict(outcome=[target_hp, target.current_hp], units=len(world.all_units()),
                        entry=action, followup=self.attack(thunder, target), elapsed=elapsed)

        manual = attack_next_turn(board, best)
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual['outcome'], standard=chosen))
        self.assertEqual(chosen.get('skill_code'), 'thunder_god')
        actual = attack_next_turn(standard, chosen)
        self.assertEqual(actual['outcome'], manual['outcome'])
        atomic_json(Path('outcome.json'), dict(manual=best, weak=weak, standard=chosen,
                    attack=actual['followup'], hp=actual['outcome']))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual['units'],
                    candidates=1, action=actual['followup'], seed=self.audit_spec['seed'],
                    verified_components=['thunder_god_summon'], selection='雷神下一本人轮正式移动并普攻',
                    samples_wall_cpu_ms=[actual['elapsed']]))

    def thunder_rejects_blocked_occupied_and_out_of_range_landings(self):
        actor, enemy = create_hero('element_hunter', 1), create_hero('bard', 2)
        board = self.small_field_board([(actor, 5, 5), (enemy, 4, 5)], (actor, enemy))
        board.blocked_cells.add((6, 5))
        skill = actor.get_skill('thunder_god')
        locations = [(6, 5), (4, 5), (8, 5)]
        preview = skill.preview(board, actor)['cells']
        before = actor.current_mana, skill.uses_this_battle, len(board.all_units())
        rejected = []
        for x, y in locations:
            action = self.skill(actor, 'thunder_god', x=x, y=y)
            try:
                board.perform_action(action)
            except core.ActionError:
                rejected.append((x, y))
        observed = actor.current_mana, skill.uses_this_battle, len(board.all_units())
        atomic_json(Path('outcome.json'), dict(preview=preview, rejected=rejected, before=before, after=observed))
        self.assertTrue(all(dict(x=x, y=y) not in preview for x, y in locations))
        self.assertEqual(rejected, locations)
        self.assertEqual(observed, before)
        body = self.summon_thunder(board, actor, self.skill(actor, 'thunder_god', x=7, y=5))
        self.assertEqual(body.position, core.Position(7, 5))

    def thunder_reset_distinguishes_actual_basic_skill_and_field_damage(self):
        observations = {}
        for cause in ('attack', 'skill', 'field', 'friendly', 'non_damage'):
            with self.subTest(cause=cause):
                actor, striker = create_hero('element_hunter', 1), create_hero('fire_funeral', 1 if cause == 'friendly' else 2)
                witness = create_hero('bard', 2)
                board = self.small_field_board([(actor, 5, 5), (striker, 8, 5), (witness, 14, 14)], (actor, striker))
                actor.current_mana = 0
                striker.base_stats.attack = 10
                cast = self.skill(actor, 'thunder_god', x=7, y=5)
                body = self.summon_thunder(board, actor, cast)
                if cause in ('field', 'non_damage'):
                    board.add_field_effect(EnemyThunderField(striker.unit_id, body.unit_id, damage=cause == 'field'),
                                           source=striker)
                self.advance(board, striker)
                if cause in ('attack', 'friendly'):
                    self.play(board, self.attack(striker, body))
                elif cause == 'skill':
                    self.play(board, self.skill(striker, 'pierce', cells=[dict(x=7, y=5), dict(x=6, y=5)]))
                skill = actor.get_skill('thunder_god')
                self.assertNotIn(body.unit_id, board.units)
                reset = cause in ('attack', 'skill')
                self.assertEqual(skill.uses_this_battle, int(not reset))
                self.advance(board, actor)
                if not reset:
                    with self.assertRaises(core.ActionError):
                        board.perform_action(cast)
                else:
                    replacement = self.summon_thunder(board, actor, cast)
                    self.assertNotEqual(replacement.unit_id, body.unit_id)
                observations[cause] = dict(destroyed=body.unit_id, re_summoned=reset)
        atomic_json(Path('outcome.json'), observations)

    def thunder_naturally_expires_after_five_owner_turn_ends_without_reset(self):
        actor, enemy = create_hero('element_hunter', 1), create_hero('bard', 2)
        board = self.small_field_board([(actor, 5, 5), (enemy, 12, 5)], (actor, enemy))
        cast = self.skill(actor, 'thunder_god', x=7, y=5)
        body = self.summon_thunder(board, actor, cast)
        durations = [body.get_status('召唤持续').duration]
        for remaining in (4, 3, 2, 1):
            self.advance(board, enemy)
            self.assertIn(body.unit_id, board.units)
            self.assertEqual(body.get_status('召唤持续').duration, remaining)
            self.advance(board, actor)
            self.assertEqual(body.get_status('召唤持续').duration, remaining)
            durations.append(remaining)
        self.advance(board, enemy)
        self.assertNotIn(body.unit_id, board.units)
        self.advance(board, actor)
        self.assertEqual(actor.get_skill('thunder_god').uses_this_battle, 1)
        with self.assertRaises(core.ActionError):
            board.perform_action(cast)
        atomic_json(Path('outcome.json'), dict(durations=durations, natural_removal=True, uses=1))

    def standard_places_plant_growth_on_enemies_instead_of_own_allies(self):
        actor = create_hero('element_hunter', 1)
        foes = [create_hero('bard', 2) for _ in range(4)]
        allies = [create_hero('bard', 1) for _ in range(4)]
        east = [(8, 4), (9, 5), (10, 6), (10, 4)]
        west = [(1, 4), (2, 5), (3, 6), (4, 4)]
        pieces = [(actor, 5, 5), *((unit, x, y) for unit, (x, y) in zip(foes, east)),
                  *((unit, x, y) for unit, (x, y) in zip(allies, west))]
        board = self.make_board(pieces, (actor, *foes, *allies))
        actor.current_mana = 0
        for code in ('complete_burn', 'blizzard'):
            actor.get_skill(code).uses_this_turn = 1
        actor.get_skill('thunder_god').uses_this_battle = 1
        actor.get_skill('water_wave').cooldown_remaining = 1
        good, harmful = (self.skill(actor, 'plant_growth', cells=self.rectangle(x, 3)) for x in (7, 0))
        self.save_board(board, actor, '场上前置法术已用，东向可减慢四敌，西向只会阻碍四友')

        def settle(world, action):
            hx = {unit.unit_id: unit.current_hp for unit in world.all_units()}
            world.perform_action(action)
            self.assertIsNone(world.pending_chain)
            self.assertIsNone(world.pending_damage_choice)
            (plant,) = self.plants(world)
            self.assertEqual(plant.owner_unit_id, actor.unit_id)
            self.assertEqual({unit.unit_id: unit.current_hp for unit in world.all_units()}, hx)
            return [sum(point in plant.cells for point in locations) for locations in (east, west)]

        self.assertEqual(settle(self.restore(), harmful), [0, 4])
        self.assertEqual(settle(board, good), [4, 0])
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=good, harmful=harmful, standard=chosen))
        self.assertEqual(chosen.get('skill_code'), 'plant_growth')
        self.assertEqual(settle(standard, chosen), [4, 0])

    def plant_growth_changes_real_moves_but_not_blink_and_expires_on_own_turn(self):
        actor, entrant, trapped, flyer, blink = (create_hero(code, side) for code, side in (
            ('element_hunter', 1), ('bard', 1), ('bard', 1), ('dark_human', 2), ('excel_r054', 2)))
        board = self.small_field_board([(actor, 5, 5), (entrant, 3, 6), (trapped, 4, 7),
                                       (flyer, 8, 6), (blink, 5, 7)], (actor, entrant, trapped, flyer, blink))
        entrant.base_stats.speed = trapped.base_stats.speed = blink.base_stats.speed = 1
        flyer.base_stats.speed = 2
        self.assertTrue(flyer.has_flying)
        cast = self.skill(actor, 'plant_growth', cells=self.rectangle(4, 4))
        board.perform_action(cast)
        self.assertIsNone(board.pending_chain)
        self.advance(board, entrant)
        self.play(board, self.move(entrant, (4, 6)))
        self.assertEqual(entrant.position, core.Position(4, 6))
        self.advance(board, trapped)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(trapped, (3, 7)))
        self.assertEqual(trapped.position, core.Position(4, 7))
        self.advance(board, flyer)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(flyer, (9, 6), (10, 6)))
        self.play(board, self.move(flyer, (9, 6)))
        self.assertEqual(flyer.position, core.Position(9, 6))
        self.advance(board, blink)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(blink, (6, 7)))
        self.play(board, self.skill(blink, 'magus_blink', x=8, y=7))
        self.assertEqual(blink.position, core.Position(8, 7))
        self.assertEqual(len(self.plants(board)), 1)
        self.advance(board, actor)
        self.assertFalse(self.plants(board))
        self.advance(board, trapped)
        self.play(board, self.move(trapped, (3, 7)))
        self.assertEqual(trapped.position, core.Position(3, 7))
        atomic_json(Path('outcome.json'), dict(enter_allowed=True, depart_after_expiry=True,
                    flying_out=flyer.position.to_dict(), blink=blink.position.to_dict(), owner_expired=True))

    def large_footprint_slows_normal_steps_but_not_a_real_forced_pull(self):
        actor, large, enemy = (create_hero(code, side) for code, side in
                               (('element_hunter', 1), ('bard', 1), ('bard', 2)))
        large.set_footprint_offsets(((0, 0), (0, 1)))
        large.base_stats.speed, large.current_mana = 1, 0
        enemy.skills.append(ChainPullSkill().bind(enemy))
        board = self.small_field_board([(actor, 5, 5), (large, 4, 3), (enemy, 4, 1)], (actor, large, enemy))
        self.play(board, self.skill(actor, 'plant_growth', cells=self.rectangle(4, 4)))
        self.assertNotIn((4, 3), self.plants(board)[0].cells)
        self.assertIn((4, 4), self.plants(board)[0].cells)
        self.advance(board, large)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(large, (3, 3)))
        self.assertEqual(large.position, core.Position(4, 3))
        self.advance(board, enemy)
        pull = self.skill(enemy, 'chain_pull', cells=[dict(x=4, y=y) for y in range(2, 7)])
        self.assertEqual(board.build_queued_action(pull).target_unit_ids, [large.unit_id])
        self.play(board, pull)
        self.assertEqual((large.position, large.normal_move_actions_used), (core.Position(4, 2), 0))
        self.assertEqual(len(self.plants(board)), 1)
        atomic_json(Path('outcome.json'), dict(action=pull, landing=large.position.to_dict(), charged_move_actions=0))

    def remote_rectangles_clip_only_at_edges_and_require_one_cell_in_range(self):
        records = []
        for code, length, condition in (('complete_burn', 4, '完全燃烧'), ('blizzard', 3, '暴风雪'),
                                        ('plant_growth', 5, None)):
            actor, enemy = create_hero('element_hunter', 1), create_hero('bard', 2)
            edge = length - 2
            board = self.small_field_board([(actor, 0, 0), (enemy, edge, edge)], (actor, enemy))
            enemy.current_mana = 0
            skill = actor.get_skill(code)
            allowed = [dict(x=x, y=y) for x in range(length - 1) for y in range(length - 1)]
            distant = [dict(x=x, y=y) for x in range(3, 3 + length) for y in range(3, 3 + length)]
            for cells in (distant, allowed[:-1]):
                with self.assertRaises(core.ActionError):
                    board.perform_action(self.skill(actor, code, cells=cells))
            self.assertEqual((actor.current_mana, skill.uses_this_turn), (5, 0))
            cast = self.skill(actor, code, cells=allowed)
            queued = board.build_queued_action(cast)
            self.assertCountEqual([cell.to_dict() for cell in queued.target_cells], allowed)
            before = enemy.current_hp
            self.play(board, cast)
            self.assertEqual((actor.current_mana, skill.uses_this_turn), (5, 1))
            if condition is None:
                self.assertEqual(self.plants(board)[0].cells, {(cell['x'], cell['y']) for cell in allowed})
                self.assertEqual(enemy.current_hp, before)
            else:
                self.assertLess(enemy.current_hp, before)
                self.assertTrue(enemy.has_status(condition))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            records.append(dict(skill=code, clip=allowed, enemy_hp=enemy.current_hp))
        atomic_json(Path('outcome.json'), dict(replays=records))
