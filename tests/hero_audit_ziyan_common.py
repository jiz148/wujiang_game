"""R177 shared skills through real declarations and signed standard-AI checks."""

import json
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ZiyanCommonAudit(MirrorCommonAudit):
    @staticmethod
    def cells(*points):
        return [dict(x=x, y=y) for x, y in points]

    def on_foot(self, board, actor):
        if board.mounted_unit_for(actor) is not None:
            self.play(board, self.skill(actor, 'red_lion_change'))
        self.assertIsNone(board.mounted_unit_for(actor))

    def compare(self, board, actor, label, manual, resolve):
        self.save_board(board, actor, label)
        expected = resolve(board, manual)
        restored = self.restore()
        selected, _ = ai.choose_turn_bundle_action(restored, restored.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, control=expected, standard_choice=selected))
        observed = resolve(restored, selected)
        self.assertEqual(observed, expected)
        atomic_json(Path('outcome.json'), dict(manual=manual, control=expected, standard_choice=selected, standard=observed))

    def pierce_two_cells_uses_ordinary_limits_and_ai(self):
        actor, first, second, shielded = (create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (first, 6, 6), (second, 7, 7), (shielded, 5, 7)], (actor, shielded))
        self.on_foot(board, actor)
        actor.current_mana, actor.current_hp, actor.max_health = 5, 1, 4
        first.current_hp = second.current_hp = 0.25
        first.current_mana = second.current_mana = shielded.current_mana = 0
        shielded.shields = 1
        diagonal = self.skill(actor, 'pierce', cells=self.cells((6, 6), (7, 7)))
        south = self.skill(actor, 'pierce', cells=self.cells((5, 6), (5, 7)))

        def settle(world, payload):
            owner, target = (world.get_unit(u.unit_id) for u in (actor, shielded))
            skill = owner.get_skill('pierce')
            self.assertEqual(payload.get('skill_code'), 'pierce')
            declared = world.build_queued_action(payload)
            self.assertCountEqual(declared.target_unit_ids, [first.unit_id, second.unit_id])
            self.assertFalse(declared.payload.get('ignore_shield', False))
            self.play(world, payload)
            self.assertTrue(all(u.unit_id not in world.units for u in (first, second)))
            self.assertEqual((owner.current_mana, owner.current_hp, skill.uses_this_turn), (3.5, 1, 1))
            self.play(world, south)
            self.assertEqual((owner.current_mana, target.current_hp, target.total_shields(), skill.uses_this_turn), (2, 1, 0, 2))
            with self.assertRaises(core.ActionError):
                world.perform_action(south)
            self.advance(world, owner)
            owner.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(south)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (1, 0))
            owner.current_mana = 1.5
            self.play(world, south)
            self.assertNotIn(target.unit_id, world.units)
            return dict(victims=sorted(declared.target_unit_ids), mana=owner.current_mana, hp=owner.current_hp,
                        uses=skill.uses_this_turn)

        self.compare(board, actor, '可用穿刺收掉两名残血敌将，南向只有一层正常护盾', diagonal, settle)
        self.pierce_keeps_grid_declaration_and_clips_at_the_edge()

    def pierce_keeps_grid_declaration_and_clips_at_the_edge(self):
        from hashlib import sha256
        import quickjs

        actor, edge, inner = (create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 1, 5), (edge, 0, 5), (inner, 2, 5)], (actor, inner))
        self.on_foot(board, actor)
        edge.current_mana = inner.current_mana = 0
        edge.current_hp = inner.current_hp = 0.25
        action = next(item for item in board.action_snapshot_for(actor)['actions'] if item['code'] == 'pierce')
        self.assertEqual(action['preview']['target_unit_ids'], [])
        source = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = ' + json.dumps(action)
                  + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                    'const isGameOver = () => false; const isRespawnMode = () => false; '
                    'const positionKey = p => `${p.x},${p.y}`; const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                            if not line.startswith('import ')))
        for points, expected, done in ((((2, 5),), ['2,5'], False),
                                       (((2, 5), (3, 5)), ['2,5', '3,5'], True),
                                       (((0, 5),), ['0,5'], True)):
            view.eval('setStagedPatternCells(' + json.dumps(self.cells(*points)) + ');')
            self.assertCountEqual(json.loads(view.eval('JSON.stringify([...currentPreview().secondaryCellKeys])')), expected)
            self.assertEqual(view.eval('patternSelectionCanComplete(action)'), done)
        for invalid in (dict(cells=self.cells((2, 5))), dict(cells=self.cells((3, 5), (4, 5))),
                        dict(cells=self.cells((2, 5), (2, 7))), dict(target_unit_id=inner.unit_id)):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(actor, 'pierce', **invalid))
        clipped = self.skill(actor, 'pierce', cells=self.cells((0, 5)))
        self.assertEqual(board.build_queued_action(clipped).target_unit_ids, [edge.unit_id])
        before = actor.current_mana
        self.play(board, clipped)
        self.assertNotIn(edge.unit_id, board.units)
        self.assertEqual((inner.current_hp, actor.current_mana), (0.25, before - 1.5))
        result = Path('outcome.json')
        previous = json.loads(result.read_text(encoding='utf-8')) if result.exists() else {}
        atomic_json(result, previous | dict(clipped=clipped, targeting_sha256=sha256(source).hexdigest()))

    def chain_pull_uses_first_hit_and_standard_ai(self):
        actor, first, far = (create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (first, 8, 5), (far, 10, 5)], (actor, far))
        if board.mounted_unit_for(actor) is not None:
            self.play(board, self.skill(actor, 'red_lion_change'))
        self.assertIsNone(board.mounted_unit_for(actor))
        actor.current_mana, actor.cannot_move = 1, True
        first.current_mana = far.current_mana = 0
        line = self.cells(*((x, 5) for x in range(6, 11)))
        pull = self.skill(actor, 'chain_pull', cells=line)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(actor, 'chain_pull', cells=line[:-1]))

        def settle(world, payload):
            owner, target, back = (world.get_unit(u.unit_id) for u in (actor, first, far))
            before = (target.current_hp, back.current_hp)
            self.assertEqual(payload.get('skill_code'), 'chain_pull')
            self.assertEqual(world.build_queued_action(payload).target_unit_ids, [target.unit_id])
            self.play(world, payload)
            self.assertEqual((target.position, back.position, owner.current_mana), (core.Position(6, 5), core.Position(10, 5), 0.5))
            self.assertEqual((target.current_hp, back.current_hp), before)
            self.assertEqual(owner.get_skill('chain_pull').uses_this_turn, 1)
            with self.assertRaises(core.ActionError):
                world.perform_action(pull)
            return dict(target=target.unit_id, landing=target.position.to_dict(), back=back.position.to_dict())

        self.compare(board, actor, '两敌在同一五格线，拉最近者进入弧形普攻范围', pull, settle)
        result = Path('outcome.json')
        outcome = json.loads(result.read_text(encoding='utf-8'))
        defenses = {}
        for use_protection in (True, False):
            guarded = self.restore()
            owner, target, back = (guarded.get_unit(u.unit_id) for u in (actor, first, far))
            hp = (target.current_hp, back.current_hp)
            target.current_mana, target.magic_immunity = (1, False) if use_protection else (0, True)
            self.assertTrue(guarded.can_place_unit(target, core.Position(6, 5), ignore=target))
            guarded.perform_action(pull)
            if use_protection:
                window = guarded.pending_chain
                self.assertIsNotNone(window)
                self.assertEqual((window.current_unit_id(), window.queued_action.target_unit_ids),
                                 (target.unit_id, [target.unit_id]))
                self.assertIn('protection', [option['action_code'] for option in guarded.reaction_snapshot_for(target)['actions']])
                self.play(guarded, dict(type='chain_react', unit_id=target.unit_id, action_code='protection'))
                self.assertEqual((target.current_mana, target.protection_shields), (0, 1))
            else:
                self.settle(guarded)
            defense = 'protection' if use_protection else 'magic_immunity'
            defenses[defense] = dict(target=target.position.to_dict(), far=back.position.to_dict(),
                                     target_hp=target.current_hp, far_hp=back.current_hp, caster_mana=owner.current_mana)
            atomic_json(result, outcome | dict(defenses=defenses))
            self.assertEqual((target.position, back.position, owner.current_mana), (core.Position(8, 5), core.Position(10, 5), 0.5))
            self.assertEqual((target.current_hp, back.current_hp), hp)

        actor, broad, far, blocker = (create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('bard', 2), ('bard', 2), ('bard', 1)))
        broad.set_footprint_offsets([(0, 0), (0, 1)])
        blocked = self.make_board([(actor, 5, 5), (broad, 8, 5), (far, 10, 5), (blocker, 6, 6)], (actor, far))
        if blocked.mounted_unit_for(actor) is not None:
            self.play(blocked, self.skill(actor, 'red_lion_change'))
        actor.current_mana, broad.current_mana = 0.5, 0
        pull = self.skill(actor, 'chain_pull', cells=line)
        self.assertFalse(blocked.can_place_unit(broad, core.Position(6, 5), ignore=broad))
        self.assertEqual(blocked.build_queued_action(pull).target_unit_ids, [broad.unit_id])
        self.play(blocked, pull)
        self.assertEqual((broad.position, far.position, actor.current_mana), (core.Position(8, 5), core.Position(10, 5), 0))

    def protection_reuses_two_enemy_turns_and_standard_response(self):
        actor, ally, first, second = (create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('elite_soldier', 1), ('n', 2), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (ally, 4, 5), (first, 3, 5), (second, 5, 3)], (actor, first, second))
        self.on_foot(board, actor)
        actor.current_hp, actor.current_mana = 0.75, 2
        ally.current_hp = ally.max_health = 4
        ally.current_mana = second.current_mana = 0
        skill = actor.get_skill('protection')
        self.assertEqual(skill.chain_speed, 2)
        incoming = self.skill(first, 'pierce', cells=self.cells((4, 5), (5, 5)))
        manual = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')

        def window(world, target):
            chain = world.pending_chain
            self.assertIsNotNone(chain)
            self.assertEqual(chain.current_unit_id(), target.unit_id)
            options = world.reaction_snapshot_for(target)['actions']
            self.assertIn('protection', [option['action_code'] for option in options])
            return chain.queued_action, options

        def use_manually(world, owner, friend, declaration):
            guard = owner.get_skill('protection')
            before_hp, before_mana = owner.current_hp, owner.current_mana
            grants = []
            apply = guard.apply_shields

            def record(*args):
                apply(*args)
                grants.append((owner.protection_shields, friend.protection_shields))

            with patch.object(guard, 'apply_shields', side_effect=record):
                self.play(world, manual)
            self.assertEqual(set(grants), {(2, 0)})
            self.assertEqual((owner.current_hp, owner.current_mana, owner.protection_shields, guard.uses_this_turn),
                             (before_hp, before_mana - 1, 1, 1))
            self.assertFalse(guard.can_react_to(world, owner, declaration)[0])

        self.advance(board, first)
        board.perform_action(incoming)
        declaration, options = window(board, actor)
        self.assertCountEqual(declaration.target_unit_ids, [actor.unit_id, ally.unit_id])
        self.save_board(board, actor, '红狮后步战。第一敌将真实穿刺紫炎和友军，第二敌将随后普攻')
        use_manually(board, actor, ally, declaration)
        self.assertLess(ally.current_hp, 4)
        self.advance(board, second)
        self.assertEqual(actor.protection_shields, 0)
        subsequent = dict(type='attack', unit_id=second.unit_id, target_unit_id=actor.unit_id, x=5, y=5)
        board.perform_action(subsequent)
        declaration, _ = window(board, actor)
        use_manually(board, actor, ally, declaration)
        self.assertEqual(actor.current_mana, 0)
        self.advance(board, actor)
        self.assertEqual(actor.protection_shields, 0)

        skipped = self.restore()
        control = skipped.get_unit(actor.unit_id)
        hp = control.current_hp
        self.settle(skipped)
        self.assertLess(control.current_hp, hp)
        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        _, options = window(restored, owner)
        before_hp, before_mana = owner.current_hp, owner.current_mana
        wall, cpu = perf_counter(), process_time()
        response = ai.choose_chain_reaction(restored, owner, options, 'standard') or {'type': 'chain_skip'}
        selection = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        result = dict(manual=manual, standard_choice=response, skip_hp=control.current_hp)
        atomic_json(Path('outcome.json'), result)
        self.assertEqual((response.get('action_code'), response.get('unit_id')), ('protection', owner.unit_id))
        wall, cpu = perf_counter(), process_time()
        self.play(restored, response)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((owner.current_hp, owner.current_mana, owner.protection_shields), (before_hp, before_mana - 1, 1))
        atomic_json(Path('outcome.json'), result | dict(protected_hp=owner.current_hp, protection_shields=owner.protection_shields))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    selection=response, selection_wall_cpu_ms=selection, samples_wall_cpu_ms=[elapsed],
                    verified_components=['protection'], before=before_hp, after=owner.current_hp))

    def arc_attacks_shape_and_heal_actual_basic_hits(self):
        actor, top, middle, friend, shielded = (create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('bard', 2), ('elite_soldier', 2), ('bard', 1), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (top, 6, 4), (middle, 6, 5), (friend, 6, 6),
                                  (shielded, 4, 5)], (actor, shielded))
        self.on_foot(board, actor)
        actor.current_mana, actor.current_hp, actor.max_health, actor.cannot_move = 0, 1, 4, True
        for unit in (top, middle, friend, shielded):
            unit.current_mana, unit.current_hp, unit.max_health = 0, 10, 10
        shielded.shields = 1
        manual = dict(type='attack', unit_id=actor.unit_id, target_unit_id=middle.unit_id, choice_code='right', x=6, y=5)
        with self.assertRaises(core.ActionError):
            board.perform_action({key: value for key, value in manual.items() if key != 'choice_code'})
        self.assertCountEqual(board.build_queued_action(manual).target_cells, [core.Position(6, y) for y in (4, 5, 6)])
        diagonal = manual | dict(choice_code='up_right')
        self.assertCountEqual(board.build_queued_action(diagonal).target_cells,
                              [core.Position(x, y) for x, y in ((5, 4), (6, 4), (6, 5))])

        def resolve(world, action):
            owner, a, b, ally, ward = (world.get_unit(u.unit_id) for u in (actor, top, middle, friend, shielded))
            self.assertEqual(action.get('type'), 'attack')
            declared = world.build_queued_action(action)
            self.assertCountEqual(declared.target_unit_ids, [a.unit_id, b.unit_id])
            expected = [world.damage_rule.calculate_damage(owner.stat('attack'), target.stat('defense')) for target in (a, b)]
            wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual([10 - target.current_hp for target in (a, b)], expected)
            self.assertEqual((ally.current_hp, ward.current_hp, owner.current_hp, owner.attacks_used), (10, 10, 1.5, 1))
            atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                        selection=action, samples_wall_cpu_ms=[elapsed], verified_components=['ArcAttackTrait', 'AttackLifeStealTrait'],
                        before=1, after=owner.current_hp))
            self.advance(world, owner)
            ward.shields = 1
            block = dict(type='attack', unit_id=owner.unit_id, target_unit_id=ward.unit_id, choice_code='left', x=4, y=5)
            self.play(world, block)
            self.assertEqual((ward.current_hp, ward.total_shields(), owner.current_hp), (10, 0, 1.5))
            return dict(hit=sorted(declared.target_unit_ids), hp=owner.current_hp, damage=expected)

        self.compare(board, actor, '同一个侧弧实际伤害两敌，另一方向只能打掉护盾', manual, resolve)
