"""R172's three common abilities and the distinct Auto Chess grant."""

import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class BeetleCommonAudit(MirrorCommonAudit):
    @staticmethod
    def positions(*cells):
        return [dict(x=x, y=y) for x, y in cells]

    @staticmethod
    def standard(board):
        return ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')[0]

    def native_pierce_uses_its_cells_and_standard_finishes_two_enemies(self):
        actor = create_hero('excel_r172', 1)
        near, far, guard, witness = [create_hero('elite_soldier', 2) for _ in range(4)]
        board = self.make_board([(actor, 5, 5), (near, 6, 6), (far, 7, 7), (guard, 5, 7), (witness, 10, 10)],
                                (actor, witness))
        actor.cannot_move = True
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.get_skill('beetle_spear').cooldown_remaining = 2
        actor.current_mana = 4
        near.current_hp = far.current_hp = 0.25
        guard.shields = 1
        cast = self.skill(actor, 'pierce', cells=self.positions((6, 6), (7, 7)))
        shield_cast = self.skill(actor, 'pierce', cells=self.positions((5, 6), (5, 7)))
        action = next(entry for entry in board.action_snapshot_for(actor)['actions'] if entry['code'] == 'pierce')
        self.assertEqual(action['preview']['selection']['mode'], 'pattern_cells')
        shown_patterns = [frozenset((cell['x'], cell['y']) for cell in pattern)
                          for pattern in action['preview']['selection']['patterns']]
        self.assertIn(frozenset({(6, 6), (7, 7)}), shown_patterns)
        self.assertEqual(action['preview']['target_unit_ids'], [])
        self.save_board(board, actor, '一次普通穿刺可同时击破两个斜连残血敌人，另一合法方向只有普通盾目标')

        def resolve(world, selected):
            source = world.get_unit(actor.unit_id)
            target = world.get_unit(guard.unit_id)
            skill = source.get_skill('pierce')
            self.assertEqual(selected.get('skill_code'), 'pierce')
            queue = world.build_queued_action(selected)
            self.assertCountEqual(queue.target_unit_ids, [near.unit_id, far.unit_id])
            self.assertFalse(queue.payload.get('ignore_shield'))
            self.play(world, selected)
            self.assertNotIn(near.unit_id, world.units)
            self.assertNotIn(far.unit_id, world.units)
            self.assertEqual((source.current_mana, skill.uses_this_turn, world.get_unit(witness.unit_id).current_hp),
                             (2.5, 1, 1))
            self.play(world, shield_cast)
            self.assertEqual((target.current_hp, target.total_shields(), source.current_mana, skill.uses_this_turn),
                             (1, 0, 1, 2))
            source.current_mana = 3
            with self.assertRaises(core.ActionError):
                world.perform_action(shield_cast)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (3, 2))
            self.advance(world, source)
            source.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(shield_cast)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1, 0))
            source.current_mana = 1.5
            self.play(world, shield_cast)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 1))
            self.assertEqual(target.current_hp, 0)
            return dict(killed=[near.unit_id, far.unit_id], through_shield=False,
                        next_turn_target_hp=target.current_hp, mana=source.current_mana)

        expected = resolve(board, cast)
        restored = self.restore()
        chosen = self.standard(restored)
        atomic_json(Path('outcome.json'), dict(manual=cast, manual_result=expected, standard=chosen))
        actual = resolve(restored, chosen)
        self.assertEqual(actual, expected)
        atomic_json(Path('outcome.json'), dict(manual=cast, standard=chosen, result=actual))

    def pierce_accepts_a_clipped_board_edge(self):
        import quickjs

        actor = create_hero('excel_r172', 1)
        edge, interior = [create_hero('elite_soldier', 2) for _ in range(2)]
        board = self.make_board([(actor, 1, 5), (edge, 0, 5), (interior, 2, 5)], (actor, edge))
        edge.current_hp = interior.current_hp = 0.25
        actor.current_mana = 4
        action = next(item for item in board.action_snapshot_for(actor)['actions'] if item['code'] == 'pierce')
        path = Path(__file__).resolve().parents[1] / 'static' / 'tactical' / 'targeting.js'
        source = path.read_bytes()
        context = quickjs.Context()
        context.eval('const state = {selectedActionCode: "pierce", stagedPayload: null};'
                     + 'const actualAction = ' + json.dumps(action) + ';'
                     + 'const hoveredAction = () => actualAction; const selectedAction = hoveredAction;'
                     + 'const isGameOver = () => false; const isRespawnMode = () => false;'
                     + 'const positionKey = p => p.x + "," + p.y;'
                     + 'const positionsToSet = cells => new Set(cells.map(positionKey));')
        context.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                               if not line.startswith('import ')))
        highlights = []
        for cells, keys, complete in (([(2, 5)], ['2,5'], False),
                                      ([(2, 5), (3, 5)], ['2,5', '3,5'], True),
                                      ([(0, 5)], ['0,5'], True)):
            context.eval('setStagedPatternCells(' + json.dumps(self.positions(*cells)) + ');')
            selected = json.loads(context.eval('JSON.stringify([...currentPreview().secondaryCellKeys])'))
            confirmable = context.eval('patternSelectionCanComplete(actualAction)')
            self.assertCountEqual(selected, keys)
            self.assertEqual(confirmable, complete)
            highlights.append(dict(selected=selected, confirmable=confirmable))
        for payload in (dict(cells=self.positions((2, 5))),
                        dict(cells=self.positions((3, 5), (4, 5))),
                        dict(cells=self.positions((2, 5), (2, 7))),
                        dict(target_unit_id=interior.unit_id)):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(actor, 'pierce', **payload))
            self.assertEqual((actor.current_mana, actor.get_skill('pierce').uses_this_turn), (4, 0))
        clipped = self.skill(actor, 'pierce', cells=self.positions((0, 5)))
        queue = board.build_queued_action(clipped)
        self.assertEqual(queue.target_cells, [core.Position(0, 5)])
        self.assertEqual(queue.target_unit_ids, [edge.unit_id])
        self.play(board, clipped)
        self.assertNotIn(edge.unit_id, board.units)
        self.assertEqual((interior.current_hp, actor.current_mana), (0.25, 2.5))
        atomic_json(Path('outcome.json'), dict(action=clipped, edge_destroyed=True, interior_hp=interior.current_hp,
                    highlights=highlights, targeting_sha256=sha256(source).hexdigest()))

    def protection_preserves_the_turn_when_armor_cannot_save(self):
        actor, ally, first, second = [create_hero(code, side) for code, side in (
            ('excel_r172', 1), ('elite_soldier', 1), ('n', 2), ('bard', 2))]
        board = self.make_board([(actor, 4, 3), (ally, 3, 3), (first, 2, 3), (second, 4, 2)],
                                (first, second, actor))
        actor.current_hp, actor.current_mana = 0.25, 2
        ally.current_hp = ally.max_health = 4
        first.base_stats.attack = second.base_stats.attack = 9
        second.base_attack_actions_per_turn = 2
        incoming = self.skill(first, 'pierce', cells=self.positions((3, 3), (4, 3)))
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [ally.unit_id, actor.unit_id])
        self.assertEqual(actor.get_skill('protection').chain_speed, 2)
        options = board.reaction_snapshot_for(actor)['actions']
        self.assertTrue({'protection', 'beetle_armor_deploy'} <= {option['action_code'] for option in options})
        self.save_board(board, actor, '两敌先后可打出致命伤；真保护保住本人但不保邻格友军，部署加守仍挡不住')
        skipped, armored = self.restore(), self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)
        response = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')
        self.play(armored, response | {'action_code': 'beetle_armor_deploy'})
        self.assertNotIn(actor.unit_id, armored.units)

        def resolve(world, chosen):
            owner, friend, next_attacker = [world.get_unit(unit.unit_id) for unit in (actor, ally, second)]
            protection = owner.get_skill('protection')
            self.assertEqual(chosen.get('action_code'), 'protection')
            first_queued = world.pending_chain.queued_action
            self.play(world, chosen)
            self.assertEqual((owner.current_hp, friend.current_hp, owner.current_mana, owner.total_shields(),
                              friend.total_shields(), protection.uses_this_turn), (0.25, 3, 1, 1, 0, 1))
            self.assertFalse(protection.can_react_to(world, owner, first_queued)[0])
            self.play(world, dict(type='end_turn'))
            self.assertIs(world.current_turn_unit(), next_attacker)
            self.assertEqual(owner.total_shields(), 0)
            attack = dict(type='attack', unit_id=next_attacker.unit_id, target_unit_id=owner.unit_id)
            world.perform_action(attack)
            self.assertIn('protection', {item['action_code'] for item in world.reaction_snapshot_for(owner)['actions']})
            self.play(world, response)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), protection.uses_this_battle),
                             (0.25, 0, 1, 2))
            self.play(world, attack)
            self.assertEqual((owner.current_hp, owner.total_shields(), protection.uses_this_turn), (0.25, 0, 1))
            self.advance(world, owner)
            self.assertFalse(owner.get_status('铠甲部署'))
            self.assertTrue(owner.can_take_turn_actions(world))
            return dict(hp=owner.current_hp, neighbor_hp=friend.current_hp, mana=owner.current_mana,
                        shield_uses=protection.uses_this_battle)

        expected = resolve(board, response)
        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        offered = restored.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(restored, owner, offered, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=response, manual_result=expected, standard=chosen))
        self.assertIsNotNone(chosen)
        actual = resolve(restored, chosen)
        self.assertEqual(actual, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(offered), choice=chosen, verified_components=['protection'],
                    samples_wall_cpu_ms=[sample], selection='同轮致命穿刺的真实保护响应'))
        atomic_json(Path('outcome.json'), dict(manual=response, standard=chosen, result=actual))

    def shensu_reaches_an_otherwise_unreachable_kill(self):
        actor, foe, witness = [create_hero(code, side) for code, side in (
            ('excel_r172', 1), ('elite_soldier', 2), ('elite_soldier', 2))]
        board = self.make_board([(actor, 5, 5), (foe, 12, 5), (witness, 15, 10)], (actor, foe, witness))
        foe.current_hp = 0.25
        foil = self.skill(actor, 'beetle_full_force')
        self.play(board, foil)
        self.play(board, self.skill(actor, 'beetle_spear', cells=self.positions(*[(5, y) for y in range(4, -1, -1)])))
        self.advance(board, actor)
        self.play(board, foil)
        self.assertEqual((actor.normal_move_distance(), actor.get_skill('beetle_spear').cooldown_remaining), (3, 1))
        board.blocked_cells.update((x, y) for x in range(4, 13) for y in (4, 6))
        board.blocked_cells.add((4, 5))
        actor.current_mana = 1
        origin, landing = actor.position, core.Position(11, 5)
        cast = self.skill(actor, 'shensu')
        walk = dict(type='move', unit_id=actor.unit_id, **landing.to_dict())
        attack = dict(type='attack', unit_id=actor.unit_id, target_unit_id=foe.unit_id)
        with self.assertRaises(core.ActionError):
            board.perform_action(walk)
        self.save_board(board, actor, '直道残血敌人离七格，兵刺冷却，全力已转换，神速前走不到攻击位')

        def resolve(world, action, use_ai=False):
            owner = world.get_unit(actor.unit_id)
            haste = owner.get_skill('shensu')
            self.assertEqual(action.get('skill_code'), 'shensu')
            self.play(world, action)
            self.assertEqual((owner.current_mana, owner.position, owner.normal_move_actions_used,
                              owner.normal_move_distance(), haste.uses_this_turn), (0, origin, 0, 6, 1))
            owner.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.assertEqual(owner.current_mana, 1)
            owner.current_mana = 0
            move = self.standard(world) if use_ai else walk
            self.assertEqual((move.get('type'), move.get('x'), move.get('y')), ('move', 11, 5))
            self.play(world, move)
            self.assertEqual((owner.position, owner.normal_move_distance(), owner.normal_move_actions_used), (landing, 3, 1))
            self.assertFalse(owner.has_status('神速'))
            final = self.standard(world) if use_ai else attack
            self.assertEqual((final.get('type'), final.get('target_unit_id')), ('attack', foe.unit_id))
            self.play(world, final)
            self.assertNotIn(foe.unit_id, world.units)
            self.advance(world, owner)
            owner.current_mana = 1
            self.play(world, cast)
            self.assertEqual((haste.uses_this_turn, owner.current_mana, owner.position), (1, 0, landing))
            return dict(landing=landing.to_dict(), destroyed=foe.unit_id, move=move, attack=final)

        expected = resolve(board, cast)
        restored = self.restore()
        chosen = self.standard(restored)
        atomic_json(Path('outcome.json'), dict(manual=cast, manual_result=expected, standard=chosen))
        actual = resolve(restored, chosen, use_ai=True)
        self.assertEqual((actual['landing'], actual['destroyed']), (expected['landing'], expected['destroyed']))
        atomic_json(Path('outcome.json'), dict(manual=cast, manual_result=expected, standard=chosen, standard_result=actual))

    def swordsman_bond_provides_its_own_free_pierce(self):
        actor, sponsor_a, sponsor_b = [create_hero(code, 1) for code in ('excel_r172', 'excel_r041', 'excel_r047')]
        east, far, west = [create_hero('elite_soldier', 2) for _ in range(3)]
        board = self.make_board([(actor, 5, 5), (east, 6, 5), (far, 7, 5), (west, 4, 5),
                                 (sponsor_a, 0, 0), (sponsor_b, 15, 0)], (actor, west))
        swordsmen = (actor, sponsor_a, sponsor_b)
        pieces = [SimpleNamespace(code=unit.hero_code) for unit in swordsmen]
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')}
                for unit in swordsmen}

        def swords(group):
            return next(row for row in synergy_counts(group, tags) if (row['category'], row['name']) == ('role', '剑士'))

        self.assertEqual((swords(pieces[:2])['tier'], swords(pieces)['tier']), (0, 1))
        code = 'chess_synergy_pierce'
        self.assertNotIn(code, actor.skill_map())
        field = SynergyField({1: [swords(pieces)]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(code, actor.skill_map())
        self.assertNotIn(code, east.skill_map())
        self.assertIsNot(actor.get_skill(code), actor.get_skill('pierce'))
        actor.current_mana, actor.cannot_move = 0, True
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.get_skill('beetle_spear').cooldown_remaining = 2
        for target in (east, far, west):
            target.current_hp = 0.25
        cast = self.skill(actor, code, cells=self.positions((6, 5), (7, 5)))
        next_cast = self.skill(actor, code, cells=self.positions((4, 5), (3, 5)))
        self.save_board(board, actor, 'R172与两名真实剑士达到第一档，零魔可用羁绊同出两敌')

        def resolve(world, choice):
            owner = world.get_unit(actor.unit_id)
            skill = owner.get_skill(code)
            self.assertEqual(choice.get('skill_code'), code)
            self.assertCountEqual(world.build_queued_action(choice).target_unit_ids, [east.unit_id, far.unit_id])
            self.play(world, choice)
            self.assertNotIn(east.unit_id, world.units)
            self.assertNotIn(far.unit_id, world.units)
            self.assertEqual((owner.current_mana, skill.uses_this_turn, owner.get_skill('pierce').uses_this_turn), (0, 1, 0))
            with self.assertRaises(core.ActionError):
                world.perform_action(next_cast)
            self.assertEqual(world.get_unit(west.unit_id).current_hp, 0.25)
            self.advance(world, owner)
            self.play(world, next_cast)
            self.assertNotIn(west.unit_id, world.units)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 1))
            return dict(first=[east.unit_id, far.unit_id], next=west.unit_id, mana=owner.current_mana)

        expected = resolve(board, cast)
        restored = self.restore()
        chosen = self.standard(restored)
        atomic_json(Path('outcome.json'), dict(manual=cast, manual_result=expected, standard=chosen))
        actual = resolve(restored, chosen)
        self.assertEqual(actual, expected)
        atomic_json(Path('outcome.json'), dict(manual=cast, standard=chosen, result=actual))
