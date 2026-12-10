"""R043's registered Protection, Fly Leap and Pierce in formal action windows."""

from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

import quickjs

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class DrillCommonAudit(MirrorCommonAudit):
    attack = staticmethod(JeraTravelAudit.attack)
    walk = staticmethod(JeraTravelAudit.walk)

    def standard_protects_itself_in_successive_hostile_turns(self):
        owner, ally, first, second = (create_hero(code, side) for code, side in (
            ('excel_r043', 1), ('elite_soldier', 1), ('excel_r102', 2), ('bard', 2)))
        board = self.make_board([(owner, 5, 5), (ally, 5, 4), (first, 5, 3), (second, 6, 5)],
                                (first, second, owner))
        owner.current_hp, owner.current_mana = 0.25, 2
        ally.current_hp = ally.max_health = 4
        ally.current_mana = second.current_mana = 0
        first.current_mana, first.base_stats.attack, second.base_stats.attack = 1.5, 9, 9
        second.base_attack_actions_per_turn = 2
        incoming = self.skill(first, 'pierce', cells=[dict(x=5, y=y) for y in (4, 5)])
        control = dict(type='chain_react', unit_id=owner.unit_id, action_code='protection')
        board.perform_action(incoming)
        window = board.pending_chain
        self.assertEqual(window.current_unit_id(), owner.unit_id)
        self.assertCountEqual(window.queued_action.target_unit_ids, [owner.unit_id, ally.unit_id])
        self.assertEqual(owner.get_skill('protection').chain_speed, 2)
        with self.assertRaises(core.ActionError):
            board.perform_action(control | {'target_unit_ids': [ally.unit_id]})
        owner.current_mana = 0.75
        with self.assertRaises(core.ActionError):
            board.perform_action(control)
        self.assertEqual((owner.current_mana, owner.total_shields(), owner.get_skill('protection').uses_this_turn),
                         (0.75, 0, 0))
        self.assertIs(board.pending_chain, window)
        owner.current_mana = 2

        self.save_board(board, owner, '真实敌方穿刺同时命中自己与友军，只有本人保护能阻止自己的致命伤。')
        skip = self.restore()
        self.settle(skip)
        self.assertNotIn(owner.unit_id, skip.units)
        ally_after_skip = skip.get_unit(ally.unit_id).current_hp
        self.assertLess(ally_after_skip, 4)

        def settle(world, response):
            source, friend, next_enemy = (world.get_unit(unit.unit_id) for unit in (owner, ally, second))
            skill = source.get_skill('protection')
            self.assertIsNotNone(response)
            self.assertEqual(response.get('action_code'), 'protection')
            queued = world.pending_chain.queued_action
            first_turn = world.current_turn_unit()
            self.play(world, response)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields(),
                              friend.current_hp, friend.total_shields(), skill.uses_this_turn),
                             (0.25, 1, 1, ally_after_skip, 0, 1))
            self.assertIs(world.current_turn_unit(), first_turn)
            self.assertFalse(skill.can_react_to(world, source, queued)[0])
            self.advance(world, next_enemy)
            self.assertEqual(source.total_shields(), 0)
            follow = self.attack(next_enemy, source)
            world.perform_action(follow)
            self.assertIn('protection', {entry['action_code'] for entry in world.reaction_snapshot_for(source)['actions']})
            self.assertEqual(skill.uses_this_turn, 0)
            self.play(world, control)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields(), skill.uses_this_battle),
                             (0.25, 0, 1, 2))
            self.play(world, follow)
            self.assertEqual((source.current_hp, source.total_shields(), skill.uses_this_turn), (0.25, 0, 1))
            return dict(owner_hp=source.current_hp, ally_hp=friend.current_hp, mana=source.current_mana,
                        uses=skill.uses_this_battle)

        manual = settle(board, control)
        restored = self.restore()
        rat = restored.get_unit(owner.unit_id)
        options = restored.reaction_snapshot_for(rat)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(restored, rat, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=control, standard=chosen))
        self.assertEqual(settle(restored, chosen), manual)
        self.assertEqual(len(restored.all_units()), 30)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=control, standard=chosen, result=manual,
                                              skip_destroyed_rat=True))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(options), choice=chosen,
                    samples_wall_cpu_ms=[elapsed], verified_components=['protection'],
                    selection='标准在真实敌方穿刺连锁中保护本人'))

    def standard_leaps_over_a_blocked_lane_to_a_finisher(self):
        owner, front, rear, target = (create_hero(code, side) for code, side in (
            ('excel_r043', 1), ('bard', 1), ('bard', 1), ('bard', 2)))
        board = self.make_board([(owner, 4, 5), (front, 6, 5), (rear, 7, 5), (target, 9, 5)],
                                (owner, target))
        board.blocked_cells.update((x, y) for x in range(3, 11) for y in (4, 6))
        board.blocked_cells.add((3, 5))
        for unit in board.all_units():
            unit.current_mana = 0
        target.current_hp, target.base_stats.defense = 0.25, 1
        origin, landing = core.Position(5, 5), core.Position(8, 5)
        self.play(board, self.walk(owner, origin))
        attack = self.attack(owner, target)
        control = self.skill(owner, 'fly_leap', **landing.to_dict())
        owner.current_mana = 0.75
        with self.assertRaises(core.ActionError):
            board.perform_action(control)
        self.assertEqual((owner.position, owner.current_mana, owner.get_skill('fly_leap').uses_this_turn),
                         (origin, 0.75, 0))
        owner.current_mana = 1
        for denied in (control | {'x': 7}, control | {'y': 7}, self.walk(owner, landing), attack):
            with self.assertRaises(core.ActionError):
                board.perform_action(denied)
        self.assertEqual((owner.current_mana, owner.normal_move_actions_used, owner.position), (1, 1, origin))

        def settle(world, selected):
            rat = world.get_unit(owner.unit_id)
            leap = rat.get_skill('fly_leap')
            self.assertEqual(core.Position(selected['x'], selected['y']), landing)
            self.play(world, selected)
            self.assertEqual((rat.position, rat.current_mana, rat.normal_move_actions_used,
                              rat.normal_move_steps_used, leap.uses_this_turn), (landing, 0, 1, 1, 1))
            self.assertEqual((world.get_unit(front.unit_id).position, world.get_unit(rear.unit_id).position),
                             (core.Position(6, 5), core.Position(7, 5)))
            self.play(world, attack)
            self.assertNotIn(target.unit_id, world.units)
            rat.current_mana = 1
            back = self.skill(rat, leap.code, **origin.to_dict())
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.assertEqual((rat.position, rat.current_mana, leap.uses_this_turn), (landing, 1, 1))
            self.advance(world, rat)
            self.assertEqual((rat.normal_move_actions_used, leap.uses_this_turn), (0, 0))
            rat.current_mana = 1
            self.play(world, back)
            self.assertEqual((rat.position, rat.current_mana, rat.normal_move_actions_used, leap.uses_this_battle),
                             (origin, 0, 0, 2))
            return dict(landing=landing.to_dict(), attack=attack, target_defeated=True, returned=rat.position.to_dict())

        self.compare(board, owner, '30单位、普通步已用、同一直线两友挡路，飞跃三格便可用范1普攻击破残血敌人。',
                     control, settle)

    @staticmethod
    def cells(*positions):
        return [dict(x=x, y=y) for x, y in positions]

    def standard_pierces_two_cells_and_respects_shields_and_usage(self):
        owner, near, far, edge, ally = (create_hero(code, side) for code, side in (
            ('excel_r043', 1), ('bard', 2), ('bard', 2), ('bard', 2), ('elite_soldier', 1)))
        board = self.make_board([(owner, 1, 5), (near, 2, 6), (far, 3, 7),
                                 (edge, 0, 5), (ally, 2, 5)], (owner, edge))
        owner.cannot_move = True
        for target in (near, far, edge):
            target.current_mana, target.base_stats.defense, target.dodge_charges = 0, 1, 0
        near.current_hp = far.current_hp = 0.25
        edge.current_hp, edge.max_health, edge.shields = 4, 4, 1
        ally.current_hp = ally.max_health = 4
        owner.current_mana = 3
        skill = owner.get_skill('pierce')
        action = next(entry for entry in board.action_snapshot_for(owner)['actions'] if entry['code'] == skill.code)
        self.assertEqual(action['preview']['target_unit_ids'], [])
        stages = self.assert_pierce_selection(action)
        line = self.skill(owner, skill.code, cells=self.cells((2, 6), (3, 7)))
        clipped = self.skill(owner, skill.code, cells=self.cells((0, 5)))

        for mana, invalid in ((1.25, line), (3, self.skill(owner, skill.code, target_unit_id=near.unit_id)),
                              (3, line | {'cells': self.cells((2, 6))}),
                              (3, line | {'cells': self.cells((2, 6), (4, 8))}),
                              (3, line | {'cells': self.cells((3, 7), (4, 8))})):
            owner.current_mana = mana
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
            self.assertEqual((owner.current_mana, skill.uses_this_turn, near.current_hp, far.current_hp),
                             (mana, 0, 0.25, 0.25))

        def settle(world, selected):
            rat, protected, friend = (world.get_unit(unit.unit_id) for unit in (owner, edge, ally))
            pierce = rat.get_skill('pierce')
            declared = world.build_queued_action(selected)
            self.assertCountEqual(declared.target_cells, [core.Position(2, 6), core.Position(3, 7)])
            self.assertCountEqual(declared.target_unit_ids, [near.unit_id, far.unit_id])
            self.assertFalse(declared.payload['ignore_shield'])
            self.play(world, selected)
            self.assertNotIn(near.unit_id, world.units)
            self.assertNotIn(far.unit_id, world.units)
            self.assertEqual((rat.current_mana, pierce.uses_this_turn, friend.current_hp, protected.total_shields()),
                             (1.5, 1, 4, 1))
            self.assertEqual(world.build_queued_action(clipped).target_unit_ids, [edge.unit_id])
            self.play(world, clipped)
            self.assertEqual((rat.current_mana, pierce.uses_this_turn, protected.current_hp, protected.total_shields()),
                             (0, 2, 4, 0))
            rat.current_mana = 1.5
            with self.assertRaises(core.ActionError):
                world.perform_action(clipped)
            self.assertEqual((rat.current_mana, pierce.uses_this_turn, protected.current_hp), (1.5, 2, 4))
            self.advance(world, rat)
            self.assertEqual(pierce.uses_this_turn, 0)
            rat.current_mana = 1.5
            self.play(world, clipped)
            self.assertLess(protected.current_hp, 4)
            self.assertEqual((rat.current_mana, pierce.uses_this_turn, pierce.uses_this_battle), (0, 1, 3))
            return dict(initial_defeated=[near.unit_id, far.unit_id], friend_hp=friend.current_hp,
                        edge_hp=protected.current_hp, mana=rat.current_mana, targeting=stages)

        self.compare(board, owner, '30单位、斜向贴身两格是真正双击破，只打一敌或撞友军/边缘护盾均较差。',
                     line, settle)

    def assert_pierce_selection(self, action):
        from hero_audit_bestiari_pierce_grid import __file__ as reference

        source = (Path(reference).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = ' + json.dumps(action)
                  + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                    'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false; '
                    'const positionKey = p => p.x + "," + p.y; '
                    'const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                            if not line.startswith('import ')))
        tracked = []
        for cell, expected, complete in ((dict(x=2, y=6), ['2,6'], False),
                                         (dict(x=3, y=7), ['2,6', '3,7'], True),
                                         (dict(x=0, y=5), ['0,5'], True)):
            if cell['x'] == 0:
                view.eval('setStagedPatternCells([]);')
            view.eval('setStagedPatternCells([...stagedPatternCells(action), ' + json.dumps(cell) + ']);')
            shown = json.loads(view.eval('JSON.stringify([...currentPreview().secondaryCellKeys])'))
            done = view.eval('canCompleteTargetSelection()')
            self.assertCountEqual(shown, expected)
            self.assertEqual(done, complete)
            tracked.append(dict(highlighted=shown, finished=done))
        return dict(targeting_sha256=sha256(source).hexdigest(), stages=tracked)
