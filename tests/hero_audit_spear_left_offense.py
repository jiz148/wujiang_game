"""R179's two-cell attack and four-segment rush through native entry points."""

import hashlib
import json
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class RushReactionEntrant(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('速攻已声明受体对照')
        self.evader_id = evader.unit_id
        self.entrant_id = entrant.unit_id
        self.cell = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('effect_code') == 'spear_rush_hit' and declared.payload.get('segment_index') == 1
                and reaction.actor_id == self.evader_id and reaction.payload.get('action_code') == 'evasion'):
            battle.move_unit(battle.get_unit(self.entrant_id), self.cell, via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, max_distance=1)


class RushMovementVeto(core.Trait):
    def __init__(self):
        super().__init__('速攻位移中断对照')

    def on_before_move(self, battle, ctx):
        if ctx.unit is self.owner and 'spear_rush' in ctx.tags:
            ctx.cancelled = True
            ctx.reason = '控制情景中的速攻位移失败。'


class SpearLeftOffense(MirrorCommonAudit):
    rush = 'spear_rush'

    @staticmethod
    def attack(actor, x, y):
        return dict(type='attack', unit_id=actor.unit_id, cells=[dict(x=x, y=y)])

    def charge(self, actor, x, y, dx=1, dy=0):
        return self.skill(actor, self.rush, x=x, y=y, direction=dict(dx=dx, dy=dy))

    @staticmethod
    def standard(board):
        return ai.choose_turn_bundle_action(board, board.current_turn_bundle_units(), 'standard')[0]

    def corridor(self, *enemies):
        actor = create_hero('excel_r179', 1)
        board = self.make_board([(actor, 2, 5), *enemies], (actor, enemies[0][0]))
        board.blocked_cells.update((x, y) for x in range(1, 9) for y in (4, 6))
        board.blocked_cells.add((1, 5))
        actor.current_mana = 0
        return board, actor

    def basic_spear_chooses_first_cell_and_hits_two_before_a_weaker_line(self):
        actor, near, far, outside, guard, friend = [create_hero(code, side) for code, side in (
            ('excel_r179', 1), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 2), ('bard', 2), ('bard', 1))]
        board = self.make_board([(actor, 5, 5), (near, 6, 5), (far, 7, 5), (outside, 8, 5),
                                 (guard, 5, 3), (friend, 5, 4)], (actor, near))
        actor.cannot_move = True
        actor.current_mana = 0
        near.current_hp = far.current_hp = 0.5
        for unit in (near, far, outside, guard, friend):
            unit.current_mana = 0
        guard.base_stats.defense = 7
        east = self.attack(actor, 6, 5)
        north = self.attack(actor, 5, 4)
        preview = next(action['preview'] for action in board.action_snapshot_for(actor)['actions']
                       if action['code'] == 'attack')
        self.assertEqual(preview['selection']['required_cells'], 1)
        chosen_pattern = next(p for p in preview['pattern_destinations'] if p['pattern'] == east['cells'])
        self.assertEqual(chosen_pattern['destination_cells'], [dict(x=6, y=5), dict(x=7, y=5)])
        with self.assertRaises(core.ActionError):
            board.perform_action(self.attack(actor, 7, 5))
        self.assertEqual(actor.attacks_used, 0)
        self.save_board(board, actor, '真实两格普攻东向可击破两人，北向穿友仅伤一名高守敌人')

        def settle(world, attack):
            source, third, other, ally = (world.get_unit(unit.unit_id) for unit in (actor, outside, guard, friend))
            queued = world.build_queued_action(attack)
            self.assertCountEqual(queued.target_unit_ids, [near.unit_id, far.unit_id])
            wall, cpu = perf_counter(), process_time()
            self.play(world, attack)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertTrue(all(unit.unit_id not in world.units for unit in (near, far)))
            self.assertEqual((source.attacks_used, third.current_hp, other.current_hp, ally.current_hp), (1, 1, 1, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(north)
            return elapsed

        settle(board, east)
        alternate = self.restore()
        self.play(alternate, north)
        self.assertLess(alternate.get_unit(guard.unit_id).current_hp, 1)
        self.assertEqual(alternate.get_unit(friend.unit_id).current_hp, 1)
        standard = self.restore()
        actual_units = len(standard.all_units())
        reports = []
        with prediction_observer(reports.append):
            selected = self.standard(standard)
        atomic_json(Path('outcome.json'), dict(manual=east, alternative=north, standard=selected))
        self.assertEqual(selected['type'], 'attack')
        elapsed = settle(standard, selected)
        counts = [row['actions'] for report in reports for row in report['candidates'] if row['actor'] == actor.unit_id]
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units, seed=self.audit_spec['seed'],
                    candidates=counts[-1] if counts else 0, choice=selected, verified_components=['SpearTwoCellAttack'],
                    samples_wall_cpu_ms=[elapsed], selection='标准AI正式两格普攻击破方向上的两名敌人'))

    def rush_moves_six_and_keeps_four_real_chain_windows(self):
        near, far = create_hero('bard', 2), create_hero('excel_r031', 2)
        board, actor = self.corridor((near, 9, 5), (far, 10, 5))
        near.shields, near.current_mana, far.current_mana = 1, 0, 1
        for unit in (near, far):
            unit.base_stats.defense = 2
            unit.current_hp = unit.max_health = 8
        cast = self.charge(actor, 8, 5)
        skill = actor.get_skill(self.rush)
        self.assertEqual(skill.preview(board, actor)['selection']['mode'], 'cell_direction')
        self.assertEqual(len(skill.preview(board, actor)['selection']['directions']), 8)
        self.assertEqual(len(board.find_path(actor, core.Position(8, 5), max_distance=6)) - 1, 6)
        for illegal in (self.charge(actor, 9, 4), self.charge(actor, 8, 4), self.charge(actor, 8, 5, 0, 0)):
            with self.assertRaises(core.ActionError):
                board.perform_action(illegal)
        self.assertEqual(skill.uses_this_turn, 0)
        self.save_board(board, actor, '仅能向东走六格后触及两敌，四个独立命中窗口，末段可用风壁')

        def settle(world, action):
            source, ward, responder = (world.get_unit(unit.unit_id) for unit in (actor, near, far))
            world.perform_action(action)
            self.assertEqual((source.position, source.attacks_used), (core.Position(8, 5), 0))
            windows = []
            for _ in range(32):
                chain = world.pending_chain
                if chain is None:
                    break
                queued = chain.queued_action
                self.assertEqual(queued.payload['effect_code'], 'spear_rush_hit')
                index = queued.payload['segment_index']
                self.assertEqual(queued.payload['segment_count'], 4)
                self.assertCountEqual(queued.target_unit_ids, [ward.unit_id, responder.unit_id])
                if not windows or windows[-1] != index:
                    windows.append(index)
                if index == 4 and chain.current_unit_id() == responder.unit_id:
                    world.perform_action(dict(type='chain_react', unit_id=responder.unit_id,
                                              action_code='natsume_wind_wall', target_unit_ids=[responder.unit_id]))
                else:
                    world.perform_action({'type': 'chain_skip'})
            self.assertIsNone(world.pending_chain)
            self.assertEqual(windows, [1, 2, 3, 4])
            self.assertEqual((ward.current_hp, ward.total_shields(), responder.current_hp, responder.current_mana),
                             (5, 0, 5, 0))
            self.assertEqual((source.get_skill(self.rush).uses_this_turn, source.attacks_used), (1, 0))
            return dict(windows=windows, after=[ward.current_hp, responder.current_hp], landing=source.position.to_dict())

        manual = settle(board, cast)
        standard = self.restore()
        picked = self.standard(standard)
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=picked))
        self.assertEqual(picked.get('skill_code'), self.rush)
        self.assertEqual(settle(standard, picked), manual)
        back = self.charge(actor, 7, 5)
        with self.assertRaises(core.ActionError):
            board.perform_action(back)
        self.advance(board, actor)
        self.play(board, back)
        self.assertEqual((actor.position, skill.uses_this_turn, actor.attacks_used), (core.Position(7, 5), 1, 0))

    def rush_does_not_hit_a_new_recipient_until_the_next_segment_opens(self):
        evader, entrant, far = create_hero('excel_r168', 2), create_hero('bard', 2), create_hero('excel_r031', 2)
        board, actor = self.corridor((evader, 9, 5), (entrant, 9, 4), (far, 10, 5))
        actor.traits.append(RushReactionEntrant(evader, entrant).bind(actor))
        evader.current_mana, entrant.current_mana, far.current_mana = 0.5, 1, 1
        for target in (evader, entrant, far):
            target.base_stats.defense = 2
            target.current_hp = target.max_health = 8
        board.perform_action(self.charge(actor, 8, 5))
        self.assertIsNotNone(board.pending_chain)
        first = board.pending_chain.queued_action
        self.assertEqual(first.payload['segment_index'], 1)
        self.assertCountEqual(first.target_unit_ids, [evader.unit_id, far.unit_id])
        for _ in range(8):
            if board.pending_chain is None or board.pending_chain.current_unit_id() == evader.unit_id:
                break
            board.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual((board.pending_chain.queued_action.payload['segment_index'], board.pending_chain.current_unit_id()),
                         (1, evader.unit_id))
        board.perform_action(dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=10, y=4))
        for _ in range(8):
            if board.pending_chain is None or board.pending_chain.queued_action.payload['segment_index'] != 1:
                break
            board.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(board.pending_chain)
        second = board.pending_chain.queued_action
        self.assertEqual((second.payload['segment_index'], entrant.position), (2, core.Position(9, 5)))
        self.assertCountEqual(second.target_unit_ids, [entrant.unit_id, far.unit_id])
        atomic_json(Path('outcome.json'), dict(first_targets=first.target_unit_ids, second_targets=second.target_unit_ids,
                    at_second_open=[evader.current_hp, entrant.current_hp, far.current_hp]))
        self.assertEqual((evader.current_hp, entrant.current_hp, far.current_hp), (8, 8, 7))
        self.settle(board)
        self.assertEqual((evader.current_hp, entrant.current_hp, far.current_hp), (8, 5, 4))

    def rush_ai_values_the_remaining_hits_after_one_ordinary_shield(self):
        target = create_hero('bard', 2)
        board, actor = self.corridor((target, 9, 5))
        target.current_hp, target.current_mana, target.shields = 0.5, 0, 1
        target.base_stats.defense = 2
        cast = self.charge(actor, 8, 5)
        self.assertGreater(board.distance_between_units(actor, target), actor.normal_move_distance() + actor.targeting_range())
        self.save_board(board, actor, '七格外唯一可接战的半血敌人只有一个普通盾，速攻先破盾再击破')
        self.play(board, cast)
        self.assertNotIn(target.unit_id, board.units)
        self.assertEqual((actor.position, actor.attacks_used), (core.Position(8, 5), 0))
        standard = self.restore()
        picked = self.standard(standard)
        atomic_json(Path('outcome.json'), dict(manual=cast, manual_defeated=True, standard=picked))
        self.assertEqual(picked.get('skill_code'), self.rush)
        self.play(standard, picked)
        self.assertNotIn(target.unit_id, standard.units)

    def rush_vetoed_movement_never_queues_the_attacks(self):
        target = create_hero('bard', 2)
        board, actor = self.corridor((target, 9, 5))
        actor.traits.append(RushMovementVeto().bind(actor))
        cast = self.charge(actor, 8, 5)
        self.assertTrue(actor.get_skill(self.rush).can_use(board, actor, cast)[0])
        target.shields = 1
        self.play(board, cast)
        self.assertEqual((actor.position, target.current_hp, target.total_shields(), actor.attacks_used),
                         (core.Position(2, 5), 1, 1, 0))
        self.assertFalse(board.pending_chain or board.pending_followup_actions)
        self.assertTrue(any('后续四击落空' in line for line in board.logs))

    def rush_landing_and_direction_preview_disallow_empty_outward_line(self):
        import quickjs

        actor, target = create_hero('excel_r179', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 1, 5), (target, 0, 4)], (actor, target))
        target.current_hp, target.current_mana = 0.25, 0
        skill = actor.get_skill(self.rush)
        snapshot = next(action for action in board.action_snapshot_for(actor)['actions'] if action['code'] == self.rush)
        frontend = Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js'
        source = frontend.read_bytes()
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"spear_rush", stagedPayload:null}; const action = '
                  + json.dumps(snapshot) + '; const selectedAction = () => action; const canInteract = () => true; '
                    'const isRespawnMode = () => false; const positionKey = p => `${p.x},${p.y}`; '
                    'const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                            if not line.startswith('import ')))
        outward = self.charge(actor, 0, 5, -1, 0)
        clipped = self.charge(actor, 1, 4, -1, 0)

        def ui_allows(action):
            view.eval('setStagedCellDirectionCell(' + json.dumps(dict(x=action['x'], y=action['y'])) + ');')
            view.eval('setStagedCellDirection(' + json.dumps(action['direction']) + ');')
            return view.eval('canCompleteTargetSelection()')

        empty_selectable, clipped_selectable = ui_allows(outward), ui_allows(clipped)
        self.assertFalse(skill.can_use(board, actor, outward)[0])
        self.assertEqual(board.build_queued_action(clipped).target_cells, [core.Position(0, 4)])
        self.play(board, clipped)
        self.assertNotIn(target.unit_id, board.units)
        atomic_json(Path('outcome.json'), dict(frontend_sha256=hashlib.sha256(source).hexdigest(),
                    frontend_empty_allowed=empty_selectable, frontend_clipped_allowed=clipped_selectable))
        self.assertFalse(empty_selectable)
        self.assertTrue(clipped_selectable)
