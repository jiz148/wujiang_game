"""R216 formal damage, its ranged breath, and protection decisions."""

import random
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_frost_dragon_edges import FrostFrontEntry
from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class FrostDragonCommon(LucunChoices):
    def two_by_two_flight_crosses_standable_terrain_and_checks_every_landing_cell(self):
        dragon, enemy = create_hero('excel_r216', 1), create_hero('bard', 2)
        blocker = create_hero('bard', 1)
        board = self.board([(dragon, 3, 3), (enemy, 14, 8), (blocker, 5, 4)], (dragon, enemy, blocker))
        board.special_terrain_cells.add((5, 3))
        move = dict(type='move', unit_id=dragon.unit_id, x=6, y=3, path=[dict(x=x, y=3) for x in (4, 5, 6)])
        self.assertTrue(dragon.has_flying)
        self.save_board(board, dragon, '2×2冰龙腾空穿过地形及一名实际在路径上挡路的友军。另在落地非锚点身体格放硬墙。')
        grounded = self.restore()
        ground_dragon = grounded.get_unit(dragon.unit_id)
        FlyingTrait.refresh_flight_state(ground_dragon, suppressing=True)
        with self.assertRaises(core.ActionError):
            grounded.perform_action(move)
        grounded.special_terrain_cells.remove((5, 3))
        with self.assertRaises(core.ActionError):
            grounded.perform_action(move)
        boulder = self.restore()
        boulder.blocked_cells.add((7, 4))
        with self.assertRaises(core.ActionError):
            boulder.perform_action(move)
        self.assertEqual(ground_dragon.position, Position(3, 3))
        start_wall, start_cpu = perf_counter(), process_time()
        self.play(board, move)
        elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        after = board.unit_cells(dragon)
        self.assertCountEqual(after, [Position(x, y) for y in (3, 4) for x in (6, 7)])
        self.assertEqual((dragon.normal_move_actions_used, dragon.normal_move_steps_used), (1, 3))
        self.assertEqual(blocker.position, Position(5, 4))
        self.evidence(move=move, body_after=[cell.to_dict() for cell in after], grounded_rejected=True,
                      non_anchor_hard_block_rejected=True)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    verified_components=['FlyingTrait', 'FrostDragonBody2x2'],
                    choice=move, seed=self.audit_spec['seed'], samples_wall_cpu_ms=[elapsed],
                    selection='真实普通移动越过可站立地形和路径阻挡单位，四格身体全部合法。'))

    def real_nonice_protection_in_frost_pays_two_or_is_refused_before_settlement(self):
        dragon, defender = create_hero('excel_r216', 1), create_hero('bard', 2)
        board = self.board([(dragon, 5, 5), (defender, 9, 5)], (dragon, defender))
        defender.current_hp = defender.max_health = 8
        defender.base_stats.defense = 4
        defender.current_mana = 1
        command = self.skill(dragon, 'frost_weather')
        self.save_board(board, dragon, '同盘远射。清天1魔保护实际挡伤，寒霜1魔因实际费用变2而不能保护，寒霜2魔可正式施放。')
        results = {}
        effect_elapsed = None
        for name, cold, funds in (('clear_paid', False, 1), ('frost_refused', True, 1), ('frost_paid', True, 2)):
            trial = self.restore()
            source, target = [trial.get_unit(unit.unit_id) for unit in (dragon, defender)]
            target.current_mana = funds
            if cold:
                wall, cpu = perf_counter(), process_time()
                self.play(trial, command)
                if funds == 2:
                    effect_elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((trial.has_weather('寒霜'), target.current_mana), (cold, funds))
            attack = self.strike(source, target)
            trial.perform_action(attack)
            reaction = dict(type='chain_react', unit_id=target.unit_id, action_code='protection',
                            target_unit_ids=[target.unit_id])
            if cold and funds == 1:
                self.assertIsNone(trial.pending_chain)
                with self.assertRaises(core.ActionError):
                    trial.perform_action(reaction)
                self.assertEqual((target.current_hp, target.current_mana, target.total_shields()), (7.75, 1, 0))
            else:
                self.assertEqual(trial.pending_chain.current_unit_id(), target.unit_id)
                self.play(trial, reaction)
                self.assertEqual((target.current_hp, target.current_mana, target.total_shields()), (8, 0, 1))
            results[name] = dict(paid=funds - target.current_mana, actual_hp=target.current_hp,
                                 shield_layers=target.total_shields())
        self.evidence(actual_protection_with_and_without_frost=results)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
                    verified_components=['FrostWeatherEffect'], seed=self.audit_spec['seed'], choice=command,
                    samples_wall_cpu_ms=[effect_elapsed], selection='真寒霜施放生效，非冰保护费增加1魔。'))

    def piercing_gale_removes_one_shield_on_each_side_without_dealing_damage(self):
        dragon, friend = [create_hero(code, 1) for code in ('excel_r216', 'bard')]
        enemy, immune = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(dragon, 5, 5), (friend, 8, 5), (enemy, 8, 6), (immune, 9, 6)],
                           (dragon, enemy, friend, immune))
        for unit in (friend, enemy, immune):
            unit.current_hp = unit.max_health = 8
            unit.current_mana = 0
            unit.shields = 1
        immune.magic_immunity = True
        gale = dragon.get_skill('frost_gale')
        right = next(cells for cells in gale.patterns(board, dragon) if all(unit.position in cells
                     for unit in (friend, enemy, immune)))
        self.play(board, self.skill(dragon, gale.code, cells=[cell.to_dict() for cell in right]))
        actual = [(unit.current_hp, unit.total_shields(), unit.has_status('冰霜狂风'))
                  for unit in (friend, enemy, immune)]
        self.evidence(actual_shields_and_effect=actual, order=['友军', '敌军', '魔免敌军'])
        self.assertEqual(actual, [(8, 0, True), (8, 0, True), (8, 1, False)])

    def ice_thorn_default_damage_and_mana_follow_the_same_actual_hit(self):
        dragon = create_hero('excel_r216', 1)
        enemy, shielded, friend, immune = [create_hero('bard', side) for side in (2, 2, 1, 2)]
        board = self.board([(dragon, 5, 5), (enemy, 8, 5), (shielded, 9, 5),
                            (friend, 10, 5), (immune, 11, 5)], (dragon, enemy, shielded, friend, immune))
        for target in (enemy, shielded, friend, immune):
            target.current_hp = target.max_health = 8
            target.current_mana = 2
            target.base_stats.defense = 4
        shielded.shields = 1
        immune.magic_immunity = True
        command = self.skill(dragon, 'ice_thorn', cells=[dict(x=x, y=5) for x in range(7, 13)])
        declared = board.build_queued_action(command)
        self.assertCountEqual(declared.target_unit_ids, [unit.unit_id for unit in (enemy, shielded, friend, immune)])
        self.save_board(board, dragon, '同一条寒冰之刺线有无盾敌友、普通盾敌、魔免敌。以当前攻3、目标守4核对实伤与清魔。')
        self.play(board, command)
        values = [(unit.current_hp, unit.current_mana, unit.total_shields())
                  for unit in (enemy, shielded, friend, immune)]
        self.evidence(command=command, actual_attack=dragon.stat('attack'), actual_result=values,
                      order=['无盾敌军', '普通盾敌军', '无盾友军', '魔免敌军'])
        self.assertEqual(values, [(7.75, 0, 0), (8, 2, 0), (7.75, 0, 0), (8, 2, 0)])

    def standard_remote_leech_pays_for_an_actual_double_kill_without_friendly_fire(self):
        dragon, ally = [create_hero(code, 1) for code in ('excel_r216', 'bard')]
        first, second, west, reserve = [create_hero('bard', 2) for _ in range(4)]
        board = self.board([(dragon, 6, 6), (first, 10, 6), (second, 10, 7), (west, 3, 7),
                            (ally, 3, 6), (reserve, 15, 10)], (dragon, first, second, west, ally, reserve))
        for target in (first, second, west, ally):
            target.current_hp, target.current_mana, target.base_stats.defense = 0.25, 0, 4
        self.play(board, self.skill(dragon, 'frost_weather'))
        self.assertTrue(board.has_weather('寒霜'))
        dragon.current_mana = 2
        breath = dragon.get_skill('remote_dragon_breath')

        def cast(x, y):
            return self.skill(dragon, breath.code, cells=[dict(x=cx, y=cy)
                             for cy in range(y, y + 2) for cx in range(x, x + 2)])

        good, bad = cast(9, 6), cast(3, 6)
        self.assertEqual(breath.name, '远程龙吸')
        self.assertCountEqual(board.build_queued_action(good).target_unit_ids, [first.unit_id, second.unit_id])
        self.assertCountEqual(board.build_queued_action(bad).target_unit_ids, [west.unit_id, ally.unit_id])
        self.save_board(board, dragon, '既有寒霜。远程龙吸右向2×2能击破两敌，左向实际会误伤友军。剩2魔可选此招或其他正式行动。')

        def finish(world, command):
            source = world.get_unit(dragon.unit_id)
            self.assertEqual(command.get('skill_code'), breath.code)
            targets = sorted(world.build_queued_action(command).target_unit_ids)
            self.play(world, command)
            return dict(targets=targets, defeated=sorted(unit.unit_id for unit in (first, second, west, ally)
                                                       if unit.unit_id not in world.units),
                        actual_mana=source.current_mana, actual_use=source.get_skill(breath.code).uses_this_turn)

        harmful = finish(self.restore(), bad)
        self.assertEqual(harmful['defeated'], sorted([ally.unit_id, west.unit_id]))
        manual = finish(board, good)
        self.assertEqual(manual['defeated'], sorted([first.unit_id, second.unit_id]))
        self.assertEqual((manual['actual_mana'], manual['actual_use']), (0, 1))
        trial = self.restore()
        choice, candidates = self.standard(trial, trial.get_unit(dragon.unit_id))
        self.evidence(manual=good, manual_result=manual, harmful=bad, harmful_result=harmful,
                      standard=choice, candidates=candidates)
        actual = finish(trial, choice)
        self.evidence(manual=good, manual_result=manual, harmful=bad, harmful_result=harmful,
                      standard=choice, standard_result=actual, candidates=candidates)
        self.assertEqual(actual, manual)

    def remote_leech_clipped_corner_spends_two_per_use_and_reopens_next_own_turn(self):
        dragon, target, reserve = [create_hero(code, side) for code, side in (
            ('excel_r216', 1), ('bard', 2), ('bard', 2))]
        board = self.board([(dragon, 1, 1), (target, 0, 0), (reserve, 14, 10)], (dragon, target, reserve))
        target.current_hp = target.max_health = 8
        target.base_stats.defense, target.current_mana, target.shields = 4, 0, 1
        dragon.current_mana = 5
        breath = dragon.get_skill('remote_dragon_breath')
        corner = self.skill(dragon, breath.code, cells=[dict(x=0, y=0)])
        self.assertIn([dict(x=0, y=0)], board.skill_action_entry(dragon, breath)['preview']['selection']['patterns'])
        self.assertEqual(board.build_queued_action(corner).target_unit_ids, [target.unit_id])
        self.play(board, corner)
        self.assertEqual((dragon.current_mana, breath.uses_this_turn, target.current_hp, target.total_shields()),
                         (3, 1, 8, 0))
        self.play(board, corner)
        self.assertEqual((dragon.current_mana, breath.uses_this_turn, target.current_hp), (1, 2, 7.75))
        self.assertEqual(dragon.gain_mana(2), 2)
        with self.assertRaises(core.ActionError):
            board.perform_action(corner)
        self.assertEqual((dragon.current_mana, breath.uses_this_turn, target.current_hp), (3, 2, 7.75))
        self.advance(board, dragon)
        hp, mana = target.current_hp, dragon.current_mana
        self.play(board, corner)
        self.assertEqual((mana - dragon.current_mana, breath.uses_this_turn, hp - target.current_hp), (2, 1, 0.25))
        self.evidence(real_clipped=corner, shield_absorbed_first=True, second_hp_loss=0.25,
                      funded_third_refused=True, actual_next_round_cost=2, actual_next_round_damage=0.25)

    def remote_leech_freezes_original_receivers_after_actual_evasion_and_late_entry(self):
        dragon = create_hero('excel_r216', 1)
        evader = create_hero('excel_r168', 2)
        still, entrant, immune = [create_hero('bard', 2) for _ in range(3)]
        board = self.board([(dragon, 5, 4), (evader, 9, 4), (still, 8, 5), (entrant, 10, 5),
                            (immune, 8, 4)], (dragon, evader, still, entrant, immune))
        for target in (evader, still, entrant, immune):
            target.current_hp = target.max_health = 8
            target.base_stats.defense, target.current_mana = 4, 0
        immune.magic_immunity, immune.shields = True, 1
        evader.current_mana = 0.5
        witness = FrostFrontEntry(evader, entrant).bind(dragon)
        dragon.traits.append(witness)
        cells = [dict(x=x, y=y) for y in (4, 5) for x in (8, 9)]
        board.perform_action(self.skill(dragon, 'remote_dragon_breath', cells=cells))
        pending = board.pending_chain
        self.assertEqual(pending.current_unit_id(), evader.unit_id)
        self.assertCountEqual(pending.queued_action.target_unit_ids, [unit.unit_id for unit in (evader, still, immune)])
        self.assertNotIn(entrant.unit_id, pending.options_by_unit)
        self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=10, y=4))
        hp = [unit.current_hp for unit in (evader, still, entrant, immune)]
        self.assertEqual((hp, evader.current_mana, immune.total_shields()), ([8, 7.75, 8, 8], 0, 1))
        self.assertEqual((evader.position, entrant.position), (Position(10, 4), Position(9, 4)))
        self.assertFalse(witness.move['cancelled'])
        self.evidence(original_cells=cells, actual_exit=evader.position.to_dict(), formal_late_entry=witness.move,
                      actual_hp=hp, immune_shield_retained=immune.total_shields())

    def standard_protection_pays_once_and_stops_two_real_lethal_hits(self):
        dragon = create_hero('excel_r216', 1)
        archer, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(dragon, 5, 5), (archer, 10, 5), (reserve, 14, 9)], (archer, dragon, reserve))
        dragon.current_hp, dragon.current_mana = 0.25, 1
        archer.base_stats.attack, archer.base_stats.attack_range = 8, 5
        archer.base_attack_actions_per_turn, archer.current_mana = 2, 0
        incoming = self.strike(archer, dragon)
        board.perform_action(incoming)
        window = board.pending_chain
        self.assertIsNotNone(window)
        self.assertEqual(window.current_unit_id(), dragon.unit_id)
        self.assertIn(('protection', 2), {(option.action_code, option.chain_speed)
                                         for option in window.options_by_unit[dragon.unit_id]})
        hand = dict(type='chain_react', unit_id=dragon.unit_id, action_code='protection',
                    target_unit_ids=[dragon.unit_id])
        self.save_board(board, dragon, '非寒霜，远射必定致死。原生保护实付1魔可给两层盾挡住同一敌轮的两次真伤。')
        fatal = self.restore()
        self.settle(fatal)
        self.assertNotIn(dragon.unit_id, fatal.units)

        def finish(world, response):
            source, shooter = [world.get_unit(unit.unit_id) for unit in (dragon, archer)]
            self.assertIsNotNone(response)
            self.assertEqual(response.get('action_code'), 'protection')
            self.play(world, response)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 0, 1))
            self.play(world, incoming)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields(), shooter.attacks_used),
                             (0.25, 0, 0, 2))
            return dict(actual_fee=1, real_covered_hits=shooter.attacks_used, final_hp=source.current_hp)

        manual = finish(board, hand)
        trial = self.restore()
        source = trial.get_unit(dragon.unit_id)
        before = random.getstate(), trial.chess_rng.getstate()
        choice = ai.choose_chain_reaction(trial, source, trial.reaction_snapshot_for(source)['actions'], 'standard')
        self.assertEqual((random.getstate(), trial.chess_rng.getstate()), before)
        self.evidence(manual=hand, manual_result=manual, standard=choice, real_skip_died=True)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=manual, standard=choice, standard_result=actual, real_skip_died=True)
        self.assertEqual(actual, manual)
