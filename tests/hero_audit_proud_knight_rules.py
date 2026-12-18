"""R200 victory from an actual personal defeat, with a warhorse control."""

import json
from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_big_stone_ai import BigStoneChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class ProudKnightRules(BigStoneChoices):
    def board(self, pieces, order, *, reserved=0, background_side=1):
        board = super().board(pieces, order, reserved=reserved, background_side=background_side)
        board.fast_ai_simulation = False
        return board

    def standard_protects_the_mount_in_a_real_lethal_chain(self):
        knight, attacker = create_hero('excel_r200', 1), create_hero('bard', 2)
        board = self.board([(knight, 5, 5), (attacker, 6, 5)], (attacker, knight),
                           reserved=1, background_side=2)
        mount = board.mounted_unit_for(knight)
        knight.current_mana = 1
        mount.current_hp, attacker.base_stats.attack, attacker.current_mana = .25, 12, 0
        incoming = self.attack(attacker, knight)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), knight.unit_id)
        self.assertEqual(knight.get_skill('protection').chain_speed, 2)
        self.assertIs(board.reaction_proxy_target(knight, board.pending_chain.queued_action), mount)
        self.save_board(board, knight, '实际敌方致命普攻已经声明，骑手可付一魔保护受体钢铁马')

        failed = self.restore()
        self.settle(failed)
        self.assertNotIn(mount.unit_id, failed.units)
        self.assertIsNone(failed.mounted_unit_for(failed.get_unit(knight.unit_id)))

        def respond(world, command):
            rider, body = world.get_unit(knight.unit_id), world.get_unit(mount.unit_id)
            original_health = rider.current_hp
            self.assertEqual((command.get('type'), command.get('unit_id'), command.get('action_code')),
                             ('chain_react', rider.unit_id, 'protection'))
            self.play(world, command)
            self.assertEqual((rider.current_hp, rider.total_shields(), rider.current_mana),
                             (original_health, 0, 0))
            self.assertEqual((body.current_hp, body.total_shields()), (.25, 1))
            self.advance(world, rider)
            self.assertEqual((body.total_shields(), body.current_hp), (0, .25))
            self.assertIs(world.mounted_unit_for(rider), body)
            return dict(mount=body.unit_id, hp=body.current_hp, rider_hp=rider.current_hp,
                        rider_mana=rider.current_mana, remaining_shields=body.total_shields())

        hand = dict(type='chain_react', unit_id=knight.unit_id, action_code='protection')
        manual = respond(board, hand)
        attempt = self.restore()
        rider = attempt.get_unit(knight.unit_id)
        chosen = ai.choose_chain_reaction(attempt, rider, attempt.reaction_snapshot_for(rider)['actions'], 'standard')
        self.outcome(incoming=incoming, manual=hand, manual_result=manual, standard=chosen, without_protection='坐骑被击破')
        actual = respond(attempt, chosen)
        self.assertEqual(manual, actual)
        repeated = self.restore()
        rider, foe = repeated.get_unit(knight.unit_id), repeated.get_unit(attacker.unit_id)
        body = repeated.get_unit(mount.unit_id)
        rider.current_mana, foe.base_attack_actions_per_turn = 2, 2
        self.play(repeated, hand)
        self.assertEqual((rider.current_mana, body.total_shields()), (1, 1))
        repeated.perform_action(incoming)
        reactions = repeated.reaction_snapshot_for(rider)['actions']
        self.assertNotIn('protection', {action.get('action_code') for action in reactions})
        self.assertFalse(rider.get_skill('protection').can_use(repeated, rider)[0])
        self.settle(repeated)
        self.assertEqual((rider.current_mana, body.total_shields(), body.current_hp), (1, 0, .25))
        self.advance(repeated, foe)
        repeated.perform_action(incoming)
        self.assertIn('protection', {option.action_code for option in repeated.pending_chain.options_by_unit[rider.unit_id]})
        self.play(repeated, hand)
        self.assertEqual((rider.current_mana, body.total_shields(), body.current_hp), (0, 1, .25))
        self.outcome(incoming=incoming, manual=hand, manual_result=manual, standard=chosen,
                     standard_result=actual, without_protection='坐骑被击破')

    def standard_pierce_breaks_two_foes_and_triggers_both_victories(self):
        knight = create_hero('excel_r200', 1)
        near, far, reserve = (create_hero('bard', 2) for _ in range(3))
        board = self.board([(knight, 5, 5), (near, 6, 5), (far, 7, 5), (reserve, 10, 8)],
                           (knight, near, far, reserve), reserved=1, background_side=2)
        knight.current_hp, knight.current_mana = .25, 1.5
        for enemy in (near, far):
            enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = .25, 0, 1
        self.save_board(board, knight, '两个目标同在横向两格中，骑手单独普攻只击破近敌，正式穿刺可击破两名')
        hand = self.skill(knight, 'pierce', cells=[near.position.to_dict(), far.position.to_dict()])
        basic = self.restore()
        self.play(basic, self.attack(basic.get_unit(knight.unit_id), basic.get_unit(near.unit_id)))
        self.assertNotIn(near.unit_id, basic.units)
        self.assertIn(far.unit_id, basic.units)
        self.assertEqual(basic.get_unit(knight.unit_id).stat('defense'), 3)

        def execute(world, action):
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', knight.unit_id, 'pierce'))
            self.assertCountEqual(action['cells'], hand['cells'])
            self.play(world, action)
            owner = world.get_unit(knight.unit_id)
            self.assertNotIn(near.unit_id, world.units)
            self.assertNotIn(far.unit_id, world.units)
            self.assertIn(reserve.unit_id, world.units)
            self.assertEqual((owner.stat('defense'), owner.current_hp, owner.current_mana),
                             (4, owner.max_health, owner.max_mana()))
            return dict(defense=owner.stat('defense'), hp=owner.current_hp, mana=owner.current_mana)

        expected = execute(board, hand)
        attempt = self.restore()
        choice = ai.choose_turn_bundle_action(attempt, attempt.current_turn_bundle_units(), 'standard')[0]
        self.outcome(manual=hand, manual_result=expected, standard=choice, basic='只击破近敌')
        actual = execute(attempt, choice)
        self.assertEqual(expected, actual)
        self.outcome(manual=hand, manual_result=expected, standard=choice, standard_result=actual,
                     basic='只击破近敌')

    def pierce_clips_at_edge_pays_twice_and_resets_on_next_turn(self):
        import quickjs

        knight, edge = create_hero('excel_r200', 1), create_hero('bard', 2)
        board = self.board([(knight, 1, 4), (edge, 0, 4)], (knight, edge),
                           reserved=1, background_side=2)
        edge.current_hp = edge.max_health = 10
        edge.base_stats.defense, edge.current_mana, edge.shields = 1, 0, 1
        skill = knight.get_skill('pierce')
        clipped = self.skill(knight, 'pierce', cells=[edge.position.to_dict()])
        incomplete = self.skill(knight, 'pierce', cells=[Position(2, 4).to_dict()])
        snapshot = next(entry for entry in board.action_snapshot_for(knight)['actions']
                        if entry['code'] == 'pierce')
        source = Path(__file__).resolve().parents[1] / 'static' / 'tactical' / 'targeting.js'
        context = quickjs.Context()
        context.eval('const state = {selectedActionCode:"pierce", stagedPayload:null};'
                     + 'const actualAction = ' + json.dumps(snapshot) + ';'
                     + 'const hoveredAction = () => actualAction; const selectedAction = hoveredAction;'
                     + 'const isGameOver = () => false; const isRespawnMode = () => false;'
                     + 'const positionKey = p => p.x + "," + p.y;'
                     + 'const positionsToSet = cells => new Set(cells.map(positionKey));')
        context.eval('\n'.join(line.removeprefix('export ') for line in source.read_text(encoding='utf-8').splitlines()
                               if not line.startswith('import ')))
        full = [Position(x, 4).to_dict() for x in (2, 3)]
        for cells, complete in ((full[:1], False), (full, True), (clipped['cells'], True)):
            context.eval('setStagedPatternCells(' + json.dumps(cells) + ');')
            shown = json.loads(context.eval('JSON.stringify([...currentPreview().secondaryCellKeys])'))
            self.assertCountEqual(shown, [f"{cell['x']},{cell['y']}" for cell in cells])
            self.assertEqual(context.eval('patternSelectionCanComplete(actualAction)'), complete)
        with self.assertRaises(ActionError):
            board.perform_action(incomplete)
        self.assertEqual((knight.current_mana, skill.uses_this_turn), (5, 0))
        self.play(board, clipped)
        self.assertEqual((knight.current_mana, skill.uses_this_turn, edge.current_hp, edge.total_shields()),
                         (3.5, 1, 10, 0))
        self.play(board, clipped)
        self.assertEqual((knight.current_mana, skill.uses_this_turn), (2, 2))
        self.assertLess(edge.current_hp, 10)
        with self.assertRaises(ActionError):
            board.perform_action(clipped)
        self.advance(board, knight)
        mana = knight.current_mana
        self.assertEqual(skill.uses_this_turn, 0)
        self.play(board, clipped)
        self.assertEqual((knight.current_mana, skill.uses_this_turn), (mana - 1.5, 1))

    def conquest_reaches_ten_stops_at_a_wall_and_respects_real_magic_immunity(self):
        knight, in_range, outside = (create_hero(code, side) for code, side in (
            ('excel_r200', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(knight, 1, 4), (in_range, 11, 4), (outside, 12, 4)],
                           (knight, in_range, outside), reserved=1, background_side=2)
        in_range.current_mana, in_range.shields = 0, 1
        board.blocked_cells.add((4, 4))
        skill = knight.get_skill('proud_heaven_conquest')
        self.assertIn(in_range.unit_id, skill.preview(board, knight)['target_unit_ids'])
        self.assertNotIn(outside.unit_id, skill.preview(board, knight)['target_unit_ids'])
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(knight, skill.code, target_unit_id=outside.unit_id))
        self.assertEqual(skill.uses_this_battle, 0)
        original_hp = in_range.current_hp
        self.play(board, self.skill(knight, skill.code, target_unit_id=in_range.unit_id))
        self.assertEqual((in_range.position, in_range.total_shields(), in_range.current_hp, skill.uses_this_battle),
                         (Position(5, 4), 0, original_hp, 1))
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(knight, skill.code, target_unit_id=in_range.unit_id))

        knight, priest = create_hero('excel_r200', 1), create_hero('bard', 2)
        board = self.board([(knight, 1, 4), (priest, 6, 4)], (priest, knight), reserved=1, background_side=2)
        priest.current_mana = 2
        self.play(board, self.skill(priest, 'baptism', target_unit_id=priest.unit_id))
        self.advance(board, knight)
        self.assertTrue(priest.magic_immunity)
        priest.shields = 1
        original = (priest.position, priest.current_hp, priest.total_shields())
        self.play(board, self.skill(knight, 'proud_heaven_conquest', target_unit_id=priest.unit_id))
        self.assertEqual((priest.position, priest.current_hp, priest.total_shields()), original)

        knight, evader = create_hero('excel_r200', 1), create_hero('excel_r162', 2)
        board = self.board([(knight, 1, 4), (evader, 6, 4)], (knight, evader),
                           reserved=1, background_side=2)
        evader.current_mana, evader.shields = .5, 1
        old_cell, old_hp = evader.position, evader.current_hp
        action = self.skill(knight, 'proud_heaven_conquest', target_unit_id=evader.unit_id)
        board.perform_action(action)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        self.assertIn('evasion', {item.action_code for item in board.pending_chain.options_by_unit[evader.unit_id]})
        self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=7, y=4))
        self.assertEqual((evader.position, evader.current_hp, evader.current_mana, evader.total_shields()),
                         (Position(7, 4), old_hp, 0, 1))
        self.assertIsNone(board.unit_at(old_cell))
        self.assertEqual(knight.get_skill('proud_heaven_conquest').uses_this_battle, 1)

    def a_real_summoned_warhorse_can_be_mounted_by_an_ally(self):
        knight, ally, foe = (create_hero(code, side) for code, side in (
            ('excel_r200', 1), ('bard', 1), ('bard', 2)))
        board = self.board([(knight, 5, 5), (ally, 7, 4), (foe, 7, 5)], (knight, ally, foe),
                           reserved=2, background_side=2)
        cell = Position(6, 4)
        random.seed(1)
        command = self.skill(knight, 'proud_holy_warhorse', choice_code='mana', cells=[cell.to_dict()])
        self.play(board, command)
        warhorse, = self.spawned(board, knight, 'proud_knight_holy_warhorse')
        self.assertIsNone(board.rider_for(warhorse))
        self.assertFalse(warhorse.turn_ready)
        self.advance(board, ally)
        step = dict(type='move', unit_id=ally.unit_id, **cell.to_dict())
        wall, cpu = perf_counter(), process_time()
        self.play(board, step)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((ally.position, warhorse.position, warhorse.summoner_id),
                         (cell, cell, knight.unit_id))
        self.assertIs(board.mounted_unit_for(ally), warhorse)
        self.assertIs(board.rider_for(warhorse), ally)
        self.assertEqual(len(board.all_units()), 30)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=1, choice=step, samples_wall_cpu_ms=[elapsed],
                    verified_components=['ProudRideableTrait'],
                    selection='友军真实重合移动骑上合法召唤的神圣战骑'))

    def autoboard_bonds_change_the_mounted_knight_and_his_real_actions(self):
        knight, foe = create_hero('excel_r200', 1), create_hero('bard', 2)
        board = self.board([(knight, 5, 5), (foe, 6, 5)], (knight, foe),
                           reserved=1, background_side=2)
        horse = board.mounted_unit_for(knight)
        defense = knight.stat('defense'), horse.stat('defense')
        field = SynergyField({1: [dict(category=category, name=name, tier=2)
                                  for category, name in (('role', '骑士'), ('race', '人类'), ('attribute', '光'))]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertEqual((knight.stat('defense'), horse.stat('defense')), (defense[0] + 1, defense[1] + 1))
        knight.current_mana = 5
        foe.current_hp = foe.max_health = horse.current_hp = horse.max_health = 10
        foe.current_mana, foe.base_stats.attack = 0, 9
        cells = [Position(x, 5).to_dict() for x in (6, 7)]
        random.seed(1)
        self.play(board, self.skill(knight, 'pierce', cells=cells))
        self.assertEqual(knight.current_mana, 5)
        self.assertLess(foe.current_hp, 10)
        self.play(board, self.attack(knight, foe))
        self.assertIsNotNone(foe.get_status('羁绊·光·受击'))
        knight.current_mana = 0
        self.advance(board, foe)
        random.seed(1)
        incoming = self.attack(foe, knight)
        self.play(board, incoming)
        self.assertEqual((horse.current_hp, foe.attacks_used), (10, 1))
        self.advance(board, foe)
        self.assertIsNone(foe.get_status('羁绊·光·受击'))
        knight.current_mana = 0
        foe.base_stats.attack = horse.stat('defense') + 1
        raw = board.damage_rule.calculate_damage(foe.stat('attack'), horse.stat('defense'))
        reduced = board.damage_rule.calculate_damage(foe.stat('attack') - 1, horse.stat('defense'))
        self.assertLess(reduced, raw)
        random.seed(1)
        self.play(board, incoming)
        self.assertEqual(horse.current_hp, 10 - reduced)
        self.advance(board, foe)
        knight.current_mana = 0
        random.seed(0)
        self.play(board, incoming)
        self.assertEqual(horse.current_hp, 10 - reduced - raw)

    def personal_defeat_restores_the_knight_but_a_warhorse_defeat_does_not(self):
        knight = create_hero('excel_r200', 1)
        prey, mount_prey, reserve = (create_hero('bard', 2) for _ in range(3))
        board = self.board([(knight, 5, 5), (prey, 10, 5), (mount_prey, 3, 4), (reserve, 12, 5)],
                           (knight, prey, mount_prey, reserve), reserved=1, background_side=2)
        self.assertEqual(len(board.all_units()), 30)
        self.assertIsNotNone(board.mounted_unit_for(knight))
        knight.current_mana = 4.75
        warhorse = self.skill(knight, 'proud_holy_warhorse', choice_code='mana',
                              cells=[Position(4, 4).to_dict()])
        random.seed(1)
        self.play(board, warhorse)
        ally, = self.spawned(board, knight, 'proud_knight_holy_warhorse')
        self.assertEqual((knight.max_mana(), knight.current_mana, ally.position), (4, 4, Position(4, 4)))

        ultimate = knight.get_skill('proud_heaven_conquest')
        self.assertTrue(ultimate.is_ultimate)
        conquest = self.skill(knight, ultimate.code, target_unit_id=prey.unit_id)
        prey.current_mana = 0
        before = prey.current_hp
        self.play(board, conquest)
        self.assertEqual((prey.position, prey.current_hp, ultimate.uses_this_battle),
                         (Position(6, 5), before, 1))
        self.assertFalse(ultimate.can_use(board, knight)[0])

        self.advance(board, knight)
        knight.current_hp, knight.current_mana = .25, .5
        defense = knight.stat('defense')
        self.assertTrue(ally.turn_ready)
        mount_prey.current_hp, mount_prey.current_mana, mount_prey.base_stats.defense = .25, 0, 1
        by_ally = self.attack(ally, mount_prey)
        self.play(board, by_ally)
        self.assertNotIn(mount_prey.unit_id, board.units)
        self.assertEqual((knight.stat('defense'), knight.current_hp, knight.current_mana, ultimate.uses_this_battle),
                         (defense, .25, .5, 1))

        prey.current_hp, prey.current_mana, prey.base_stats.defense = .25, 0, 1
        personally = self.attack(knight, prey)
        actual_units = len(board.all_units())
        self.assertEqual(actual_units, 30)
        wall, cpu = perf_counter(), process_time()
        self.play(board, personally)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertNotIn(prey.unit_id, board.units)
        self.assertEqual((knight.stat('defense'), knight.current_hp, knight.current_mana, ultimate.uses_this_battle),
                         (defense + 1, knight.max_health, 4, 0))
        second = self.skill(knight, ultimate.code, target_unit_id=reserve.unit_id)
        old_range = board.distance_between_units(knight, reserve)
        reserve.current_mana = 0
        self.play(board, second)
        self.assertLess(board.distance_between_units(knight, reserve), old_range)
        self.assertEqual(ultimate.uses_this_battle, 1)

        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=1, choice=personally, samples_wall_cpu_ms=[sample],
                    verified_components=['ProudKnightVictory'],
                    selection='战骑真实击破无成长；本体真实击破加守与回血魔，天征可正式再用'))
        self.outcome(ally_action=by_ally, own_action=personally, replay_ultimate=second,
                     restored_mana=knight.current_mana, final_defense=knight.stat('defense'))
