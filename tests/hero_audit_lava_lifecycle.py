"""Exercise selected-point and debuff lifetimes with real turn progression."""

import gzip
import time
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_lava_detonation import LavaDetonationAudit
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.lava_valley_rider import owned_lava_hawks, owned_lava_points
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LavaLifecycles(LavaDetonationAudit):
    def hawk_chooses_a_mark_instead_of_a_shield(self):
        open_enemy, shielded = (create_hero('elite_soldier', 2) for _ in range(2))
        battle, rider = self.lava_board([(open_enemy, 9, 5), (shielded, 6, 8)], initial_count=29)
        rider.current_mana = 0
        for enemy in (open_enemy, shielded):
            enemy.current_hp = enemy.max_health = 12
            enemy.base_stats.defense = 2
        shielded.shields = 1
        hawk = self.summon_hawk(battle, rider, code='lava_sad_song')
        self.save_board(battle, rider, '悲歌首鹰可当轮普攻，裸敌和有盾敌都在龙鹰范3')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        control = self.basic(hawk, open_enemy)

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            owner = board.get_unit(rider.unit_id)
            target = board.get_unit(open_enemy.unit_id)
            self.assertEqual((target.current_hp, target.stat('defense')), (12, 1))
            self.assertEqual([(unit.unit_id, point.hawk_id) for unit, point in owned_lava_points(board, owner)],
                             [(open_enemy.unit_id, hawk.unit_id)])
            self.assertEqual(board.get_unit(shielded.unit_id).total_shields(), 1)
            return dict(hp=target.current_hp, defense=target.stat('defense'))

        manual = play(battle, control)
        restored = CatChoiceAudit.restore(raw)
        choice, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=control, manual_result=manual, standard_choice=choice))
        self.assertEqual((choice.get('type'), choice.get('unit_id'), choice.get('target_unit_id')),
                         ('attack', hawk.unit_id, open_enemy.unit_id))
        result = play(restored, choice)
        self.assertEqual(result, manual)
        atomic_json(Path('outcome.json'), dict(manual=control, standard_choice=choice, actual=result))

    def rider_hit_lasts_through_other_enemy_turn(self):
        early, target = (create_hero('elite_soldier', 2) for _ in range(2))
        battle, rider = self.lava_board([(early, 8, 8), (target, 7, 5)])
        target.current_hp = target.max_health = 12
        target.base_stats.defense = 4
        attack = self.basic(rider, target)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(attack)
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual((target.current_hp, target.stat('defense')), (11.75, 3))
        self.assertFalse(owned_lava_points(battle, rider))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), early)
        self.assertEqual(target.stat('defense'), 3)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), target)
        self.assertEqual(target.stat('defense'), 3)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertEqual(target.stat('defense'), 4)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            verified_components=['LavaBasicHit'], samples_wall_cpu_ms=[sample],
            selection='龙骑士正式普攻使目标守减一，经过另一敌将轮保持，目标本人轮末恢复',
            before=4, after=3, action=attack))

    def detonation_preserves_unselected_point_after_source_destruction(self):
        enemy = create_hero('elite_soldier', 2)
        battle, rider = self.lava_board([(enemy, 8, 5)], initial_count=29)
        enemy.current_hp = enemy.max_health = 16
        enemy.base_stats.attack = 10
        enemy.base_stats.defense = 4
        old = self.summon_hawk(battle, rider, code='lava_sad_song')
        old.current_hp = 0.25
        battle.perform_action(self.basic(old, enemy))
        self.settle(battle)
        old.add_status(StatModifierStatus('来源死亡前临时加攻', attack_delta=4), source=old)
        self.assertEqual(old.stat('attack'), 7)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.perform_action(self.basic(enemy, old))
        self.settle(battle)
        self.assertFalse(old.alive)
        self.assertEqual([(point.hawk_id, point.attack_at_placement) for _, point in owned_lava_points(battle, rider)],
                         [(old.unit_id, 3)])
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), rider)
        self.assertEqual(owned_lava_hawks(battle, rider), [battle.mounted_unit_for(rider)])
        self.assertFalse(rider.has_status('龙鹰重召冷却'))
        new = self.summon_hawk(battle, rider, code='lava_sad_song')
        new.add_status(StatModifierStatus('新龙鹰临时加攻', attack_delta=2), source=new)
        battle.perform_action(self.basic(new, enemy))
        self.settle(battle)
        self.assertEqual([point.hawk_id for _, point in owned_lava_points(battle, rider)], [old.unit_id, new.unit_id])
        blast = dict(type='skill', unit_id=rider.unit_id, skill_code='lava_detonate')
        guard = enemy.stat('defense')
        battle.perform_action(blast)
        self.choose(battle, rider, f'{enemy.unit_id}:0')
        self.assertIn('done', battle.pending_damage_choice['options'])
        self.choose(battle, rider, 'done')
        self.settle(battle)
        after_old = 16 - battle.damage_rule.calculate_damage(3, guard)
        self.assertEqual(enemy.current_hp, after_old)
        self.assertEqual([point.hawk_id for _, point in owned_lava_points(battle, rider)], [new.unit_id])
        battle.perform_action(blast)
        self.choose(battle, rider, f'{enemy.unit_id}:0')
        self.settle(battle)
        self.assertEqual(enemy.current_hp, after_old - battle.damage_rule.calculate_damage(5, guard))
        self.assertFalse(owned_lava_points(battle, rider))
