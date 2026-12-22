"""Exercise blocked pulls, clipped breath, and a real AI mounting move."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_lava_rider import LavaRiderAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.lava_valley_rider import owned_lava_hawks
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LavaGeometry(LavaRiderAudit):
    def mounts_to_reach_the_east(self):
        enemy = create_hero('elite_soldier', 2)
        cells = [(x, y) for x in range(4, 7) for y in range(4, 7)
                 if (x, y) not in ((5, 5), (6, 5))]
        extras = [(create_hero('elite_soldier', 1), x, y) for x, y in cells]
        battle, rider = self.lava_board([(enemy, 9, 5)], extras=extras, initial_count=29,
                                        start=(6, 5), after_mount_loss=True)
        self.wait_for_recall(battle, rider)
        rider.current_mana = 0
        self.cast(battle, rider, 'lava_dragon_eagle')
        hawk = battle.mounted_unit_for(rider)
        battle.move_unit(rider, core.Position(5, 5), via_skill=True, forced=True, max_distance=1)
        self.assertIsNone(battle.mounted_unit_for(rider))
        self.save_board(battle, rider, '骑士被己方阵线围住，东侧可正式骑乘龙鹰进入攻击距离')
        manual = dict(type='move', unit_id=rider.unit_id, x=6, y=5)

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            source = board.get_unit(rider.unit_id)
            mount = board.get_unit(hawk.unit_id)
            self.assertIs(board.mounted_unit_for(source), mount)
            self.assertEqual(source.position, core.Position(6, 5))
            self.assertTrue(source.get_skill('lava_spray').can_use(board, source)[0])
            return dict(landing=source.position.to_dict(), mount=mount.unit_id)

        expected = play(battle, manual)
        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        choice, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=choice, manual_result=expected))
        self.assertEqual((choice.get('type'), choice.get('unit_id')), ('move', rider.unit_id))
        self.assertEqual(play(restored, choice), expected)

    def chain_keeps_first_recipient_when_landing_blocked(self):
        first, second, blocker = (create_hero('elite_soldier', 2) for _ in range(3))
        first.set_footprint_offsets([(0, 0), (1, 0), (0, 1), (1, 1)])
        battle, rider = self.lava_board([(first, 8, 5), (second, 10, 5), (blocker, 7, 6)])
        rider.current_mana = 1
        cells = [core.Position(x, 5).to_dict() for x in range(6, 11)]
        chain = rider.get_skill('chain_pull')
        first_hp, second_hp = first.current_hp, second.current_hp
        self.assertFalse(battle.can_place_unit(first, core.Position(6, 5), ignore=first))
        self.cast(battle, rider, 'chain_pull', cells=cells)
        self.assertEqual((first.position, second.position), (core.Position(8, 5), core.Position(10, 5)))
        self.assertEqual((first.current_hp, second.current_hp, rider.current_mana), (first_hp, second_hp, 0.5))
        battle.perform_action({'type': 'end_turn'})
        self.advance(battle, rider)
        battle.move_unit(blocker, core.Position(7, 7), via_skill=True, forced=True)
        self.assertTrue(battle.can_place_unit(first, core.Position(6, 5), ignore=first))
        self.cast(battle, rider, 'chain_pull', cells=cells)
        self.assertEqual((first.position, second.position), (core.Position(6, 5), core.Position(10, 5)))
        self.assertEqual((first.current_hp, second.current_hp, rider.current_mana), (first_hp, second_hp, 0))
        self.assertEqual(chain.uses_this_turn, 1)

    def breath_clips_to_edge_and_uses_live_attack(self):
        target = create_hero('elite_soldier', 2)
        battle, rider = self.lava_board([(target, 0, 5)])
        battle.move_unit(rider, core.Position(2, 5), via_skill=True, forced=True, max_distance=3)
        target.current_hp = target.max_health = 12
        target.base_stats.defense = 3
        far = [core.Position(x, y).to_dict() for x in (13, 14) for y in (5, 6)]
        with self.assertRaises(core.ActionError):
            self.cast(battle, rider, 'remote_dragon_breath', cells=far)
        self.assertEqual(rider.current_mana, 4)
        edge = [core.Position(0, y).to_dict() for y in (5, 6)]
        self.cast(battle, rider, 'remote_dragon_breath', cells=edge)
        self.assertEqual((target.current_hp, rider.current_mana), (11.5, 2))
        rider.add_status(StatModifierStatus('审计临时加攻', attack_delta=2), source=rider)
        self.assertEqual(rider.stat('attack'), 5)
        self.cast(battle, rider, 'remote_dragon_breath', cells=edge)
        self.assertEqual((target.current_hp, rider.current_mana), (10.5, 0))

    def song_counts_a_blocked_start(self):
        enemy = create_hero('elite_soldier', 2)
        cells = [(x, y) for x in range(4, 7) for y in range(4, 7)
                 if (x, y) not in ((5, 5), (6, 5))]
        extras = [(create_hero('elite_soldier', 1), x, y) for x, y in cells]
        battle, rider = self.lava_board([(enemy, 9, 5)], extras=extras, initial_count=29)
        old = self.summon_hawk(battle, rider, code='lava_sad_song')
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.perform_action({'type': 'end_turn'})
        self.assertIsNone(battle.pending_damage_choice)
        self.assertEqual(rider.get_status('悲歌召鹰').duration, 4)
        self.assertEqual(owned_lava_hawks(battle, rider), [battle.mounted_unit_for(rider), old])
        friend, x, y = extras[0]
        battle.move_unit(friend, core.Position(x - 1, y), via_skill=True, forced=True)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.perform_action({'type': 'end_turn'})
        self.assertIn(f'{x},{y}', battle.pending_damage_choice['options'])
        battle.perform_action(dict(type='damage_choice', unit_id=rider.unit_id, target_unit_id=f'{x},{y}'))
        self.assertEqual(len(owned_lava_hawks(battle, rider)), 3)
        self.assertEqual(rider.get_status('悲歌召鹰').duration, 3)

    def marked_targets_keep_normal_skill_defenses(self):
        shielded, immune = (create_hero('elite_soldier', 2) for _ in range(2))
        battle, rider = self.lava_board([(shielded, 8, 5), (immune, 6, 8)], initial_count=29)
        for enemy in (shielded, immune):
            enemy.current_hp = enemy.max_health = 12
        hawk = self.summon_hawk(battle, rider, code='lava_sad_song')
        battle.perform_action(dict(type='move', unit_id=rider.unit_id, x=6, y=5))
        self.settle(battle)
        self.cast(battle, rider, 'lava_spray')
        for enemy in (shielded, immune):
            battle.perform_action(self.basic(hawk, enemy))
            self.settle(battle)
            self.assertTrue(enemy.has_status('熔岩计数点'))
        shielded.shields = immune.shields = 1
        immune.magic_immunity = True
        battle.perform_action(dict(type='skill', unit_id=rider.unit_id, skill_code='lava_detonate'))
        for enemy in (shielded, immune):
            prompt = battle.pending_damage_choice
            target = next(option for option in prompt['options'] if option.startswith(enemy.unit_id + ':'))
            battle.perform_action(dict(type='damage_choice', unit_id=rider.unit_id, target_unit_id=target))
        self.settle(battle)
        self.assertEqual((shielded.current_hp, shielded.total_shields()), (12, 0))
        self.assertEqual((immune.current_hp, immune.total_shields()), (12, 1))
        self.assertFalse(any(enemy.has_status('熔岩计数点') for enemy in (shielded, immune)))
