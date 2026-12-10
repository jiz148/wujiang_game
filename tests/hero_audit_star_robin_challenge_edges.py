"""R202 live challenge at real declaration, chain and movement boundaries."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.star_robin import StarChallengeAura
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class StarRobinChallengeEdges(MirrorCommonAudit):
    def fixture(self, pieces, order, *, reserved=0):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = Battle(width=16, height=16)
        battle.fast_ai_simulation = False
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        for unit, cell in pieces:
            battle.add_unit(unit, cell)
        for index in range(30 - len(pieces) - reserved):
            spare = create_hero('elite_soldier', 1 + (index % 2))
            battle.add_unit(spare, Position(1 + index % 13, 9 + index // 13))
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), order[0])
        return battle

    def challenge(self, battle, robin):
        aura, = (effect for effect in battle.field_effects
                 if isinstance(effect, StarChallengeAura) and effect.robin_id == robin.unit_id)
        return aura

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id,
                    **target.position.to_dict())

    @staticmethod
    def walk(actor, target):
        return dict(type='move', unit_id=actor.unit_id, **target.to_dict())

    def challenge_covers_inclusive_diagonal_six_and_stops_at_seven(self):
        robin, enemy, ally = (create_hero('excel_r202', 1), create_hero('elite_soldier', 2),
                             create_hero('elite_soldier', 1))
        centre, inside, outside = Position(7, 7), Position(13, 13), Position(14, 13)
        board = self.fixture([(robin, centre), (enemy, inside), (ally, Position(14, 14))],
                             (enemy, robin, ally))
        aura = self.challenge(board, robin)
        self.assertEqual(len(aura.affected_cells(board)), 169)
        self.assertTrue(aura.covers(board, enemy))
        enemy.base_stats.attack = 7
        enemy.current_mana = 2
        ally.current_hp = ally.max_health = 10
        command = self.attack(enemy, ally)
        with self.assertRaises(ActionError):
            board.perform_action(command)
        haste = self.skill(enemy, 'shensu')
        with self.assertRaises(ActionError):
            board.perform_action(haste)
        self.assertEqual((ally.current_hp, enemy.attacks_used, enemy.current_mana), (10, 0, 2))

        self.play(board, self.walk(enemy, outside))
        self.assertFalse(aura.covers(board, enemy))
        self.play(board, haste)
        self.assertEqual(enemy.current_mana, 1)
        self.assertTrue(enemy.has_status('神速'))
        self.play(board, command)
        self.assertLess(ally.current_hp, 10)
        atomic_json(Path('outcome.json'), dict(radius_six=inside.to_dict(), radius_seven=outside.to_dict(),
                                             cells=169, ally_hp=ally.current_hp, self_haste_paid=1))

    def area_pierce_must_cover_robin_then_really_resolves_both_targets(self):
        robin, enemy = create_hero('excel_r202', 1), create_hero('excel_r201', 2)
        ally, other = (create_hero('elite_soldier', 1) for _ in range(2))
        board = self.fixture([(enemy, Position(5, 5)), (robin, Position(6, 5)),
                              (ally, Position(7, 5)), (other, Position(5, 7))],
                             (enemy, robin, ally, other))
        enemy.current_mana = 3
        enemy.base_stats.attack = 8
        for target in (robin, ally, other):
            target.current_hp = target.max_health = 10
            target.current_mana = 0
        pierce = enemy.get_skill('pierce')
        target_without_robin = self.skill(enemy, pierce.code, cells=[dict(x=5, y=6), dict(x=5, y=7)])
        with self.assertRaises(ActionError):
            board.perform_action(target_without_robin)
        self.assertEqual((enemy.current_mana, pierce.uses_this_turn, other.current_hp), (3, 0, 10))
        target_with_robin = self.skill(enemy, pierce.code,
                                       cells=[robin.position.to_dict(), ally.position.to_dict()])
        turn = board.build_queued_action(target_with_robin)
        self.assertCountEqual(turn.target_unit_ids, [robin.unit_id, ally.unit_id])
        units = len(board.all_units())
        self.assertEqual(units, 30)
        wall, cpu = perf_counter(), process_time()
        self.play(board, target_with_robin)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertLess(robin.current_hp, 10)
        self.assertLess(ally.current_hp, 10)
        self.assertEqual((enemy.current_mana, pierce.uses_this_turn, other.current_hp), (1.5, 1, 10))
        atomic_json(Path('outcome.json'), dict(declared=turn.target_unit_ids, robin_hp=robin.current_hp,
                                             ally_hp=ally.current_hp, omitted_hp=other.current_hp))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units,
                    seed=self.audit_spec['seed'], choice=target_with_robin, samples_wall_cpu_ms=[sample],
                    verified_components=['StarChallengeAura'],
                    selection='拒绝仅覆盖其他单位的穿刺，允许并实际结算同一者包含罗宾的穿刺'))

    def cell_mode_self_blink_cannot_bypass_challenge_but_a_normal_walk_can_exit(self):
        robin, enemy = create_hero('excel_r202', 1), create_hero('excel_r054', 2)
        original, outside, endpoint = Position(11, 5), Position(12, 5), Position(12, 4)
        board = self.fixture([(robin, Position(5, 5)), (enemy, original)], (enemy, robin))
        aura = self.challenge(board, robin)
        self.assertTrue(aura.covers(board, enemy))
        blink = enemy.get_skill('magus_blink')
        command = self.skill(enemy, blink.code, **endpoint.to_dict())
        mana = enemy.current_mana
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.assertEqual((enemy.position, enemy.current_mana, blink.uses_this_battle), (original, mana, 0))
        self.play(board, self.walk(enemy, outside))
        self.assertFalse(aura.covers(board, enemy))
        self.play(board, command)
        self.assertEqual((enemy.position, blink.uses_this_battle, blink.cooldown_remaining), (endpoint, 1, 2))
        atomic_json(Path('outcome.json'), dict(blocked_from=original.to_dict(),
                                             walk_exit=outside.to_dict(), blink_landing=endpoint.to_dict()))

    def source_defeat_releases_another_target_in_the_same_enemy_turn(self):
        robin, enemy, ally = (create_hero('excel_r202', 1), create_hero('elite_soldier', 2),
                             create_hero('elite_soldier', 1))
        board = self.fixture([(robin, Position(6, 5)), (enemy, Position(5, 5)), (ally, Position(5, 6))],
                             (enemy, robin, ally))
        aura = self.challenge(board, robin)
        enemy.base_stats.attack, enemy.base_attack_actions_per_turn = 11, 2
        robin.current_hp, robin.current_mana = .25, 0
        ally.current_hp = ally.max_health = 10
        blocked = self.attack(enemy, ally)
        with self.assertRaises(ActionError):
            board.perform_action(blocked)
        self.assertEqual((ally.current_hp, enemy.attacks_used), (10, 0))
        current = board.turn_number
        self.play(board, self.attack(enemy, robin))
        self.assertFalse(robin.alive)
        self.assertNotIn(aura, board.field_effects)
        self.assertIsNone(board.winner)
        self.play(board, blocked)
        self.assertLess(ally.current_hp, 10)
        self.assertEqual((enemy.attacks_used, board.turn_number), (2, current))
        atomic_json(Path('outcome.json'), dict(robin_destroyed=True, ally_hp=ally.current_hp, turn=current))

    def either_self_protection_payload_works_inside_the_challenge(self):
        branches = []
        for form in ('explicit', 'implicit', 'skip'):
            robin, defender = create_hero('excel_r202', 1), create_hero('excel_r174', 2)
            board = self.fixture([(robin, Position(6, 6)), (defender, Position(7, 6))], (robin, defender))
            defender.current_mana = 2
            defender.current_hp = defender.max_health = 10
            self.assertTrue(self.challenge(board, robin).covers(board, defender))
            board.perform_action(dict(type='attack', unit_id=robin.unit_id, cells=[dict(x=7, y=6)]))
            self.assertEqual(board.pending_chain.current_unit_id(), defender.unit_id)
            payload = dict(type='chain_react', unit_id=defender.unit_id, action_code='protection')
            if form == 'explicit':
                payload['target_unit_id'] = defender.unit_id
            elif form == 'skip':
                payload = {'type': 'chain_skip'}
            rejected = None
            try:
                self.play(board, payload)
            except ActionError as exc:
                rejected = str(exc)
            branches.append(dict(form=form, rejected=rejected, mana=defender.current_mana,
                                 hp=defender.current_hp, shields=defender.total_shields()))
        atomic_json(Path('outcome.json'), dict(branches=branches))
        self.assertEqual([(b['rejected'], b['mana'], b['hp'], b['shields']) for b in branches[:2]], [
            (None, 1, 10, 1), (None, 1, 10, 1),
        ])
        self.assertEqual((branches[2]['rejected'], branches[2]['mana'], branches[2]['shields']), (None, 2, 0))
        self.assertLess(branches[2]['hp'], 10)

    def instant_skill_still_damages_a_target_other_than_robin(self):
        robin, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r202', 1), ('excel_r055', 2), ('elite_soldier', 1),
        ))
        board = self.fixture([(robin, Position(6, 6)), (enemy, Position(7, 6)),
                              (ally, Position(7, 8))], (enemy, robin, ally))
        aura = self.challenge(board, robin)
        self.assertTrue(aura.covers(board, enemy))
        ally.current_hp = ally.max_health = 10
        flash = enemy.get_skill('kanzaki_flash')
        self.assertEqual(flash.timing, 'instant')
        command = self.skill(enemy, flash.code, **ally.position.to_dict())
        original_robin_hp = robin.current_hp
        declared = board.build_queued_action(command)
        self.assertEqual(declared.target_unit_ids, [ally.unit_id])
        self.play(board, command)
        self.assertLess(ally.current_hp, 10)
        self.assertEqual((robin.current_hp, flash.cooldown_remaining), (original_robin_hp, 4))
        atomic_json(Path('outcome.json'), dict(command=command, ally_hp=ally.current_hp,
                                             robin_hp=robin.current_hp, cooldown=flash.cooldown_remaining))

    def native_protection_cancels_only_robin_in_a_legal_two_target_pierce(self):
        robin, enemy, ally = (create_hero('excel_r202', 1), create_hero('excel_r201', 2),
                             create_hero('elite_soldier', 1))
        board = self.fixture([(enemy, Position(5, 5)), (robin, Position(6, 5)), (ally, Position(7, 5))],
                             (enemy, robin, ally))
        enemy.current_mana, enemy.base_stats.attack = 1.5, 8
        robin.current_hp = robin.max_health = ally.current_hp = ally.max_health = 10
        robin.current_mana, ally.current_mana = 1, 0
        strike = self.skill(enemy, 'pierce', cells=[robin.position.to_dict(), ally.position.to_dict()])
        board.perform_action(strike)
        window = board.pending_chain
        self.assertIsNotNone(window)
        self.assertCountEqual(window.queued_action.target_unit_ids, [robin.unit_id, ally.unit_id])
        self.assertEqual(window.current_unit_id(), robin.unit_id)
        offered = {option.action_code for option in window.options_by_unit[robin.unit_id]}
        self.assertIn('protection', offered)
        self.play(board, dict(type='chain_react', unit_id=robin.unit_id, action_code='protection'))
        self.assertEqual((robin.current_hp, robin.current_mana, robin.total_shields()), (10, 0, 1))
        self.assertLess(ally.current_hp, 10)
        atomic_json(Path('outcome.json'), dict(robin_hp=10, robin_shield_remaining=1, ally_hp=ally.current_hp,
                                             incoming=window.queued_action.target_unit_ids))

    def declared_area_remains_legal_when_robin_leaves_during_the_chain(self):
        robin, enemy, ally = (create_hero('excel_r202', 1), create_hero('excel_r201', 2),
                             create_hero('elite_soldier', 1))
        board = self.fixture([(enemy, Position(5, 5)), (robin, Position(6, 5)), (ally, Position(7, 5))],
                             (enemy, robin, ally))
        enemy.current_mana, enemy.base_stats.attack = 1.5, 8
        robin.current_hp = robin.max_health = ally.current_hp = ally.max_health = 10
        robin.current_mana, ally.current_mana = 1, 0
        original, escape = robin.position, Position(6, 4)
        strike = self.skill(enemy, 'pierce', cells=[original.to_dict(), ally.position.to_dict()])
        board.perform_action(strike)
        window = board.pending_chain
        self.assertIsNotNone(window)
        self.assertEqual(window.current_unit_id(), robin.unit_id)
        self.assertCountEqual(window.queued_action.target_unit_ids, [robin.unit_id, ally.unit_id])
        board.move_unit(robin, escape, via_skill=True, forced=True, max_distance=1)
        self.assertEqual(robin.position, escape)
        self.assertIn(robin.unit_id, window.queued_action.target_unit_ids)
        self.settle(board)
        self.assertEqual((robin.current_hp, ally.current_hp), (10, 9))
        atomic_json(Path('outcome.json'), dict(original=original.to_dict(), position=escape.to_dict(),
                                             declared=window.queued_action.target_unit_ids, robin_hp=10, ally_hp=9))

    def shielding_robin_preserves_other_recipients_damage_and_effects(self):
        robin, prince, ally = (create_hero('excel_r202', 1), create_hero('excel_r099', 2),
                              create_hero('elite_soldier', 1))
        board = self.fixture([(prince, Position(5, 5)), (robin, Position(6, 5)), (ally, Position(5, 6))],
                             (prince, robin, ally))
        prince.base_stats.attack = 8
        robin.current_hp = robin.max_health = ally.current_hp = ally.max_health = 10
        robin.current_mana, ally.current_mana = 1, 0
        ritual = self.skill(prince, 'black_ritual')
        board.perform_action(ritual)
        window = board.pending_chain
        self.assertIsNotNone(window)
        self.assertCountEqual(window.queued_action.target_unit_ids, [robin.unit_id, ally.unit_id])
        self.assertEqual(window.current_unit_id(), robin.unit_id)
        self.play(board, dict(type='chain_react', unit_id=robin.unit_id, action_code='protection'))
        self.assertEqual((robin.current_hp, robin.current_mana, robin.total_shields(), ally.current_hp), (10, 0, 1, 9))
        self.assertFalse(robin.has_status('黑仪式禁疗'))
        self.assertTrue(ally.has_status('黑仪式禁疗'))
        atomic_json(Path('outcome.json'), dict(protected_hp=robin.current_hp, protected_heal_lock=False,
                                             other_hp=ally.current_hp, other_heal_lock=True))

    def standard_only_targets_robin_while_the_challenge_is_active(self):
        robin, enemy, ally = (create_hero('excel_r202', 1), create_hero('elite_soldier', 2),
                             create_hero('bard', 1))
        board = self.fixture([(enemy, Position(5, 5)), (robin, Position(6, 5)), (ally, Position(5, 6))],
                             (enemy, robin, ally))
        enemy.base_stats.attack, enemy.current_mana, enemy.cannot_move = 8, 0, True
        robin.current_hp, robin.current_mana = 2, 0
        ally.current_hp, ally.current_mana = 0.25, 0
        tempting, legal = self.attack(enemy, ally), self.attack(enemy, robin)
        self.save_board(board, enemy, '挑战生效，攻8的敌人可真实打伤罗宾，原先可击破的残血友军被禁止声明。')
        with self.assertRaises(ActionError):
            board.perform_action(tempting)
        self.play(board, legal)
        self.assertEqual((robin.current_hp, ally.current_hp), (1, 0.25))

        control = self.restore()
        source = control.get_unit(robin.unit_id)
        control.remove_field_effect(self.challenge(control, source))
        self.play(control, tempting)
        self.assertNotIn(ally.unit_id, control.units)

        trial = self.restore()
        picked, _ = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual_allowed=legal, forbidden=tempting,
                                             allowed_without_challenge=True, standard=picked))
        self.assertIn(picked['type'], {'attack', 'skill'})
        declared = trial.build_queued_action(picked).target_unit_ids
        self.assertIn(robin.unit_id, declared)
        self.play(trial, picked)
        self.assertEqual(trial.get_unit(robin.unit_id).current_hp, 1)
        remaining_ally = trial.units.get(ally.unit_id)
        if ally.unit_id not in declared:
            self.assertIsNotNone(remaining_ally)
            self.assertEqual(remaining_ally.current_hp, 0.25)
        atomic_json(Path('outcome.json'), dict(manual_allowed=legal, forbidden=tempting,
                                             allowed_without_challenge=True, standard=picked, robin_hp=1,
                                             declared=declared, ally_hp=remaining_ally.current_hp if remaining_ally else 0))
