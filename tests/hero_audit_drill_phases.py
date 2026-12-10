"""R043's real immunity interludes, bounded drill paths, and ambush settlement."""

import random
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DrillPhaseAudit(MirrorCommonAudit):
    status_name = '钢钻甲潜伏'

    def small_board(self, pieces, order, *, width=15, height=12):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=width, height=height)
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, core.Position(x, y))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        return board

    @staticmethod
    def choice(rat, option):
        return dict(type='damage_choice', unit_id=rat.unit_id, target_unit_id=option)

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def wait_for_choice(self, board):
        for _ in range(35):
            if board.pending_damage_choice is not None or board.pending_chain is None:
                return board.pending_damage_choice
            board.perform_action({'type': 'chain_skip'})
        self.fail('钻地阶段的连锁没有结算完毕。')

    def start_burrow(self, board, rat):
        mana = rat.current_mana
        action = self.skill(rat, 'drill_underground')
        self.play(board, action)
        self.assertEqual((rat.current_mana, rat.get_skill('drill_underground').uses_this_battle), (mana - 1, 1))
        self.assertTrue(rat.magic_immunity and rat.physical_immunity)
        self.assertTrue(rat.has_status(self.status_name))
        return action

    def drill_to(self, board, rat, cell, count):
        self.assertIs(board.current_turn_unit(), rat)
        start = rat.position
        board.perform_action({'type': 'end_turn'})
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_placement', rat.unit_id))
        position = f'{cell.x},{cell.y}'
        self.assertIn(position, prompt['options'])
        self.assertEqual(start.distance_to(cell), 5)
        board.perform_action(self.choice(rat, position))
        self.assertEqual(rat.position, cell)
        self.assertEqual(rat.get_status(self.status_name).turns_ended, count)

    def two_enemy_interludes_preserve_immunity_and_induced_movement_lock(self):
        rat, attacker, ally = (create_hero(hero, side) for hero, side in (
            ('excel_r043', 1), ('elite_soldier', 2), ('bard', 1),
        ))
        board = self.small_board([(rat, 2, 2), (attacker, 4, 2), (ally, 8, 3)], (rat, attacker, ally))
        attacker.base_stats.attack = 5
        rat.max_health = rat.current_hp = 8
        attacker.max_health = attacker.current_hp = 4
        action = self.start_burrow(board, rat)
        disabled_move = dict(type='move', unit_id=rat.unit_id, x=3, y=2)
        with self.assertRaises(core.ActionError):
            board.perform_action(disabled_move)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(rat, 'fly_leap', x=5, y=2))

        record = dict(burrow=action, interludes=[])
        for count, origin, gunline in ((1, core.Position(7, 2), range(5, 8)),
                                       (2, core.Position(2, 2), range(1, 4))):
            self.drill_to(board, rat, origin, count)
            self.assertIs(board.current_turn_unit(), attacker)
            magic, physical = rat.magic_immunity, rat.physical_immunity
            health = rat.current_hp
            strike = self.attack(attacker, rat)
            gun = self.skill(attacker, 'machine_gun', cells=[dict(x=x, y=2) for x in gunline])
            self.assertIn(rat.unit_id, board.build_queued_action(strike).target_unit_ids)
            self.assertIn(rat.unit_id, board.build_queued_action(gun).target_unit_ids)
            self.play(board, strike)
            after_basic = rat.current_hp
            self.play(board, gun)
            after_skill = rat.current_hp
            moved = board.move_unit(rat, core.Position(origin.x, origin.y + 1), via_skill=True,
                                     forced=True, straight_only=True, max_distance=1)
            record['interludes'].append(dict(ended_owner_turns=count, before=health, after_basic=after_basic,
                                             after_skill=after_skill, basic=strike, magic_skill=gun,
                                             magic_immunity=magic, physical_immunity=physical,
                                             induced_move_cancelled=moved.cancelled,
                                             position=rat.position.to_dict()))
            atomic_json(Path('outcome.json'), record)
            self.assertEqual((after_basic, after_skill), (health, health))
            self.assertTrue(magic and physical)
            self.assertTrue(moved.cancelled)
            self.assertEqual(rat.position, origin)
            self.assertEqual((attacker.attacks_used, attacker.get_skill('machine_gun').uses_this_turn), (1, 1))
            board.perform_action({'type': 'end_turn'})
            self.assertIs(board.current_turn_unit(), ally)
            if count == 1:
                previous_points = rat.mana_points
                self.play(board, self.skill(ally, 'chant', target_unit_id=rat.unit_id))
                self.assertEqual(rat.mana_points, previous_points + 2)
                self.assertTrue(rat.magic_immunity and rat.physical_immunity)
                record['friendly_chant'] = [previous_points, rat.mana_points]
            self.assertEqual(rat.get_status(self.status_name).turns_ended, count)
            board.perform_action({'type': 'end_turn'})

        self.assertEqual(board.pending_damage_choice['kind'], 'required_unit_selection')
        board.perform_action(self.choice(rat, attacker.unit_id))
        landing = self.wait_for_choice(board)
        self.assertEqual(landing['kind'], 'required_placement')
        self.assertIn('3,2', landing['options'])
        self.play(board, self.choice(rat, '3,2'))
        self.assertFalse(rat.has_status(self.status_name) or rat.magic_immunity or rat.physical_immunity)
        self.advance(board, attacker)
        awake_before = rat.current_hp
        self.play(board, self.attack(attacker, rat))
        awake_basic = rat.current_hp
        self.play(board, self.skill(attacker, 'machine_gun', cells=[dict(x=x, y=2) for x in (1, 2, 3)]))
        self.assertLess(awake_basic, awake_before)
        self.assertLess(rat.current_hp, awake_basic)
        record['awake'] = [awake_before, awake_basic, rat.current_hp]
        atomic_json(Path('outcome.json'), record)

    def third_turn_pierces_a_real_reaction_shield_then_only_moves_if_a_neighbor_is_open(self):
        replays = []
        for boxed_target in (False, True):
            with self.subTest(all_target_neighbors_blocked=boxed_target):
                rat, victim, ally, far = (create_hero(hero, side) for hero, side in (
                    ('excel_r043', 1), ('bard', 2), ('bard', 1), ('elite_soldier', 2),
                ))
                board = self.small_board([(rat, 2, 2), (victim, 5, 2), (ally, 3, 4), (far, 6, 4)],
                                         (rat, victim, ally))
                victim.max_health = victim.current_hp = 4
                first_landing = core.Position(7, 2)
                if boxed_target:
                    board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(victim.position))
                    first_landing = core.Position(7, 0)
                self.start_burrow(board, rat)
                for count, cell in ((1, first_landing), (2, core.Position(2, 2))):
                    self.drill_to(board, rat, cell, count)
                    board.perform_action({'type': 'end_turn'})
                    self.assertIs(board.current_turn_unit(), ally)
                    board.perform_action({'type': 'end_turn'})
                prompt = board.pending_damage_choice
                self.assertIsNotNone(prompt)
                self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_unit_selection', rat.unit_id))
                self.assertCountEqual(prompt['options'], [victim.unit_id, ally.unit_id])
                self.assertNotIn(far.unit_id, prompt['options'])
                with self.assertRaises(core.ActionError):
                    board.perform_action(self.choice(rat, far.unit_id))
                board.perform_action(self.choice(rat, victim.unit_id))
                chain = board.pending_chain
                self.assertIsNotNone(chain)
                self.assertEqual(chain.current_unit_id(), victim.unit_id)
                self.assertEqual(chain.queued_action.target_unit_ids, [victim.unit_id])
                self.assertTrue(chain.queued_action.payload['ignore_shield'])
                self.assertIn('protection', {option.action_code for option in chain.options_by_unit[victim.unit_id]})
                before = victim.current_hp, victim.current_mana, victim.total_shields()
                self.assertEqual(before[2], 0)
                protection = dict(type='chain_react', unit_id=victim.unit_id, action_code='protection')
                board.perform_action(protection)
                landing = self.wait_for_choice(board)
                options = [] if landing is None else list(landing['options'])
                atomic_json(Path('ambush-window.json'), dict(boxed_target=boxed_target, prompt=landing,
                            hp=victim.current_hp, shields=victim.total_shields(), position=rat.position.to_dict()))
                if boxed_target:
                    self.assertIsNone(landing)
                    expected_landing = core.Position(2, 2)
                else:
                    self.assertIsNotNone(landing, (rat.position, victim.current_hp, victim.total_shields()))
                    self.assertEqual((landing['kind'], landing['unit_id']), ('required_placement', rat.unit_id))
                    self.assertEqual(set(options), {f'{cell.x},{cell.y}' for cell in board.neighbors(victim.position)})
                    with self.assertRaises(core.ActionError):
                        board.perform_action(self.choice(rat, '2,2'))
                    expected_landing = core.Position(4, 2)
                    self.play(board, self.choice(rat, '4,2'))
                after = victim.current_hp, victim.current_mana, victim.total_shields()
                replays.append(dict(boxed_target=boxed_target, target=victim.unit_id, defense=protection,
                                    hp_mana_shields_before=before, hp_mana_shields_after=after,
                                    offered_landing=options, final_position=rat.position.to_dict()))
                atomic_json(Path('outcome.json'), dict(replays=replays))
                self.assertEqual(rat.position, expected_landing)
                self.assertFalse(rat.has_status(self.status_name) or rat.magic_immunity or rat.physical_immunity)
                self.assertEqual((victim.get_skill('protection').uses_this_battle, after[1], after[2]),
                                 (1, before[1] - 1, 1))
                self.assertLess(after[0], before[0])
                self.assertEqual(rat.attacks_used, 0)

    def observes_short_fallback_and_no_move_when_all_paths_are_blocked(self):
        replays = []
        for confined in (False, True):
            with self.subTest(confined=confined):
                rat, enemy = create_hero('excel_r043', 1), create_hero('bard', 2)
                board = self.small_board([(rat, 1, 2), (enemy, 6, 6)], (rat, enemy), width=7, height=7)
                available = {(1, 2), (6, 6)} if confined else {(x, 2) for x in range(1, 6)} | {(6, 6)}
                board.blocked_cells.update((x, y) for x in range(7) for y in range(7) if (x, y) not in available)
                self.start_burrow(board, rat)
                original = rat.position
                self.assertEqual(board.reachable_positions(rat, max_distance=5, exact_distance=5), [])
                board.perform_action({'type': 'end_turn'})
                prompt = board.pending_damage_choice
                if confined:
                    self.assertIsNone(prompt)
                    self.assertEqual(rat.position, original)
                    options = []
                else:
                    self.assertIsNotNone(prompt)
                    self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_placement', rat.unit_id))
                    options = list(prompt['options'])
                    self.assertCountEqual(options, ['2,2', '3,2', '4,2', '5,2'])
                    with self.assertRaises(core.ActionError):
                        board.perform_action(self.choice(rat, '6,2'))
                    board.perform_action(self.choice(rat, '3,2'))
                    self.assertEqual(rat.position, core.Position(3, 2))
                self.assertEqual(rat.get_status(self.status_name).turns_ended, 1)
                entry = dict(confined=confined, options=options, first_position=rat.position.to_dict())
                if confined:
                    board.perform_action({'type': 'end_turn'})
                    self.assertIs(board.current_turn_unit(), rat)
                    board.perform_action({'type': 'end_turn'})
                    self.assertIsNone(board.pending_damage_choice)
                    self.assertEqual(rat.get_status(self.status_name).turns_ended, 2)
                    board.perform_action({'type': 'end_turn'})
                    self.assertIs(board.current_turn_unit(), rat)
                    self.assertIsNone(board.pending_damage_choice)
                    self.assertIsNone(board.pending_chain)
                    self.assertFalse(rat.has_status(self.status_name) or rat.magic_immunity or rat.physical_immunity)
                    self.assertEqual((rat.position, rat.attacks_used, enemy.current_hp), (original, 0, enemy.max_health))
                    entry['third_turn'] = dict(assault=False, position=rat.position.to_dict())
                replays.append(entry)
                atomic_json(Path('outcome.json'), dict(replays=replays))
