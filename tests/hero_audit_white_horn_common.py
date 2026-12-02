"""R190 common actions and actual receipts for the two unresolved source clauses."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_white_horn_traits import WhiteHornTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class WhiteHornCommonAudit(WhiteHornTraitsAudit):
    @staticmethod
    def area(xs, ys):
        return [dict(x=x, y=y) for x in xs for y in ys]

    def standard_close_breath_reaches_three_targets_from_the_wings_outer_edge(self):
        actor = create_hero('excel_r190', 1)
        victims = [create_hero('elite_soldier', 2) for _ in range(3)]
        friend = create_hero('elite_soldier', 1)
        positions = [(actor, 5, 5), (friend, 9, 5)]
        positions += [(unit, x, y) for unit, (x, y) in zip(victims, ((7, 5), (8, 5), (8, 6)))]
        board = self.make_board(positions, (actor, *victims, friend))
        self.spend_specials(board, actor)
        actor.current_hp, actor.current_mana, actor.cannot_move = 0.25, 2, True
        for target in victims:
            target.current_mana, target.current_hp, target.base_stats.defense = 0, 0.25, 1
        cast = self.skill(actor, 'dragon_breath', cells=self.area((7, 8), (5, 6)))
        self.assertEqual(len(board.unit_cells(actor)), 4)
        self.assertEqual((actor.position.distance_to(core.Position(7, 5)), actor.targeting_range()), (2, 1))

        def settle(world, action, *, automatic):
            owner = world.get_unit(actor.unit_id)
            spared = world.get_unit(friend.unit_id)
            self.assertEqual(action.get('skill_code'), 'dragon_breath')
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids,
                                  [unit.unit_id for unit in victims])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in victims))
            self.assertEqual((owner.current_mana, owner.current_hp, owner.stat('defense'), spared.current_hp,
                              owner.get_skill('dragon_breath').uses_this_turn), (0, 1, 7, 1, 1))
            return dict(defeated=[unit.unit_id for unit in victims], mana=0, hp=1, defense=7, friend_hp=1)

        self.compare_native(board, actor, '30单位。三敌同一个近身2×2，最近格挨着右翼外侧，左上锚点不在范1内。',
                            cast, settle)

    def clipped_close_breath_charges_twice_and_reopens_on_the_next_owner_turn(self):
        actor, shielded, immune = (create_hero(code, side) for code, side in (
            ('excel_r190', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 1, 5), (shielded, 0, 5), (immune, 0, 6)], (actor, shielded, immune))
        actor.base_stats.mana = actor.current_mana = 6
        actor.current_hp = 0.25
        for body in (shielded, immune):
            body.max_health = body.current_hp = 4
            body.shields, body.current_mana, body.base_stats.defense = 1, 0, 1
        immune.magic_immunity = True
        skill = actor.get_skill('dragon_breath')
        clipped = self.skill(actor, skill.code, cells=self.area((0,), (5, 6)))
        malformed = self.skill(actor, skill.code, cells=self.area((3, 4), (5, 6))[:-1])
        far = self.skill(actor, skill.code, cells=self.area((5, 6), (5, 6)))
        for denied in (malformed, far):
            with self.assertRaises(core.ActionError):
                board.perform_action(denied)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (6, 0))
        self.assertCountEqual(board.build_queued_action(clipped).target_unit_ids, [shielded.unit_id, immune.unit_id])
        self.play(board, clipped)
        self.assertEqual((shielded.current_hp, shielded.total_shields(), immune.current_hp,
                          actor.current_hp, actor.current_mana, skill.uses_this_turn), (4, 0, 4, 0.25, 4, 1))
        self.play(board, clipped)
        self.assertEqual((shielded.current_hp, immune.current_hp, immune.total_shields(), actor.current_hp,
                          actor.current_mana, skill.uses_this_turn), (3.5, 4, 1, 0.5, 2, 2))
        with self.assertRaises(core.ActionError):
            board.perform_action(clipped)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (2, 2))
        self.advance(board, actor)
        self.assertEqual(skill.uses_this_turn, 0)
        self.play(board, clipped)
        self.assertEqual((shielded.current_hp, immune.current_hp, actor.current_mana, skill.uses_this_turn),
                         (3, 4, 0, 1))
        atomic_json(Path('outcome.json'), dict(clipped=clipped, paid=6, last_mana=0, immune_hp=4, third_rejected=True))

    def pierce_clips_at_the_wing_and_preserves_the_real_clicks_and_use_clock(self):
        actor, edge, inside = (create_hero(code, side) for code, side in (
            ('excel_r190', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        world = self.make_board([(actor, 1, 5), (edge, 0, 5), (inside, 3, 5)], (actor, edge, inside))
        actor.current_mana = 5
        for unit in (edge, inside):
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.25, 0, 1
        inside.shields = 1
        skill = actor.get_skill('pierce')
        panel = next(row for row in world.action_snapshot_for(actor)['actions'] if row['code'] == skill.code)
        self.assertEqual(panel['preview']['target_unit_ids'], [])
        source = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null};'
                  + 'const action = ' + json.dumps(panel) + ';'
                  + 'const hoveredAction = () => action; const selectedAction = hoveredAction;'
                  + 'const isGameOver = () => false; const isRespawnMode = () => false;'
                  + 'const positionKey = p => p.x + "," + p.y;'
                  + 'const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                            if not line.startswith('import ')))
        for xs, expected, complete in (((3,), ['3,5'], False), ((3, 4), ['3,5', '4,5'], True),
                                      ((0,), ['0,5'], True)):
            view.eval('setStagedPatternCells(' + json.dumps(self.area(xs, (5,))) + ');')
            self.assertCountEqual(json.loads(view.eval('JSON.stringify([...currentPreview().secondaryCellKeys])')), expected)
            self.assertEqual(view.eval('patternSelectionCanComplete(action)'), complete)
        for invalid in (dict(cells=self.area((3,), (5,))), dict(cells=self.area((4, 5), (5,))),
                        dict(cells=self.area((3,), (5, 7))), dict(target_unit_id=inside.unit_id)):
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(actor, skill.code, **invalid))
            self.assertEqual((actor.current_mana, skill.uses_this_turn), (5, 0))
        clipped = self.skill(actor, skill.code, cells=self.area((0,), (5,)))
        line = self.skill(actor, skill.code, cells=self.area((3, 4), (5,)))
        self.assertEqual(world.build_queued_action(clipped).target_unit_ids, [edge.unit_id])
        self.assertFalse(world.build_queued_action(line).payload['ignore_shield'])
        self.play(world, clipped)
        self.assertNotIn(edge.unit_id, world.units)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (3.5, 1))
        self.play(world, line)
        self.assertEqual((inside.current_hp, inside.total_shields(), actor.current_mana, skill.uses_this_turn),
                         (0.25, 0, 2, 2))
        with self.assertRaises(core.ActionError):
            world.perform_action(line)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (2, 2))
        self.advance(world, actor)
        self.assertEqual(skill.uses_this_turn, 0)
        actor.current_mana = 1
        with self.assertRaises(core.ActionError):
            world.perform_action(line)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (1, 0))
        actor.current_mana = 1.5
        self.play(world, line)
        self.assertNotIn(inside.unit_id, world.units)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (0, 1))
        atomic_json(Path('outcome.json'), dict(targeting_sha256=sha256(source).hexdigest(), clipped=clipped, line=line))

    def records_the_attack_owner_and_later_attack_changes_after_black_gale(self):
        actor, gale_victim, other = (create_hero(code, side) for code, side in (
            ('excel_r190', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 4, 5), (gale_victim, 4, 3), (other, 7, 5)], (actor, gale_victim, other))
        actor.base_stats.attack, actor.current_mana = 4, 0
        gale_victim.current_hp = gale_victim.max_health = 3
        other.current_hp = other.max_health = 4
        for target in (gale_victim, other):
            target.base_stats.defense = 4
            target.current_mana = 0
        other.base_stats.attack, other.shields = 2, 1
        black = self.skill(actor, 'black_gale', direction=dict(dx=0, dy=-1))
        miracle = self.skill(actor, 'white_miracle', cells=self.area((6, 7, 8, 9), (4, 5, 6, 7)))
        drill = self.skill(actor, 'fatal_horn_drill', direction=dict(dx=1, dy=0))

        def stats():
            return dict(actor_attack=actor.stat('attack'), enemy_attack=other.stat('attack'),
                        enemy_hp=other.current_hp, gale_victim_hp=gale_victim.current_hp)

        self.assertEqual(board.build_queued_action(black).target_unit_ids, [gale_victim.unit_id])
        expect = [stats()]
        self.play(board, black)
        expect.append(stats())
        self.assertEqual((actor.stat('attack'), gale_victim.current_hp), (4, 2.5))
        self.assertEqual(board.build_queued_action(miracle).target_unit_ids, [other.unit_id])
        self.play(board, miracle)
        expect.append(stats())
        self.assertEqual((actor.stat('attack'), other.stat('attack'), other.current_hp, other.total_shields()), (5, 2, 2, 0))
        self.advance(board, actor)
        self.play(board, drill)
        expect.append(stats())
        self.assertEqual((actor.stat('attack'), other.stat('attack'), other.current_hp), (2, 2, 1))
        atomic_json(Path('outcome.json'), dict(states=expect, black=black, miracle=miracle, drill=drill))
