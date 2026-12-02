"""R180's wooden perimeter through public selection, combat, and owner turns."""

import random
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.yaichi import YaichiWoodFence, WoodFenceLifetime
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class YaichiFenceAudit(MirrorCommonAudit):
    bow = 'yaichi_wood_bow'
    castle = '紫炎的霞城'

    @staticmethod
    def square(x, y, size):
        return [core.Position(col, row) for row in range(y, y + size) for col in range(x, x + size)]

    def border(self, x, y, size):
        inside = set(self.square(x + 1, y + 1, size - 2))
        return [cell for cell in self.square(x, y, size) if cell not in inside]

    def lay(self, actor, x, y, size):
        return self.skill(actor, self.bow, cells=[cell.to_dict() for cell in self.border(x, y, size)])

    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def walk(source, x, y):
        return dict(type='move', unit_id=source.unit_id, x=x, y=y)

    def board(self, pieces, order, *, width=9, height=9, thirty=False):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=width, height=height)
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, core.Position(x, y))
        if thirty:
            for index in range(30 - len(pieces)):
                filler = create_hero('elite_soldier', 1 + index % 2)
                board.add_unit(filler, core.Position(index % width, height - 3 + index // width))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        return board

    @staticmethod
    def fences(board, actor):
        return {unit.position: unit for unit in board.all_units()
                if isinstance(unit, YaichiWoodFence) and unit.summoner_id == actor.unit_id}

    def bow_standard_blocks_the_attack_route_instead_of_the_decoy(self):
        actor, friend, threat, decoy = [create_hero(code, side) for code, side in (
            ('excel_r180', 1), ('elite_soldier', 1), ('bard', 2), ('bard', 2))]
        pieces = [(actor, 1, 4), (friend, 1, 6), (threat, 7, 5), (decoy, 6, 1)]
        board = self.board(pieces, (actor, threat), width=9, height=11, thirty=True)
        live_cells = {unit.position for unit in board.all_units()}
        passage = set(self.square(3, 4, 3) + self.square(3, 0, 3))
        passage.update({core.Position(6, 5), core.Position(2, 6)})
        board.blocked_cells.update((x, y) for x in range(board.width) for y in range(board.height)
                                   if core.Position(x, y) not in passage | live_cells)
        actor.cannot_move = decoy.cannot_move = True
        actor.current_mana = 0
        actor.get_skill('yaichi_teleport').cooldown_remaining = 3
        friend.current_hp = 0.25
        threat.base_stats.speed, threat.base_stats.attack_range, threat.base_stats.attack = 5, 1, 8
        friend.current_mana = threat.current_mana = decoy.current_mana = 0
        skill = actor.get_skill(self.bow)
        good, bad = self.lay(actor, 3, 4, 3), self.lay(actor, 3, 0, 3)
        self.assertCountEqual(skill.patterns(board, actor), [self.border(3, 0, 3), self.border(3, 4, 3)])
        self.assertIn(core.Position(2, 6), board.reachable_positions(threat, max_distance=5, use_movement_cost=True))
        self.save_board(board, actor, '30单位：只有两处空口字，远一点的下侧围栏彻底封住致命普攻通道')

        control = self.restore()
        self.play(control, bad)
        opponent = control.get_unit(threat.unit_id)
        self.advance(control, opponent)
        self.play(control, self.walk(opponent, 2, 6))
        self.play(control, self.attack(opponent, control.get_unit(friend.unit_id)))
        self.assertNotIn(friend.unit_id, control.units)

        def resolve(world, action):
            owner, opponent, ally = (world.get_unit(unit.unit_id) for unit in (actor, threat, friend))
            self.play(world, action)
            cells = self.fences(world, owner)
            self.assertEqual(set(cells), set(self.border(3, 4, 3)))
            self.advance(world, opponent)
            with self.assertRaises(core.ActionError):
                world.perform_action(self.walk(opponent, 2, 6))
            self.assertEqual((opponent.position, ally.current_hp), (core.Position(7, 5), 0.25))
            return dict(fences=[cell.to_dict() for cell in sorted(cells, key=lambda cell: (cell.x, cell.y))],
                        ally_hp=ally.current_hp)

        manual = resolve(board, good)
        standard = self.restore()
        command, _ = ai.choose_turn_bundle_action(standard, standard.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(good=good, bad=bad, manual=manual, bad_defeated_ally=True, standard=command))
        self.assertEqual(command.get('skill_code'), self.bow)
        self.assertEqual(resolve(standard, command), manual)

    def bow_refuses_bad_shapes_and_creates_independent_attackable_magic_immune_terrain(self):
        actor, ground, breaker = [create_hero(code, side) for code, side in (
            ('excel_r180', 1), ('elite_soldier', 2), ('excel_r236', 2))]
        board = self.board([(actor, 2, 5), (ground, 3, 4), (breaker, 8, 6)], (actor, ground, breaker), width=10)
        ground.current_mana = breaker.current_mana = 0
        ground.base_stats.attack = 8
        bow = actor.get_skill(self.bow)
        cast = self.lay(actor, 4, 4, 4)
        invalid = [self.lay(actor, 3, 3, 3), self.lay(actor, 7, 0, 3), self.lay(actor, 4, 4, 2),
                   cast | dict(cells=cast['cells'][:-1]), cast | dict(cells=[*cast['cells'], dict(x=5, y=5)])]
        for payload in invalid:
            with self.assertRaises(core.ActionError):
                board.perform_action(payload)
        self.assertEqual((bow.uses_this_turn, bow.cooldown_remaining), (0, 0))
        before = actor.current_mana
        self.play(board, cast)
        fences = self.fences(board, actor)
        self.assertEqual((len(fences), set(fences), actor.current_mana), (12, set(self.border(4, 4, 4)), before))
        self.assertTrue(all((unit.name, unit.stat('defense'), unit.magic_immunity, unit.is_terrain,
                             unit.standable_terrain, unit.can_take_turn_actions(board)) ==
                            ('六五冢的木篱', 5, True, True, True, False) for unit in fences.values()))
        self.assertTrue(all(not board.units_at(cell) for cell in self.square(5, 5, 2)))
        self.advance(board, ground)
        top = fences[core.Position(4, 4)]
        self.assertIn(top.unit_id, board.basic_attack_target_ids_for_payload(ground))
        gun = self.skill(ground, 'machine_gun', cells=[dict(x=x, y=4) for x in (4, 5, 6)])
        self.assertIn(top.unit_id, board.build_queued_action(gun).target_unit_ids)
        self.play(board, gun)
        self.assertEqual((top.current_hp, ground.get_skill('machine_gun').uses_this_turn), (1, 1))
        self.play(board, self.attack(ground, top))
        self.assertNotIn(top.unit_id, board.units)
        self.assertEqual(len(self.fences(board, actor)), 11)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.walk(ground, 4, 5))
        ground.has_flying = True
        self.play(board, self.walk(ground, 4, 5))
        self.assertIn(fences[core.Position(4, 5)], board.units_at(ground.position))
        self.advance(board, breaker)
        axe = breaker.get_skill('mountain_axe')
        stone_line = next(pattern for pattern in axe.patterns(board, breaker)
                          if core.Position(7, 6) in pattern and core.Position(4, 6) in pattern)
        self.play(board, self.skill(breaker, 'mountain_axe', cells=[cell.to_dict() for cell in stone_line]))
        remaining = self.fences(board, actor)
        self.assertNotIn(core.Position(7, 6), remaining)
        self.assertNotIn(core.Position(4, 6), remaining)
        self.assertIn(core.Position(7, 7), remaining)

    def bow_hidden_occupancy_does_not_change_public_availability(self):
        actor, hidden, reserve = [create_hero(code, side) for code, side in (
            ('excel_r180', 1), ('bard', 2), ('bard', 2))]
        board = self.board([(actor, 1, 1), (reserve, 6, 6)], (actor, reserve), width=7, height=7)
        empty = set(self.square(3, 3, 3))
        board.blocked_cells.update((x, y) for x in range(7) for y in range(7)
                                   if core.Position(x, y) not in empty and not board.units_at(core.Position(x, y)))
        cast = self.lay(actor, 3, 3, 3)

        def available():
            return next(item for item in board.action_snapshot_for(actor)['actions'] if item['code'] == self.bow)

        clear = available()
        self.assertTrue(clear['available'])
        self.assertEqual(clear['preview']['selection']['patterns'], [cast['cells']])
        board.add_unit(hidden, core.Position(4, 4))
        visible = available()
        self.assertFalse(visible['available'])
        self.assertEqual(visible['preview']['selection']['patterns'], [])
        hidden.add_status(InvincibleUntilActionStatus())
        masked = available()
        self.assertEqual(masked['preview']['selection']['patterns'], [cast['cells']])
        self.assertNotIn(hidden.unit_id, masked['preview']['target_unit_ids'])
        with self.assertRaises(core.ActionError):
            board.perform_action(cast)
        skill = actor.get_skill(self.bow)
        self.assertEqual((skill.uses_this_turn, skill.cooldown_remaining, self.fences(board, actor)), (0, 0, {}))
        atomic_json(Path('outcome.json'), dict(clear=clear['available'], visible=visible['available'],
                    hidden=masked['available'], declaration_rejected=True))
        self.assertEqual(masked['available'], clear['available'])

    def fence_lifetime_counts_the_cast_and_only_caster_turn_ends(self):
        actor, friend, enemy = [create_hero(code, side) for code, side in (
            ('excel_r180', 1), ('bard', 1), ('bard', 2))]
        board = self.board([(actor, 1, 4), (friend, 1, 7), (enemy, 8, 7)], (actor, friend, enemy))
        self.play(board, self.lay(actor, 3, 3, 3))
        fence = self.fences(board, actor)[core.Position(3, 3)]
        clock = next(trait for trait in fence.traits if isinstance(trait, WoodFenceLifetime))
        self.assertEqual(clock.owner_turns, 0)
        for ended in (1, 2):
            self.advance(board, friend)
            self.assertEqual(clock.owner_turns, ended)
            self.advance(board, enemy)
            atomic_json(Path('outcome.json'), dict(caster_turns=ended, recorded_turns=clock.owner_turns))
            self.assertEqual(clock.owner_turns, ended)
            self.advance(board, actor)
            self.assertEqual(clock.owner_turns, ended)
            self.assertEqual(len(self.fences(board, actor)), 8)
        self.advance(board, friend)
        self.assertEqual(clock.owner_turns, 3)
        self.assertEqual(self.fences(board, actor), {})

    def bow_weather_bypasses_only_prior_cooldown_and_later_dry_casts_restore_three(self):
        actor, enemy = create_hero('excel_r180', 1), create_hero('bard', 2)
        board = self.board([(actor, 1, 4), (enemy, 8, 7)], (actor, enemy))
        first, second, third = [self.lay(actor, x, y, 3) for x, y in ((2, 1), (2, 5), (5, 3))]
        bow = actor.get_skill(self.bow)
        self.play(board, first)
        self.assertEqual((bow.cooldown_remaining, bow.uses_this_turn), (3, 1))
        castle = SimpleGlobalWeatherEffect(self.castle, marker='霞')
        board.add_field_effect(castle, source=actor)
        with self.assertRaises(core.ActionError):
            board.perform_action(second)
        board.remove_field_effect(castle)
        self.advance(board, actor)
        self.assertEqual(bow.cooldown_remaining, 2)
        with self.assertRaises(core.ActionError):
            board.perform_action(second)
        castle = SimpleGlobalWeatherEffect(self.castle, marker='霞')
        board.add_field_effect(castle, source=actor)
        self.play(board, second)
        self.assertEqual((bow.cooldown_remaining, bow.uses_this_turn, len(self.fences(board, actor))), (1, 1, 16))
        with self.assertRaises(core.ActionError):
            board.perform_action(third)
        self.advance(board, actor)
        self.assertEqual(bow.cooldown_remaining, 0)
        self.play(board, third)
        self.assertEqual((bow.cooldown_remaining, bow.uses_this_turn), (1, 1))
        board.remove_field_effect(castle)
        self.advance(board, actor)
        self.assertTrue(all(cell not in self.fences(board, actor) for cell in self.border(2, 1, 3)))
        self.play(board, first)
        self.assertEqual((bow.cooldown_remaining, bow.uses_this_turn), (3, 1))
