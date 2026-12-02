"""R177's mounted actions, permanent class change and moving weather."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.heroes.ziyan_general import DarkSteed, ZiyanCastleWeather
from wujiang.tools.ai_stress import atomic_json


class ZiyanMountAudit(MirrorCommonAudit):
    castle = '紫炎的霞城'

    @staticmethod
    def move(unit, x, y):
        return dict(type='move', unit_id=unit.unit_id, x=x, y=y)

    @staticmethod
    def attack(unit, target):
        return dict(type='attack', unit_id=unit.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def horse_units(world, owner):
        return [unit for unit in world.all_units() if isinstance(unit, DarkSteed)
                and unit.summoner_id == owner.unit_id and unit.alive]

    @staticmethod
    def source_castles(world, owner):
        return [effect for effect in world.field_effects if isinstance(effect, ZiyanCastleWeather)
                and effect.owner_id == owner.unit_id]

    @staticmethod
    def remove_background(world, count):
        for x in range(1, count + 1):
            unit = next(unit for unit in world.all_units() if unit.position == core.Position(x, 12))
            world.remove_unit(unit)

    def standard_summons_a_mount_that_carries_and_protects_the_rider(self):
        actor, enemy = create_hero('excel_r177', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 9, 5)], (actor, enemy))
        actor.current_mana = enemy.current_mana = 0
        original_hp = actor.current_hp
        opening, = self.horse_units(board, actor)
        enemy.base_stats.attack = 6
        self.advance(board, enemy)
        self.play(board, self.attack(enemy, actor))
        self.assertIn(opening, board.destroyed_units)
        self.play(board, self.move(enemy, 11, 5))
        enemy.base_stats.attack = 5
        self.advance(board, actor)
        self.advance(board, actor)
        cast = self.skill(actor, 'dark_steed')
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(actor, 9, 5))
        self.assertIsNone(board.mounted_unit_for(actor))

        def resolve(world, action):
            owner, rival = (world.get_unit(unit.unit_id) for unit in (actor, enemy))
            self.play(world, action)
            horse, = self.horse_units(world, owner)
            self.assertEqual((horse.position, owner.position, owner.current_mana),
                             (core.Position(5, 5), core.Position(5, 5), 0))
            self.assertEqual(tuple(horse.stat(name) for name in ('attack', 'defense', 'speed', 'attack_range')),
                             (0, 5, 5, 1))
            self.assertEqual((horse.player_id, horse.summoner_id, horse.is_mount, horse.is_summon, horse.max_mana()),
                             (owner.player_id, owner.unit_id, True, True, 0))
            self.assertIs(world.mounted_unit_for(owner), horse)
            self.assertIs(world.rider_for(horse), owner)
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.assertEqual(len(self.horse_units(world, owner)), 1)
            advance = self.move(horse, 9, 5)
            with self.assertRaises(core.ActionError):
                world.perform_action(advance)
            self.advance(world, owner)
            self.play(world, advance)
            self.assertEqual((horse.position, owner.position), (core.Position(9, 5), core.Position(9, 5)))
            self.assertEqual((horse.normal_move_actions_used, owner.normal_move_actions_used), (1, 0))
            self.assertIs(world.mounted_unit_for(owner), horse)
            self.advance(world, rival)
            incoming = self.attack(rival, owner)
            self.assertIn(horse.unit_id, world.build_queued_action(incoming).target_unit_ids)
            self.play(world, incoming)
            self.assertEqual((horse.current_hp, owner.current_hp), (0.5, original_hp))
            self.advance(world, owner)
            self.play(world, self.move(owner, 8, 5))
            self.assertEqual((horse.position, owner.position), (core.Position(9, 5), core.Position(8, 5)))
            self.assertIsNone(world.mounted_unit_for(owner))
            self.assertIsNone(world.rider_for(horse))
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            return dict(horse_hp=horse.current_hp, owner_hp=owner.current_hp, horse_x=horse.position.x,
                        owner_x=owner.position.x, still_only_one=True)

        self.compare(board, actor, '紫炎本体三格到不了战线，零魔先召可在下个本人轮实走四格的坐骑', cast, resolve)

    def horse_default_footprint_requires_two_vertical_cells(self):
        actor, blocker, enemy = (create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('elite_soldier', 1), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (blocker, 6, 6), (enemy, 9, 5)], (actor, enemy, blocker))
        enemy.base_stats.attack, enemy.current_mana, actor.current_mana = 6, 0, 0
        self.advance(board, enemy)
        self.play(board, self.attack(enemy, actor))
        self.advance(board, blocker)
        self.play(board, self.move(blocker, 5, 6))
        self.advance(board, actor)
        self.advance(board, actor)
        cast = self.skill(actor, 'dark_steed')
        rejected = False
        try:
            self.play(board, cast)
        except core.ActionError:
            rejected = True
        actual = [[cell.to_dict() for cell in board.unit_cells(horse)] for horse in self.horse_units(board, actor)]
        atomic_json(Path('outcome.json'), dict(command=cast, lower_cell=blocker.position.to_dict(),
                    rejected=rejected, horse_footprints=actual))
        self.assertTrue(rejected)
        self.assertEqual(actor.get_skill('dark_steed').uses_this_battle, 0)
        self.advance(board, blocker)
        self.play(board, self.move(blocker, 6, 6))
        self.advance(board, actor)
        self.play(board, cast)
        horse, = self.horse_units(board, actor)
        self.assertCountEqual(board.unit_cells(horse), [core.Position(5, 5), core.Position(5, 6)])
        self.assertIs(board.mounted_unit_for(actor), horse)
        atomic_json(Path('outcome.json'), dict(command=cast, rejected=rejected,
                    legal_footprint=[cell.to_dict() for cell in board.unit_cells(horse)]))

    def a_destroyed_mount_has_to_wait_one_full_owner_turn(self):
        results = {turn: self.check_mount_recharge(turn) for turn in ('enemy', 'owner')}
        atomic_json(Path('outcome.json'), results)

    def check_mount_recharge(self, during):
        actor, enemy, teammate = (create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('bard', 2), ('elite_soldier', 1)))
        board = self.make_board([(actor, 5, 5), (enemy, 7, 5), (teammate, 9, 5)], (actor, enemy, teammate))
        enemy.base_stats.attack, enemy.current_mana = 6, 0
        actor.current_mana = 0
        previous_hp = actor.current_hp
        cast = self.skill(actor, 'dark_steed')
        first, = self.horse_units(board, actor)
        if during == 'enemy':
            self.advance(board, enemy)
            self.play(board, self.attack(enemy, actor))
        else:
            board.queue_area_damage_effect(actor=enemy, display_name='本人轮破坏坐骑对照',
                                           cells=[first.position], attack_power=6)
            board.advance_followup_actions()
            self.settle(board)
            self.assertIs(board.current_turn_unit(), actor)
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
        self.assertNotIn(first.unit_id, board.units)
        self.assertFalse(first.alive)
        self.assertEqual(actor.current_hp, previous_hp)
        self.assertIsNone(board.mounted_unit_for(actor))
        self.assertTrue(board.unit_in_weather(self.castle, actor))
        self.advance(board, teammate)
        self.advance(board, actor)
        rejected = False
        try:
            self.play(board, cast)
        except core.ActionError:
            rejected = True
        atomic_json(Path('outcome.json'), dict(first_horse=first.unit_id, next_owner_turn=board.turn_number,
                    rejected=rejected, actual_horses=[horse.unit_id for horse in self.horse_units(board, actor)]))
        self.assertTrue(rejected)
        self.advance(board, actor)
        self.play(board, cast)
        replacement, = self.horse_units(board, actor)
        self.assertIsNot(first, replacement)
        self.assertIs(board.mounted_unit_for(actor), replacement)
        return dict(first_horse=first.unit_id, later_horse=replacement.unit_id,
                    blocked_first_owner_turn=rejected, replacement_turn=board.turn_number)

    def standard_changes_to_red_lion_when_four_enemies_close_in(self):
        actor = create_hero('excel_r177', 1)
        foes = [create_hero('elite_soldier', 2) for _ in range(4)]
        foe = foes[0]
        foe.name = '敌方紫炎替身'
        board = self.make_board([(actor, 5, 5), *((unit, x, y) for unit, (x, y) in
                                  zip(foes, ((7, 5), (8, 5), (7, 6), (8, 4))))], (actor, foe))
        self.remove_background(board, 1)
        actor.current_mana = 0
        horse_cast = self.skill(actor, 'dark_steed')
        self.assertIsNotNone(board.mounted_unit_for(actor))
        self.assertEqual((actor.role, actor.stat('attack'), foe.stat('attack')), ('骑士', 5, foe.base_stats.attack + 1))
        self.assertFalse(actor.get_skill('conspiracy_shield').can_use(board, actor)[0])
        cast = self.skill(actor, 'red_lion_change')

        def resolve(world, action):
            owner, witness = (world.get_unit(unit.unit_id) for unit in (actor, foe))
            horse, = self.horse_units(world, owner)
            self.play(world, action)
            self.assertEqual((owner.role, owner.stat('attack'), owner.current_mana), ('剑士', 4, 0))
            self.assertFalse(horse.alive)
            self.assertNotIn(horse.unit_id, world.units)
            self.assertIn(horse, world.destroyed_units)
            self.assertEqual(horse.current_hp, 0)
            self.assertIsNone(world.mounted_unit_for(owner))
            self.assertFalse(self.source_castles(world, owner))
            self.assertFalse(world.unit_in_weather(self.castle, witness))
            self.assertEqual(witness.stat('attack'), witness.base_stats.attack)
            owner.current_mana = 1
            self.assertTrue(owner.get_skill('banner_march').can_use(world, owner)[0])
            self.assertTrue(owner.get_skill('conspiracy_shield').can_use(world, owner)[0])
            for invalid in (horse_cast, cast):
                with self.assertRaises(core.ActionError):
                    world.perform_action(invalid)
            self.advance(world, owner)
            self.assertEqual((owner.role, owner.get_skill('red_lion_change').uses_this_battle), ('剑士', 1))
            self.assertFalse(self.horse_units(world, owner))
            self.assertFalse(world.unit_in_weather(self.castle, owner))
            with self.assertRaises(core.ActionError):
                world.perform_action(horse_cast)
            return dict(role=owner.role, horse_destroyed=True, skill_unlocked='banner_march', source_weather_gone=True)

        self.compare(board, actor, '已骑马，四名敌将压到二至三格，其中一人会受霞城加攻，正式转职可开放剑士技能',
                     cast, resolve)

    def castle_follows_the_real_move_and_reveals_the_previous_weather(self):
        actor, ally, enemy, ordinary = (create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('elite_soldier', 1), ('bard', 2), ('elite_soldier', 2)))
        ally.name, enemy.name = '同队紫炎', '异侧紫炎'
        board = self.make_board([(actor, 4, 5), (ally, 0, 5), (enemy, 12, 5), (ordinary, 8, 5)], (actor, enemy))
        self.remove_background(board, 1)
        board.add_field_effect(SimpleGlobalWeatherEffect('烈日'), source=actor)
        ordinary.base_stats.defense = 5
        ordinary.current_hp = 1
        field, = self.source_castles(board, actor)
        self.assertEqual(len(field.affected_cells(board)), 110)
        self.assertEqual((ally.stat('attack'), enemy.stat('attack'), ordinary.stat('attack')),
                         (ally.base_stats.attack + 1, enemy.base_stats.attack, ordinary.base_stats.attack))
        self.assertTrue(board.unit_in_weather('烈日', ally) and board.unit_in_weather(self.castle, ally))
        movement = self.move(actor, 7, 5)
        wall, cpu = perf_counter(), process_time()
        self.play(board, movement)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((actor.position, len(field.affected_cells(board))), (core.Position(7, 5), 121))
        self.assertFalse(board.unit_in_weather(self.castle, ally))
        self.assertTrue(board.unit_in_weather('烈日', ally))
        self.assertTrue(board.unit_in_weather(self.castle, enemy))
        self.assertEqual((ally.stat('attack'), enemy.stat('attack'), ordinary.stat('attack')),
                         (ally.base_stats.attack, enemy.base_stats.attack + 1, ordinary.base_stats.attack))
        self.play(board, dict(self.attack(actor, ordinary), choice_code='right'))
        self.assertEqual(ordinary.current_hp, 0.5)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], choice=movement, verified_components=['ZiyanCastleTrait'],
                    samples_wall_cpu_ms=[sample], selection='紫炎正式普通移动，霞城跟随并恢复旧格下方天气'))
        atomic_json(Path('outcome.json'), dict(move=movement, affected_after=121, original_ally_weather='烈日',
                    entered_enemy_attack=enemy.stat('attack'), damage_to_defense_five=1-ordinary.current_hp))

    def same_named_castles_do_not_stack_and_dead_source_stops_its_area(self):
        actor, other, attacker, isolated, overlapping = [create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('excel_r177', 2), ('bard', 2), ('elite_soldier', 1), ('elite_soldier', 1))]
        isolated.name, overlapping.name = '边缘紫炎', '重叠紫炎'
        board = self.make_board([(actor, 5, 5), (other, 9, 5), (attacker, 7, 5), (isolated, 2, 5),
                                 (overlapping, 7, 6)], (actor, attacker, other))
        self.remove_background(board, 2)
        primary, = self.source_castles(board, actor)
        second, = self.source_castles(board, other)
        self.assertIn(overlapping.position, primary.affected_cells(board))
        self.assertIn(overlapping.position, second.affected_cells(board))
        self.assertEqual((isolated.stat('attack'), overlapping.stat('attack')),
                         (isolated.base_stats.attack + 1, overlapping.base_stats.attack + 1))
        actor.current_hp, actor.current_mana, attacker.base_stats.attack = 0.125, 0, 6
        horse, = self.horse_units(board, actor)
        self.advance(board, attacker)
        incoming = self.attack(attacker, actor)
        self.play(board, incoming)
        self.assertIn(horse, board.destroyed_units)
        self.assertIn(primary, board.field_effects)
        self.advance(board, attacker)
        self.play(board, incoming)
        self.assertNotIn(actor.unit_id, board.units)
        self.assertNotIn(primary, board.field_effects)
        self.assertIn(second, board.field_effects)
        self.assertFalse(board.unit_in_weather(self.castle, isolated))
        self.assertTrue(board.unit_in_weather(self.castle, overlapping))
        self.assertEqual((isolated.stat('attack'), overlapping.stat('attack')),
                         (isolated.base_stats.attack, overlapping.base_stats.attack + 1))
        atomic_json(Path('outcome.json'), dict(attack=incoming, removed_source=actor.unit_id, still_source=other.unit_id,
                    isolated_attack=isolated.stat('attack'), overlapping_attack=overlapping.stat('attack')))

    def knight_enters_the_battle_mounted_under_the_default_rule(self):
        board = create_battle('excel_r177', 'bard')
        actor = next(unit for unit in board.player_units(1) if unit.hero_code == 'excel_r177')
        horse = board.mounted_unit_for(actor)
        atomic_json(Path('outcome.json'), dict(role=actor.role, rider=actor.unit_id, mounted=horse is not None,
                    own_horses=[unit.unit_id for unit in self.horse_units(board, actor)]))
        self.assertEqual(actor.role, '骑士')
        self.assertIsNotNone(horse)
        self.assertEqual(self.horse_units(board, actor), [horse])
        self.assertIs(board.rider_for(horse), actor)
        self.assertTrue(horse.turn_ready)

    def standard_uses_the_carrier_to_reach_a_real_attack(self):
        from wujiang.tactical.rooms import ai

        actor, enemy = create_hero('excel_r177', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 10, 5)], (actor, enemy))
        horse = board.mounted_unit_for(actor)
        surplus = next(unit for unit in board.all_units() if unit.position == core.Position(2, 14))
        board.remove_unit(surplus)
        board.blocked_cells.update((x, y) for x in range(4, 12) for y in (4, 7))
        actor.current_mana = enemy.current_mana = 0
        enemy.current_hp = 0.25
        destination = core.Position(9, 5)
        self.assertNotIn(destination, board.reachable_positions(actor, max_distance=actor.normal_move_distance()))
        self.assertEqual(len(board.all_units()), 30)
        control = self.move(horse, destination.x, destination.y)
        self.save_board(board, actor, '骑手走不到实际杀伤格，名马纵身可沿走廊移动到一格外')

        def resolve(world, action):
            rider, target, mount = (world.get_unit(unit.unit_id) for unit in (actor, enemy, horse))
            self.assertEqual((action.get('type'), action.get('unit_id')), ('move', mount.unit_id))
            wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((rider.position, mount.position, rider.normal_move_actions_used), (destination, destination, 0))
            self.assertIs(world.mounted_unit_for(rider), mount)
            self.play(world, self.attack(rider, target) | {'choice_code': 'right'})
            self.assertNotIn(target.unit_id, world.units)
            return elapsed

        resolve(board, control)
        standard = self.restore()
        wall, cpu = perf_counter(), process_time()
        selected, _ = ai.choose_turn_bundle_action(standard, standard.current_turn_bundle_units(), 'standard')
        selection_time = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=control, standard=selected))
        sample = resolve(standard, selected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    choice=selected, verified_components=['DarkSteed'], selection_wall_cpu_ms=selection_time,
                    samples_wall_cpu_ms=[sample], selection='标准AI用名马运送骑手，随后正式弧形普攻击破敌将'))
