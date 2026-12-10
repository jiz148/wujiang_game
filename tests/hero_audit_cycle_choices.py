"""R198 signed thirty-unit summon choices and attack-to-move comparisons."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json

Position = core.Position


class CycleChoices(MirrorCommonAudit):
    def board(self, pieces, order, *, reserved=0):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.chess_rng = random.Random(seed)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        for unit, x, y in pieces:
            battle.add_unit(unit, Position(x, y))
        for index in range(30 - len(pieces) - reserved):
            battle.add_unit(create_hero('bard', 1), Position(1 + index % 13, 12 + index // 13))
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        return battle

    def chosen(self, battle):
        action, _ = ai.choose_turn_bundle_action(battle, battle.current_turn_bundle_units(), 'standard')
        return action

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(actor, destination):
        return dict(type='move', unit_id=actor.unit_id, **destination.to_dict())

    def cast_at(self, actor, code, destination):
        return self.skill(actor, code, **destination.to_dict())

    def children(self, battle, actor, code):
        return [unit for unit in battle.all_units()
                if unit.hero_code == code and unit.summoner_id == actor.unit_id and unit.alive]

    @staticmethod
    def evidence(**data):
        atomic_json(Path('outcome.json'), data)

    def bicycle_selects_the_only_landing_that_can_form_a_convoy(self):
        owner, foe = create_hero('excel_r198', 1), create_hero('bard', 2)
        board = self.board([(owner, 4, 4), (foe, 11, 4)], (owner, foe))
        owner.current_mana = foe.current_mana = 0
        foe.base_stats.attack_range = 1
        front, rear = Position(5, 4), Position(3, 4)
        allowed = {owner.position, front, rear, Position(6, 4), Position(6, 5)}
        board.blocked_cells.update((x, y) for x in range(2, 7) for y in range(3, 6)
                                   if Position(x, y) not in allowed)
        code = 'summon_bicycle'
        self.assertCountEqual(owner.get_skill(code).available_cells(board, owner), [front, rear])
        self.save_board(board, owner, '两个合法二轮车落点，后格被封，在前格下轮才可实际召出一轮车')

        def finish(world, command):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((command.get('type'), command.get('unit_id'), command.get('skill_code')),
                             ('skill', source.unit_id, code))
            self.play(world, command)
            bike, = self.children(world, source, 'bicycle_rider')
            self.assertEqual((bike.turn_ready, source.current_mana), (False, 0))
            self.advance(world, source)
            self.assertTrue(bike.turn_ready)
            options = bike.get_skill('summon_unicycle').available_cells(world, bike)
            if options:
                self.play(world, self.cast_at(bike, 'summon_unicycle', options[0]))
                wheel, = self.children(world, bike, 'unicycle_rider')
                self.assertFalse(wheel.turn_ready)
                self.assertEqual(world.unit_turn_slot_id(wheel), source.unit_id)
            return dict(bicycle=bike.position.to_dict(), unicycle=len(self.children(world, bike, 'unicycle_rider')))

        hand, rear_cast = (self.cast_at(owner, code, position) for position in (front, rear))
        expected = finish(board, hand)
        alternative = finish(self.restore(), rear_cast)
        self.assertEqual((expected['unicycle'], alternative['unicycle']), (1, 0))
        trial = self.restore()
        choice = self.chosen(trial)
        self.evidence(manual=hand, manual_result=expected, boxed_in=alternative, standard=choice)
        actual = finish(trial, choice)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, boxed_in=alternative,
                      standard=choice, standard_result=actual)

    def unicycle_selects_the_only_landing_with_a_followup_attack(self):
        owner, foe = create_hero('excel_r198', 1), create_hero('bard', 2)
        board = self.board([(owner, 4, 4), (foe, 12, 4)], (owner, foe), reserved=1)
        self.play(board, self.cast_at(owner, 'summon_bicycle', Position(5, 4)))
        bike, = self.children(board, owner, 'bicycle_rider')
        self.advance(board, owner)
        owner.cannot_move = owner.cannot_attack = True
        owner.current_mana = foe.current_mana = 0
        foe.current_hp, foe.base_stats.defense, foe.base_stats.attack_range = 0.125, 1, 1
        front, rear = Position(6, 4), Position(5, 3)
        board.blocked_cells.update({(4, 3), (4, 5), (5, 5), (6, 3), (6, 5)})
        code = 'summon_unicycle'
        self.assertTrue(bike.turn_ready)
        self.assertFalse(owner.get_skill('summon_bicycle').can_use(board, owner)[0])
        self.assertCountEqual(bike.get_skill(code).available_cells(board, bike), [front, rear])
        self.save_board(board, bike, '二轮车已进入根本人轮，前后两个合法落点，只有前格一轮车下轮可以在五步内接战',
                        root=owner.unit_id)

        def finish(world, command):
            root, parent, enemy = (world.get_unit(unit.unit_id) for unit in (owner, bike, foe))
            self.assertEqual((command.get('type'), command.get('unit_id'), command.get('skill_code')),
                             ('skill', parent.unit_id, code))
            self.play(world, command)
            child, = self.children(world, parent, 'unicycle_rider')
            anchor = child.position
            self.assertFalse(child.turn_ready)
            self.advance(world, root)
            self.assertTrue(child.turn_ready)
            self.assertEqual(world.unit_turn_slot_id(child), root.unit_id)
            reachable = world.reachable_positions(child, max_distance=child.normal_move_distance(), use_movement_cost=True)
            engagement = sorted((cell for cell in reachable if cell.distance_to(enemy.position) == 1),
                                key=lambda cell: (cell.y, cell.x))
            if engagement:
                self.play(world, self.move(child, engagement[0]))
                self.assertTrue(world.unit_target_in_range_and_line(child, enemy, child.targeting_range()))
                self.play(world, self.attack(child, enemy))
            return dict(anchor=anchor.to_dict(), engagement=len(engagement), defeated=enemy.unit_id not in world.units)

        hand, rear_cast = (self.cast_at(bike, code, position) for position in (front, rear))
        expected = finish(board, hand)
        alternative = finish(self.restore(), rear_cast)
        self.assertEqual((expected['defeated'], alternative['defeated']), (True, False))
        trial = self.restore()
        choice = self.chosen(trial)
        self.evidence(manual=hand, manual_result=expected, distant=alternative, standard=choice)
        actual = finish(trial, choice)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, distant=alternative,
                      standard=choice, standard_result=actual)

    def mobility_fixture(self, component):
        owner, decoy, foe = (create_hero(kind, side) for kind, side in (
            ('excel_r198', 1), ('bard', 2), ('bard', 2)))
        reserves = {'root': 1, 'bicycle': 2, 'unicycle': 4}
        board = self.board([(owner, 3, 4), (decoy, 7, 4), (foe, 10, 4)],
                           (owner, decoy, foe), reserved=reserves[component])
        owner.current_mana = 0
        first = Position(3, 3) if component == 'root' else Position(4, 4)
        self.play(board, self.cast_at(owner, 'summon_bicycle', first))
        bike, = self.children(board, owner, 'bicycle_rider')
        actor = owner
        if component != 'root':
            owner.cannot_move = owner.cannot_attack = True
            self.advance(board, owner)
            unicycle = Position(4, 3) if component == 'bicycle' else Position(5, 4)
            self.play(board, self.cast_at(bike, 'summon_unicycle', unicycle))
            actor = bike
        if component == 'unicycle':
            actor, = self.children(board, bike, 'unicycle_rider')
            bike.cannot_move = bike.cannot_attack = True
            self.advance(board, owner)
            self.play(board, self.cast_at(owner, 'summon_bicycle', Position(2, 4)))
            self.play(board, self.cast_at(bike, 'summon_unicycle', Position(4, 3)))
        owner.current_mana = decoy.current_mana = foe.current_mana = 0
        decoy.current_hp, decoy.base_stats.defense = 0.125, 1
        self.assertEqual(len(board.all_units()), 30)
        self.play(board, self.move(actor, Position(6, 4)))
        self.assertEqual((actor.normal_move_actions_used, actor.normal_move_actions_per_turn(),
                          actor.remaining_normal_move_distance(board)), (1, 1, 0))
        self.assertGreater(actor.normal_move_steps_used, 0)
        self.assertFalse(board.action_snapshot_for(actor)['can_move'])
        self.assertTrue(board.unit_target_in_range_and_line(actor, decoy, actor.targeting_range()))
        self.assertFalse(board.unit_target_in_range_and_line(actor, foe, actor.targeting_range()))
        return board, actor, decoy, foe

    def compare_mobility(self, component, timing):
        board, actor, decoy, foe = self.mobility_fixture(component)
        self.save_board(board, actor, '已实际走完唯一普通移动。近处目标可一击破坏，远处目标必须再普通移动才能贴身')
        origin_steps = actor.normal_move_steps_used
        manual_hit = self.attack(actor, decoy)
        manual_move = self.move(actor, Position(9, 4))

        def attack_then_move(world, command, *, standard):
            source, target = world.get_unit(actor.unit_id), world.get_unit(foe.unit_id)
            self.assertEqual((command.get('type'), command.get('unit_id'), command.get('target_unit_id')),
                             ('attack', source.unit_id, decoy.unit_id))
            started_wall, started_cpu = perf_counter(), process_time()
            self.play(world, command)
            attack_elapsed = [(perf_counter() - started_wall) * 1000, (process_time() - started_cpu) * 1000]
            self.assertNotIn(decoy.unit_id, world.units)
            expected = (1, 2, origin_steps) if component == 'root' else (0, 1, 0)
            self.assertEqual((source.normal_move_actions_used, source.normal_move_actions_per_turn(),
                              source.normal_move_steps_used), expected)
            self.assertTrue(world.action_snapshot_for(source)['can_move'])
            self.assertEqual((source.attacks_used, source.remaining_normal_move_distance(world)), (1, 5))
            reports = []
            with prediction_observer(reports.append):
                follow = self.chosen(world) if standard else manual_move
            self.assertEqual((follow.get('type'), follow.get('unit_id')), ('move', source.unit_id))
            self.play(world, follow)
            self.assertTrue(world.unit_target_in_range_and_line(source, target, source.targeting_range()))
            self.assertEqual((source.normal_move_actions_used, source.attacks_used), (expected[0] + 1, 1))
            self.assertEqual(source.remaining_normal_move_distance(world), 0)
            candidates = [len(item['moves']) for report in reports for item in report['candidates']
                          if item['actor'] == source.unit_id]
            return dict(attack=command, movement=follow, refreshed=expected, close=True), attack_elapsed, candidates

        expected, _, _ = attack_then_move(board, manual_hit, standard=False)
        trial = self.restore()
        choice = self.chosen(trial)
        self.evidence(manual=expected, standard_attack=choice)
        actual, elapsed, candidates = attack_then_move(trial, choice, standard=True)
        self.assertEqual((actual['refreshed'], actual['close']), (expected['refreshed'], expected['close']))
        self.assertTrue(candidates and candidates[-1] > 0)
        self.evidence(manual=expected, standard=actual, post_attack_move_candidates=candidates[-1])
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, choice=choice,
                    candidates=candidates[-1], seed=self.audit_spec['seed'], samples_wall_cpu_ms=[elapsed],
                    verified_components=[timing], selection='实际普攻触发移动额度变化，随后标准 AI 重新生成并执行普通移动'))

    def root_moves_again_after_an_actual_attack(self):
        self.compare_mobility('root', 'ExtraMoveAfterAttackTrait')

    def bicycle_moves_again_after_an_actual_attack(self):
        self.compare_mobility('bicycle', 'bicycle_move_reset')

    def unicycle_moves_again_after_an_actual_attack(self):
        self.compare_mobility('unicycle', 'unicycle_move_reset')

    def swiftness_creates_the_first_real_attack_at_nine_cells(self):
        owner, foe = create_hero('excel_r198', 1), create_hero('bard', 2)
        board = self.board([(owner, 2, 5), (foe, 11, 5)], (owner, foe), reserved=1)
        self.play(board, self.cast_at(owner, 'summon_bicycle', Position(1, 5)))
        owner.current_mana = 1
        foe.current_mana, foe.current_hp, foe.base_stats.defense, foe.base_stats.attack_range = 0, 0.125, 1, 1
        landing = Position(10, 5)
        hand = self.skill(owner, 'shensu')
        movement = self.move(owner, landing)
        attack = self.attack(owner, foe)
        self.assertEqual((owner.normal_move_distance(), owner.targeting_range()), (5, 1))
        self.assertNotIn(landing, board.reachable_positions(owner, max_distance=5, use_movement_cost=True))
        with self.assertRaises(core.ActionError):
            board.perform_action(movement)
        self.assertFalse(owner.get_skill('summon_bicycle').can_use(board, owner)[0])
        self.save_board(board, owner, '敌人在九格外，能用的资源是1魔。神速可走八步并真正普攻击破')

        def finish(world, action, *, standard):
            source, target = world.get_unit(owner.unit_id), world.get_unit(foe.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, 'shensu'))
            self.play(world, action)
            self.assertEqual((source.current_mana, source.normal_move_distance(), source.normal_move_actions_used),
                             (0, 8, 0))
            march = self.chosen(world) if standard else movement
            self.assertEqual((march.get('type'), march.get('unit_id')), ('move', source.unit_id))
            self.play(world, march)
            self.assertGreater(source.normal_move_steps_used, 5)
            self.assertLessEqual(source.normal_move_steps_used, 8)
            self.assertIsNone(source.get_status('神速'))
            self.assertTrue(world.unit_target_in_range_and_line(source, target, source.targeting_range()))
            strike = self.chosen(world) if standard else attack
            self.assertEqual((strike.get('type'), strike.get('target_unit_id')), ('attack', target.unit_id))
            self.play(world, strike)
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual((source.normal_move_actions_per_turn(), source.normal_move_actions_used), (2, 1))
            self.assertEqual(source.remaining_normal_move_distance(world), 5)
            return dict(move=march, attack=strike, walked=source.normal_move_steps_used,
                        defeated=target.unit_id, ordinary_move_after_attack=5)

        expected = finish(board, hand, standard=False)
        trial = self.restore()
        selected = self.chosen(trial)
        self.evidence(manual=hand, manual_result=expected, standard=selected)
        actual = finish(trial, selected, standard=True)
        self.assertEqual(actual['defeated'], expected['defeated'])
        self.evidence(manual=hand, manual_result=expected, standard=selected, standard_result=actual)

    def pierce_finishes_two_enemies_and_ordinary_attack_one(self):
        owner, near, far, witness = (create_hero(kind, side) for kind, side in (
            ('excel_r198', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 5, 5), (near, 6, 5), (far, 7, 5), (witness, 7, 6)],
                           (owner, near, far, witness))
        owner.current_mana = 1.5
        for enemy in (near, far, witness):
            enemy.current_mana = 0
            enemy.base_stats.defense = 1
        near.current_hp = far.current_hp = 0.125
        hand = self.skill(owner, 'pierce', cells=[unit.position.to_dict() for unit in (near, far)])
        self.assertIsNotNone(board.build_queued_action(self.attack(owner, near)))
        self.assertTrue(owner.get_skill('summon_bicycle').available_cells(board, owner))
        self.assertTrue(board.action_snapshot_for(owner)['can_move'])
        self.save_board(board, owner, '没有预先用掉普攻、移动或召唤，身前两格穿刺可一次击破两名残血敌将')

        def finish(world, action):
            source, observer = world.get_unit(owner.unit_id), world.get_unit(witness.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, 'pierce'))
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, (near.unit_id, far.unit_id))
            witness_before = observer.current_hp
            self.play(world, action)
            self.assertTrue(all(target.unit_id not in world.units for target in (near, far)))
            self.assertEqual((source.current_mana, source.attacks_used, source.normal_move_actions_per_turn(),
                              source.get_skill('pierce').uses_this_turn, observer.current_hp), (0, 0, 1, 1, witness_before))
            return dict(defeated=[near.unit_id, far.unit_id], witness_hp=observer.current_hp, move_allowance=1)

        expected = finish(board, hand)
        ordinary = self.restore()
        self.play(ordinary, self.attack(ordinary.get_unit(owner.unit_id), ordinary.get_unit(near.unit_id)))
        self.assertNotIn(near.unit_id, ordinary.units)
        self.assertEqual(ordinary.get_unit(far.unit_id).current_hp, 0.125)
        trial = self.restore()
        selected = self.chosen(trial)
        self.evidence(manual=hand, manual_result=expected, ordinary_defeated=[near.unit_id], standard=selected)
        actual = finish(trial, selected)
        self.assertEqual(expected, actual)
        self.evidence(manual=hand, manual_result=expected, ordinary_defeated=[near.unit_id],
                      standard=selected, standard_result=actual)

    def evasion_spends_half_mana_to_leave_the_actual_lethal_cell(self):
        owner, foe = create_hero('excel_r198', 1), create_hero('bard', 2)
        origin = Position(0, 5)
        board = self.board([(owner, origin.x, origin.y), (foe, 3, 5)], (foe, owner))
        owner.current_hp, owner.current_mana, foe.base_stats.attack = 0.125, 1, 8
        incoming = self.attack(foe, owner)
        board.perform_action(incoming)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertEqual(board.pending_chain.queued_action.target_cells, [origin])
        self.assertEqual(owner.get_skill('evasion').chain_speed, 2)
        self.save_board(board, owner, '实际攻8敌方普攻连锁，守4且0.125血的本体若留在原格将被破坏')

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('action_code')),
                             ('chain_react', source.unit_id, 'evasion'))
            self.play(world, action)
            self.assertEqual((source.current_hp, source.current_mana, origin.distance_to(source.position),
                              source.get_skill('evasion').uses_this_battle), (0.125, 0.5, 1, 1))
            self.assertEqual((source.normal_move_actions_used, source.normal_move_actions_per_turn()), (0, 1))
            return dict(hp=source.current_hp, mana=source.current_mana, landing=source.position.to_dict())

        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(owner.unit_id, skipped.units)
        command = dict(type='chain_react', unit_id=owner.unit_id, action_code='evasion', x=0, y=4)
        expected = finish(board, command)
        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        selected = ai.choose_chain_reaction(trial, source, trial.reaction_snapshot_for(source)['actions'], 'standard')
        self.evidence(manual=command, manual_result=expected, skip_defeated=True, standard=selected)
        self.assertIsNotNone(selected)
        actual = finish(trial, selected)
        self.assertEqual((actual['hp'], actual['mana']), (expected['hp'], expected['mana']))
        self.evidence(manual=command, manual_result=expected, skip_defeated=True,
                      standard=selected, standard_result=actual)
