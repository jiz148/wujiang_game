"""Directed 30-unit scenes for 熔岩谷的龙骑士 and his actual summons."""

import gzip
import random
import time
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.lava_valley_rider import LavaDefenseDown, LavaPoint, owned_lava_hawks
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LavaRiderAudit(GoldHornAudit):
    def lava_board(self, enemies, *, extras=(), initial_count=30, enemy_first=False,
                   after_mount_loss=False, start=(5, 5)):
        seed = self.audit_spec['seed']
        random.seed(seed)
        rider = create_hero('excel_r149', 1)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        pieces = [(rider, *start), *enemies, *extras]
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        # Count the opening hawk. Some scenarios require a dismounted rider.
        for i in range(initial_count + int(after_mount_loss) - len(battle.all_units())):
            battle.add_unit(create_hero('elite_soldier', 1 + i % 2), core.Position(1 + i % 13, 12 + i // 13))
        order = [rider.unit_id, *(enemy.unit_id for enemy, _, _ in enemies)]
        if enemy_first:
            order = [*order[1:], rider.unit_id]
        battle.configure_turn_order(order)
        battle.start_battle()
        primary, = owned_lava_hawks(battle, rider)
        self.assertIs(battle.mounted_unit_for(rider), primary)
        self.assertFalse(primary.from_sad_song)
        self.assertEqual(primary.position, rider.position)
        self.assertFalse(rider.get_skill('lava_dragon_eagle').can_use(battle, rider)[0])
        if after_mount_loss:
            primary.alive = False
            battle.cleanup_dead_units()
            self.assertIsNone(battle.mounted_unit_for(rider))
            self.assertTrue(rider.has_status('龙鹰重召冷却'))
        return battle, rider

    def cast(self, board, actor, code, **target):
        payload = dict(type='skill', unit_id=actor.unit_id, skill_code=code, **target)
        board.perform_action(payload)
        self.settle(board)
        return payload

    def compare(self, battle, rider, label, manual, use, accepted):
        self.save_board(battle, rider, label)
        expected = use(battle, manual)
        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        record = dict(manual=manual, manual_result=expected, standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertIn(chosen.get('skill_code'), accepted)
        actual = use(restored, chosen)
        record['standard_result'] = actual
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(actual, expected)

    @staticmethod
    def basic(actor, recipient):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=recipient.unit_id)

    def summon_hawk(self, battle, rider, x=6, y=5, code='lava_sad_song'):
        self.cast(battle, rider, code, x=x, y=y)
        return next(hawk for hawk in owned_lava_hawks(battle, rider) if hawk.position == core.Position(x, y))

    def wait_for_recall(self, battle, rider):
        ordinary = rider.get_skill('lava_dragon_eagle')
        for _ in range(2):
            self.assertFalse(ordinary.can_use(battle, rider)[0])
            battle.perform_action({'type': 'end_turn'})
            self.advance(battle, rider)
        self.assertTrue(ordinary.can_use(battle, rider)[0])

    def mounted_spray_and_mark_boundary(self):
        target, second_enemy = (create_hero('elite_soldier', 2) for _ in range(2))
        battle, rider = self.lava_board([(target, 8, 5), (second_enemy, 6, 4)])
        target.current_hp = target.max_health = 12
        target.base_stats.defense = 3
        second_enemy.current_hp = second_enemy.max_health = 12
        second_enemy.base_stats.defense = 4
        hawk = battle.mounted_unit_for(rider)
        self.assertTrue(rider.get_skill('lava_spray').can_use(battle, rider)[0])
        self.assertEqual((hawk.stat('attack'), hawk.stat('defense'), hawk.stat('speed'), hawk.targeting_range()), (3, 4, 4, 3))
        self.assertTrue(hawk.has_flying)
        self.assertEqual(len(battle.unit_cells(hawk)), 1)
        self.assertEqual((hawk.player_id, hawk.mount_owner_id, hawk.summoner_id), (1, rider.unit_id, rider.unit_id))
        self.assertTrue(hawk.can_take_turn_actions(battle))
        battle.perform_action(dict(type='move', unit_id=hawk.unit_id, x=6, y=5))
        self.settle(battle)
        self.assertIs(battle.mounted_unit_for(rider), hawk)
        battle.perform_action({'type': 'end_turn'})
        self.advance(battle, rider)
        self.assertTrue(hawk.can_take_turn_actions(battle))
        self.assertEqual(hawk.attack_actions_per_turn(), 1)
        target.shields = 1
        rider.current_mana = 0
        attack = self.basic(rider, second_enemy)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(attack)
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual((rider.attacks_used, second_enemy.current_hp, second_enemy.stat('defense')), (1, 11.75, 3))
        self.assertFalse(any(isinstance(status, LavaPoint) for status in second_enemy.statuses))
        atomic_json(Path('rider-trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            verified_components=['LavaBasicHit'], samples_wall_cpu_ms=[sample],
            selection='龙骑士正式普攻，目标实际失血且守由4降3，本体不会挂点',
            before=4, after=3, action=attack))
        basic = self.basic(hawk, target)
        battle.perform_action(basic)
        self.settle(battle)
        self.assertEqual((target.current_hp, target.total_shields(), target.stat('defense')), (12, 0, 3))
        self.assertFalse(any(isinstance(status, LavaPoint) for status in target.statuses))
        control = dict(type='skill', unit_id=rider.unit_id, skill_code='lava_spray')

        def play(board, selection):
            source, mount, enemy = (board.get_unit(unit.unit_id) for unit in (rider, hawk, target))
            board.perform_action(selection)
            self.settle(board)
            self.assertEqual(mount.attack_actions_per_turn(), 4)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            wall, cpu = time.perf_counter(), time.process_time()
            board.perform_action(basic)
            self.settle(board)
            sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
            self.assertEqual((enemy.current_hp, enemy.stat('defense')), (12, 2))
            self.assertEqual([(status.hawk_id, status.rider_id) for status in enemy.statuses if isinstance(status, LavaPoint)],
                             [(mount.unit_id, source.unit_id)])
            if board is battle:
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    verified_components=['lava_dragon_hawk/LavaBasicHit'], samples_wall_cpu_ms=[sample],
                    selection='已乘骑龙鹰正式普攻，敌人不失血，挂本鹰计数点并减一守',
                    before=3, after=2, action=basic))
            for _ in range(2):
                board.perform_action(basic)
                self.settle(board)
            self.assertEqual((mount.attacks_used, enemy.current_hp, enemy.stat('defense')), (4, 12, 1))
            self.assertEqual(sum(isinstance(status, LavaPoint) for status in enemy.statuses), 3)
            with self.assertRaises(core.ActionError):
                board.perform_action(basic)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertIs(board.current_turn_unit(), enemy)
            self.assertEqual(enemy.stat('defense'), 1)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertEqual(enemy.stat('defense'), 3)
            self.assertFalse(any(isinstance(status, LavaDefenseDown) for status in enemy.statuses))
            self.advance(board, source)
            self.assertEqual(mount.attack_actions_per_turn(), 1)
            self.assertTrue(source.get_skill('lava_spray').can_use(board, source)[0])
            return dict(points=3, hp=enemy.current_hp, recovered_defense=enemy.stat('defense'))

        self.compare(battle, rider, '骑乘鹰普通攻击已用并破盾，喷射可以兑现三次数、三标记', control, play, {'lava_spray'})

    def song_opens_and_spawns_for_five_turns(self):
        enemy = create_hero('elite_soldier', 2)
        battle, rider = self.lava_board([(enemy, 9, 6)])
        enemy.current_hp = enemy.max_health = 12
        rider.current_mana = 0
        code = 'lava_sad_song'
        cast = dict(type='skill', unit_id=rider.unit_id, skill_code=code, x=6, y=5)

        def play(board, action):
            actor = board.get_unit(rider.unit_id)
            board.perform_action(action)
            self.settle(board)
            song = actor.get_skill(code)
            primary, opening = owned_lava_hawks(board, actor)
            self.assertIs(board.mounted_unit_for(actor), primary)
            self.assertTrue(opening.from_sad_song)
            self.assertTrue(opening.can_take_turn_actions(board))
            self.assertEqual(song.uses_this_battle, 1)
            self.assertEqual(song.cooldown_turns, 0)
            self.assertEqual(actor.get_status('悲歌召鹰').duration, 5)
            for attempt in range(1, 7):
                board.perform_action({'type': 'end_turn'})
                self.settle(board)
                self.assertIsNot(board.current_turn_unit(), actor)
                self.assertIsNone(board.pending_damage_choice)
                self.assertEqual(len(owned_lava_hawks(board, actor)), 1 + min(attempt, 6))
                wall, cpu = time.perf_counter(), time.process_time()
                board.perform_action({'type': 'end_turn'})
                if attempt == 6:
                    break
                pending = board.pending_damage_choice
                self.assertIsNotNone(pending)
                self.assertEqual(pending['kind'], 'required_placement')
                reply = ai.choose_damage_choice_action(board)
                self.assertIn(reply['target_unit_id'], pending['options'])
                board.perform_action(reply)
                self.settle(board)
                sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
                owned = owned_lava_hawks(board, actor)
                self.assertEqual(len(owned), attempt + 2)
                self.assertTrue(owned[-1].can_take_turn_actions(board))
                self.assertEqual(owned[-1].summoner_id, actor.unit_id)
                if attempt < 5:
                    self.assertEqual(actor.get_status('悲歌召鹰').duration, 5 - attempt)
                if board is battle and attempt == 1:
                    atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                        verified_components=['LavaSadSongSpawnStatus'], samples_wall_cpu_ms=[sample],
                        selection='交班触发悲歌轮初落位选择，标准AI正式选格', before=2, after=3, action=reply))
            self.assertIsNone(board.pending_damage_choice)
            self.assertIsNone(actor.get_status('悲歌召鹰'))
            self.assertTrue(opening.alive)
            self.assertEqual(len(owned_lava_hawks(board, actor)), 7)
            self.assertFalse(song.can_use(board, actor)[0])
            return dict(hawks=7, first_survives=opening.alive)

        self.compare(battle, rider, '已乘骑、零魔、敌人在三格普攻之外，可用悲歌额外召唤六只龙鹰', cast, play, {code})

    def song_resets_at_owner_start_with_only_mounted_hawk(self):
        enemy = create_hero('elite_soldier', 2)
        battle, rider = self.lava_board([(enemy, 9, 6)], initial_count=29, after_mount_loss=True)
        opening = self.summon_hawk(battle, rider, code='lava_sad_song')
        self.assertTrue(opening.can_take_turn_actions(battle))
        battle.perform_action(dict(type='move', unit_id=rider.unit_id, x=6, y=5))
        self.settle(battle)
        self.assertIs(battle.mounted_unit_for(rider), opening)
        song = rider.get_skill('lava_sad_song')
        self.assertEqual(song.uses_this_battle, 1)
        self.assertFalse(song.can_use(battle, rider)[0])
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertEqual(song.uses_this_battle, 1)
        self.assertEqual(rider.get_status('悲歌召鹰').duration, 5)
        battle.perform_action({'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), rider)
        self.assertIsNone(battle.pending_damage_choice)
        self.assertIsNone(rider.get_status('悲歌召鹰'))
        self.assertEqual(song.uses_this_battle, 0)
        self.assertEqual(owned_lava_hawks(battle, rider), [opening])
        new = self.summon_hawk(battle, rider, x=7, code='lava_sad_song')
        self.assertIsNot(new, opening)
        self.assertEqual(rider.get_status('悲歌召鹰').duration, 5)

    def ordinary_summon_chosen_when_song_spent(self):
        enemy = create_hero('elite_soldier', 2)
        battle, rider = self.lava_board([(enemy, 11, 8)], initial_count=29, after_mount_loss=True)
        self.wait_for_recall(battle, rider)
        first = self.summon_hawk(battle, rider, code='lava_sad_song')
        rider.current_mana = 0
        request = dict(type='skill', unit_id=rider.unit_id, skill_code='lava_dragon_eagle')

        def play(board, action):
            actor = board.get_unit(rider.unit_id)
            self.assertFalse(actor.get_skill('lava_sad_song').can_use(board, actor)[0])
            self.assertIsNone(board.mounted_unit_for(actor))
            board.perform_action(action)
            self.settle(board)
            owned = owned_lava_hawks(board, actor)
            self.assertEqual(len(owned), 2)
            new = next(unit for unit in owned if unit.unit_id != first.unit_id)
            self.assertIs(board.mounted_unit_for(actor), new)
            self.assertEqual(new.position, actor.position)
            self.assertFalse(new.from_sad_song)
            self.assertFalse(new.can_take_turn_actions(board))
            self.assertEqual((new.current_mana, new.summoner_id, new.player_id), (0, actor.unit_id, actor.player_id))
            return dict(hawks=2, new_hawk_active=False)

        self.compare(battle, rider, '悲歌已施放、缺近身普攻对象、普通召鹰可增加骑乘及堆点机会',
                     request, play, {'lava_dragon_eagle'})
