"""R200 mounted settlement and repeatable backend coin witnesses."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.base import _unit_counter
from wujiang.tactical.heroes.proud_knight import HolyWarhorse, SteelHorse
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ProudKnightMountCoinAudit(MirrorCommonAudit):
    def fixture(self, *, measure_entry=False):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        knight, enemy = create_hero('excel_r200', 1), create_hero('elite_soldier', 2)
        board.add_unit(enemy, Position(8, 6))
        for index in range(27):
            reserve = create_hero('elite_soldier', 1 + (index % 2))
            board.add_unit(reserve, Position(1 + index % 13, 12 + index // 13))
        start = Position(7, 6)
        wall, cpu = perf_counter(), process_time()
        board.add_unit(knight, start)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        board.configure_turn_order([knight.unit_id, enemy.unit_id])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), knight)
        self.assertEqual(len(board.units), 30)
        if measure_entry:
            atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.units),
                        seed=seed, samples_wall_cpu_ms=[elapsed], verified_components=['SteelHorseStart'],
                        choice=start.to_dict(), selection='正式加入战场时创建钢铁马并实际开场骑乘'))
        return board, knight, enemy

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id, **target.position.to_dict())

    def opening_steel_horse_displays_zeroes_and_rider_retains_attack(self):
        board, knight, enemy = self.fixture(measure_entry=True)
        horse = board.mounted_unit_for(knight)
        self.assertIsInstance(horse, SteelHorse)
        self.assertIs(board.rider_for(horse), knight)
        self.assertEqual((horse.summoner_id, horse.mount_owner_id, horse.player_id),
                         (knight.unit_id, knight.unit_id, knight.player_id))
        self.assertCountEqual(board.unit_cells(horse), (Position(7, 6), Position(7, 7)))
        self.assertEqual(board.unit_turn_slot_id(horse), knight.unit_id)
        names = ('attack', 'defense', 'speed', 'attack_range', 'mana')
        self.assertEqual(tuple(horse.stat(name) for name in names), (0, 5, 4, 0, 0))
        shown = horse.to_public_dict(board)
        self.assertEqual(tuple(shown['base_stats'][name] for name in names), (0, 5, 4, 0, 0))
        self.assertEqual(tuple(shown['stats'][name] for name in names), (0, 5, 4, 0, 0))
        self.assertEqual(horse.targeting_range(), 0)
        with self.assertRaises(ActionError):
            board.perform_action(self.attack(horse, enemy))
        self.assertEqual((knight.stat('attack'), knight.targeting_range()), (4, 1))
        enemy.current_hp = enemy.max_health = 10
        hp_before = enemy.current_hp
        self.play(board, self.attack(knight, enemy))
        self.assertLess(enemy.current_hp, hp_before)
        enemy_after_attack = enemy.current_hp
        self.assertIs(board.mounted_unit_for(knight), horse)
        self.play(board, dict(type='move', unit_id=horse.unit_id, x=6, y=6))
        self.assertEqual((horse.position, knight.position, knight.normal_move_actions_used),
                         (Position(6, 6), Position(6, 6), 0))
        self.assertIs(board.mounted_unit_for(knight), horse)
        self.play(board, dict(type='move', unit_id=knight.unit_id, x=5, y=6))
        self.assertEqual((knight.position, horse.position, knight.normal_move_actions_used),
                         (Position(5, 6), Position(6, 6), 1))
        self.assertIsNone(board.mounted_unit_for(knight))
        atomic_json(Path('outcome.json'), dict(horse=shown['stats'], knight_attack=4, knight_range=1,
                                             enemy_before=hp_before, enemy_after=enemy_after_attack,
                                             rider_after_dismount=knight.position.to_dict(),
                                             horse_after_moving=horse.position.to_dict()))

    def steel_horse_receives_real_protection_and_requires_one_own_turn_after_defeat(self):
        board, knight, enemy = self.fixture()
        original = board.mounted_unit_for(knight)
        cast = self.skill(knight, 'proud_steel_horse')
        with self.assertRaises(ActionError):
            board.perform_action(cast)
        self.advance(board, enemy)
        enemy.base_stats.attack = 12
        knight.current_mana = 1
        original.current_hp = 0.25
        knight_hp = knight.current_hp
        hit = self.attack(enemy, knight)
        board.perform_action(hit)
        self.assertEqual(board.pending_chain.current_unit_id(), knight.unit_id)
        self.assertIs(board.reaction_proxy_target(knight, board.pending_chain.queued_action), original)
        self.play(board, dict(type='chain_react', unit_id=knight.unit_id, action_code='protection'))
        self.assertEqual((knight.current_mana, knight.current_hp, knight.total_shields()), (0, knight_hp, 0))
        self.assertEqual((original.current_hp, original.total_shields()), (0.25, 1))
        self.advance(board, knight)
        self.assertEqual(original.total_shields(), 0)
        self.advance(board, enemy)
        self.play(board, hit)
        self.assertNotIn(original.unit_id, board.units)
        self.assertFalse(original.alive)
        self.assertIsNone(board.mounted_unit_for(knight))
        self.assertEqual(knight.current_hp, knight_hp)

        self.advance(board, knight)
        with self.assertRaises(ActionError):
            board.perform_action(cast)
        self.assertIsNone(board.mounted_unit_for(knight))
        blocked_turn = board.turn_number
        self.advance(board, knight)
        lower = knight.position.offset(0, 1)
        self.assertIsNone(board.unit_at(lower))
        board.blocked_cells.add((lower.x, lower.y))
        with self.assertRaises(ActionError):
            board.perform_action(cast)
        board.blocked_cells.remove((lower.x, lower.y))
        counter = _unit_counter.peek()
        self.assertTrue(knight.get_skill('proud_steel_horse').can_use(board, knight, cast)[0])
        self.assertEqual(_unit_counter.peek(), counter)
        self.play(board, cast)
        replacement = board.mounted_unit_for(knight)
        self.assertIsInstance(replacement, SteelHorse)
        self.assertIsNot(replacement, original)
        self.assertEqual(replacement.summoner_id, knight.unit_id)
        self.assertCountEqual(board.unit_cells(replacement), (knight.position, lower))
        atomic_json(Path('outcome.json'), dict(original=original.unit_id, replacement=replacement.unit_id,
                                             rider_hp=knight.current_hp, cooldown_turn=blocked_turn,
                                             recalled_turn=board.turn_number, shield_witness=1))

    @staticmethod
    def holy_children(board, knight):
        return [unit for unit in board.units.values()
                if isinstance(unit, HolyWarhorse) and unit.summoner_id == knight.unit_id]

    def holy_coin(self, board, knight, *, seed, stat, first, draws):
        skill = knight.get_skill('proud_holy_warhorse')
        before_logs = len(board.logs)
        payload = self.skill(knight, skill.code, choice_code=stat, cells=[first.to_dict()])
        reference = random.Random(seed)
        expected_coins = [reference.random() < 0.5 for _ in range(draws)]
        random.seed(seed)
        self.play(board, payload)
        self.assertEqual(random.getstate(), reference.getstate())
        return expected_coins, board.logs[before_logs:], payload

    def public_first_tail_pays_once_and_next_turn_two_heads_stop_at_tail(self):
        board, knight, _ = self.fixture()
        self.assertFalse(self.holy_children(board, knight))
        skill = knight.get_skill('proud_holy_warhorse')
        first = Position(7, 5)
        self.assertIn(first, skill.positions(board, knight))
        knight.current_mana = knight.max_mana()
        coins0, logs0, cast0 = self.holy_coin(board, knight, seed=0, stat='mana', first=first, draws=1)
        self.assertEqual(coins0, [False])
        self.assertTrue(any('神圣战骑' in line and '反面' in line for line in logs0))
        self.assertEqual((knight.current_mana, knight.max_mana(), skill.uses_this_turn), (4, 4, 1))
        self.assertFalse(self.holy_children(board, knight))
        with self.assertRaises(ActionError):
            board.perform_action(cast0)
        self.advance(board, knight)
        self.assertEqual(knight.max_mana(), 4)

        self.assertGreater(len(skill.positions(board, knight)), 2)
        coins7, logs7, _ = self.holy_coin(board, knight, seed=7, stat='attack', first=first, draws=3)
        self.assertEqual(coins7, [True, True, False])
        self.assertEqual(sum('神圣战骑正面' in line and '召唤一只' in line for line in logs7), 2)
        self.assertTrue(any('神圣战骑' in line and '反面' in line for line in logs7))
        children = self.holy_children(board, knight)
        self.assertEqual(len(children), 2)
        self.assertEqual(len({child.position for child in children}), 2)
        self.assertIn(first, {child.position for child in children})
        self.assertEqual(knight.stat('attack'), 3)
        for child in children:
            self.assertEqual((child.player_id, child.ridden_by_unit_id,
                              child.stat('attack'), child.stat('defense'), child.stat('speed'),
                              child.targeting_range(), len(board.unit_cells(child))),
                             (knight.player_id, None, 4, 4, 5, 1, 1))
        atomic_json(Path('outcome.json'), dict(tail_coins=coins0, more_coins=coins7, tail_logs=logs0,
                                             more_logs=logs7, cells=[child.position.to_dict() for child in children]))

    def each_sacrifice_only_changes_its_selected_stat(self):
        names = ('attack', 'defense', 'speed', 'attack_range', 'mana')
        first = Position(7, 5)
        for selected in names:
            with self.subTest(stat=selected):
                board, knight, _ = self.fixture()
                knight.base_stats.attack_range = 2
                knight.current_mana = 2
                skill = knight.get_skill('proud_holy_warhorse')
                self.assertCountEqual(skill.choices(knight), names)
                payload = self.skill(knight, skill.code, choice_code=selected, cells=[first.to_dict()])
                saved_id = _unit_counter.peek()
                self.assertTrue(skill.can_use(board, knight, payload)[0])
                self.assertIn(first.to_dict(), skill.preview(board, knight)['cells'])
                self.assertEqual(_unit_counter.peek(), saved_id)
                original = {name: knight.stat(name) for name in names}
                expected = original | {selected: original[selected] - 1}
                coins, _, _ = self.holy_coin(board, knight, seed=0, stat=selected, first=first, draws=1)
                self.assertEqual(coins, [False])
                self.assertEqual({name: knight.stat(name) for name in names}, expected)
                self.assertEqual(knight.current_mana, 2)
                self.assertFalse(self.holy_children(board, knight))
                self.advance(board, knight)
                self.assertEqual({name: knight.stat(name) for name in names}, expected)
                if selected == 'attack_range':
                    self.assertNotIn(selected, skill.choices(knight))

    def observe_full_board_stops_after_first_unplaceable_head(self):
        board, knight, _ = self.fixture()
        skill = knight.get_skill('proud_holy_warhorse')
        first, second = Position(7, 5), Position(6, 6)
        for cell in skill.positions(board, knight):
            if cell not in {first, second}:
                board.blocked_cells.add((cell.x, cell.y))
        self.assertCountEqual(skill.positions(board, knight), (first, second))
        coins, logs, _ = self.holy_coin(board, knight, seed=4, stat='attack', first=first, draws=3)
        self.assertEqual(coins, [True, True, True])
        self.assertTrue(any('神圣战骑正面' in line and '没有可召唤空格' in line for line in logs))
        self.assertTrue(any('神圣战骑投币结束' in line for line in logs))
        self.assertFalse(skill.positions(board, knight))
        children = self.holy_children(board, knight)
        self.assertCountEqual([child.position for child in children], [first, second])
        self.assertEqual((knight.stat('attack'), skill.uses_this_turn), (3, 1))
        atomic_json(Path('outcome.json'), dict(seed=4, coins=coins, public_logs=logs,
                                             summoned=[child.position.to_dict() for child in children]))
