"""R191 native Pierce and Haste, with signed Standard choices."""

import json
from hashlib import sha256
from pathlib import Path

import quickjs

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LacairCommonAudit(MirrorCommonAudit):
    choose = staticmethod(JeraTravelAudit.standard_choice)
    walk = staticmethod(JeraTravelAudit.walk)
    attack = staticmethod(JeraTravelAudit.attack)

    @staticmethod
    def cells(*points):
        return [dict(x=x, y=y) for x, y in points]

    @staticmethod
    def spend_claw(world, actor):
        claw = actor.get_skill('gladiator_claw')
        claw.sync_turn_scope(world)
        claw.uses_this_turn = 1

    def standard_pierce_uses_the_available_two_target_line_after_claw(self):
        actor, first, second, shielded = (create_hero(code, side) for code, side in (
            ('excel_r191', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        world = self.make_board([(actor, 5, 5), (first, 6, 5), (second, 7, 5), (shielded, 5, 6)],
                                (actor, first, second, shielded))
        actor.current_mana, actor.cannot_move = 1.5, True
        self.spend_claw(world, actor)
        for unit in (first, second, shielded):
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.25, 0, 1
        shielded.shields = 1
        control = self.skill(actor, 'pierce', cells=self.cells((6, 5), (7, 5)))

        def settle(board, action):
            owner, foil = board.get_unit(actor.unit_id), board.get_unit(shielded.unit_id)
            self.assertCountEqual(board.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(board, action)
            self.assertNotIn(first.unit_id, board.units)
            self.assertNotIn(second.unit_id, board.units)
            self.assertEqual((owner.current_mana, owner.get_skill('pierce').uses_this_turn,
                              foil.current_hp, foil.total_shields()), (0, 1, 0.25, 1))
            return dict(kills=[first.unit_id, second.unit_id], mana=0, unused_shield=foil.unit_id)

        self.compare(world, actor, '30单位，力爪本轮已用。东侧真穿刺两名可击破目标，南侧有一盾。',
                     control, settle)

    def pierce_uses_real_staged_cells_clips_the_edge_and_resets_after_two_casts(self):
        actor, edge, inside = (create_hero(code, side) for code, side in (
            ('excel_r191', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        world = self.make_board([(actor, 1, 5), (edge, 0, 5), (inside, 2, 5)], (actor, edge, inside))
        actor.base_stats.mana = actor.current_mana = 5
        for unit in (edge, inside):
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.25, 0, 1
        inside.shields = 1
        skill = actor.get_skill('pierce')
        panel = next(action for action in world.action_snapshot_for(actor)['actions'] if action['code'] == skill.code)
        self.assertEqual(panel['preview']['target_unit_ids'], [])
        source = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = ' + json.dumps(panel)
                  + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                    'const isGameOver = () => false; const isRespawnMode = () => false; '
                    'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                            if not line.startswith('import ')))
        for points, expected, done in ((((2, 5),), ['2,5'], False),
                                       (((2, 5), (3, 5)), ['2,5', '3,5'], True),
                                       (((0, 5),), ['0,5'], True)):
            view.eval('setStagedPatternCells(' + json.dumps(self.cells(*points)) + ');')
            self.assertCountEqual(json.loads(view.eval('JSON.stringify([...currentPreview().secondaryCellKeys])')), expected)
            self.assertEqual(view.eval('patternSelectionCanComplete(action)'), done)
        for invalid in (dict(cells=self.cells((2, 5))), dict(cells=self.cells((3, 5), (4, 5))),
                        dict(cells=self.cells((2, 5), (2, 7))), dict(target_unit_id=inside.unit_id)):
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(actor, skill.code, **invalid))
            self.assertEqual((actor.current_mana, skill.uses_this_turn), (5, 0))
        clipped = self.skill(actor, skill.code, cells=self.cells((0, 5)))
        line = self.skill(actor, skill.code, cells=self.cells((2, 5), (3, 5)))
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

    def standard_haste_unlocks_the_actual_six_step_kill(self):
        actor, target = create_hero('excel_r191', 1), create_hero('elite_soldier', 2)
        origin, landing = core.Position(4, 5), core.Position(10, 5)
        board = self.make_board([(actor, 4, 5), (target, 11, 5)], (actor, target))
        for unit in board.enemy_units(actor.player_id):
            unit.current_mana = 0
            if unit is not target:
                unit.add_status(InvincibleUntilActionStatus(), source=unit)
        actor.current_mana = 2
        self.spend_claw(board, actor)
        target.current_hp, target.base_stats.defense = 0.25, 1
        buff = self.skill(actor, 'shensu')
        move = self.walk(actor, landing)
        hit = self.attack(actor, target)
        self.assertEqual((actor.normal_move_distance(), actor.targeting_range()), (3, 1))
        for action in (move, hit):
            with self.assertRaises(core.ActionError):
                board.perform_action(action)

        def finish(world, command, *, automatic):
            owner = world.get_unit(actor.unit_id)
            ability = owner.get_skill('shensu')
            self.assertEqual((command or {}).get('skill_code'), ability.code)
            self.play(world, command)
            self.assertEqual((owner.position, owner.current_mana, owner.normal_move_distance(),
                              owner.normal_move_actions_used, ability.uses_this_turn), (origin, 1, 6, 0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(buff)
            next_move = self.choose(world, owner)[0] if automatic else move
            self.assertEqual((next_move or {}).get('type'), 'move')
            self.play(world, next_move)
            self.assertEqual((owner.normal_move_actions_used, owner.normal_move_steps_used,
                              owner.normal_move_distance()), (1, 6, 3))
            expected = self.choose(world, owner)[0] if automatic else hit
            self.assertEqual(((expected or {}).get('type'), (expected or {}).get('target_unit_id')),
                             ('attack', target.unit_id))
            self.play(world, expected)
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual(owner.current_mana, 1)
            return dict(steps=6, killed=target.unit_id, mana=1)

        self.save_board(board, actor, '30单位。力爪本轮已用。敌将距7、原速3和范1无法攻击，神速提供唯一即时接敌。')
        unused = self.restore()
        unused_owner = unused.get_unit(actor.unit_id)
        self.play(unused, buff)
        self.advance(unused, unused_owner)
        self.assertEqual((unused_owner.position, unused_owner.normal_move_distance(),
                          unused_owner.get_skill('shensu').uses_this_turn), (origin, 3, 0))
        self.assertIsNone(unused_owner.get_status('神速'))
        hand = finish(board, buff, automatic=False)
        world = self.restore()
        owner = world.get_unit(actor.unit_id)
        choice, _, _ = self.choose(world, owner)
        output = dict(manual=buff, manual_result=hand, standard_choice=choice)
        atomic_json(Path('outcome.json'), output)
        result = finish(world, choice, automatic=True)
        self.assertEqual(result, hand)
        atomic_json(Path('outcome.json'), output | dict(standard_result=result))
