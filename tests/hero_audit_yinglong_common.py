"""R161 神速、分身、震开的正式实战与动态边界。"""

import gzip
import random
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_dead_soul_common import DeadSoulCommon
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.yinglong import YinglongTwinShot
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import SynergyField
from wujiang.tools.ai_stress import atomic_json


class YinglongCommonAudit(GreatGodChoices):
    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    @staticmethod
    def skill(actor, code, **payload):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code, **payload)

    @staticmethod
    def move(actor, destination):
        return dict(type='move', unit_id=actor.unit_id, **destination.to_dict())

    @staticmethod
    def clones(battle, actor):
        return [unit for unit in battle.all_units() if unit.is_clone and unit.summoner_id == actor.unit_id]

    @staticmethod
    def restored():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    def twin_attack(self, battle, actor, enemy):
        shape = next(trait for trait in actor.traits if isinstance(trait, YinglongTwinShot))
        pair = next(first for first, area in shape.patterns(battle, actor)
                    if set(battle.unit_cells(enemy)).intersection(area))
        return dict(type='attack', unit_id=actor.unit_id, cells=[cell.to_dict() for cell in pair])

    def yinglong_shensu_choice(self):
        actor = create_hero('excel_r161', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 3, 5), (enemy, 12, 3)], (actor, enemy))
        actor.current_mana, enemy.current_hp, enemy.current_mana = 1, 0.125, 0
        self.play(battle, self.skill(actor, 'yinglong_rage'))
        DeadSoulCommon.corridors(battle, {core.Position(3, y) for y in (3, 4, 5)} |
                                  {core.Position(x, 3) for x in range(4, 13)})
        initial, landing = actor.position, core.Position(8, 3)
        control = self.skill(actor, 'shensu')
        walk = self.move(actor, landing)
        self.assertEqual((actor.normal_move_distance(), actor.targeting_range()), (4, 4))
        with self.assertRaises(core.ActionError):
            battle.perform_action(walk)

        def play(board, action):
            source, victim = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            haste = source.get_skill('shensu')
            self.play(board, action)
            self.assertEqual((source.position, source.current_mana, source.normal_move_distance(),
                              source.normal_move_actions_used, haste.uses_this_turn), (initial, 0, 7, 0, 1))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            self.assertEqual(source.current_mana, 1)
            self.play(board, walk)
            self.assertEqual((source.position, source.normal_move_distance(), source.normal_move_actions_used),
                             (landing, 4, 1))
            self.assertFalse(source.has_status('神速'))
            self.play(board, self.twin_attack(board, source, victim))
            self.assertNotIn(victim.unit_id, board.units)
            return dict(landing=source.position.to_dict(), victim=victim.unit_id, uses=haste.uses_this_turn,
                        mana_spent=1)

        self.compare(battle, actor, '曲折窄路，暴怒已开，神速增加三格可走到双向普攻击破位', control, play)
        unused = self.restored()
        self.play(unused, control)
        self.assertTrue(unused.get_unit(actor.unit_id).has_status('神速'))
        self.play(unused, {'type': 'end_turn'})
        self.assertFalse(unused.get_unit(actor.unit_id).has_status('神速'))

    def yinglong_split_choice(self):
        actor = create_hero('excel_r161', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 4, 5), (enemy, 6, 6)], (actor, enemy))
        actor.current_mana, enemy.current_mana = 1.5, 0
        actor.max_health, actor.current_hp = 2, 1.25
        enemy.max_health = enemy.current_hp = 12
        enemy.base_stats.attack = 10
        places = {core.Position(4, 5), core.Position(5, 4), core.Position(6, 5)}
        origin = core.Position(5, 5)
        DeadSoulCommon.corridors(battle, {*places, origin, enemy.position})
        self.play(battle, self.move(actor, origin))
        self.play(battle, self.twin_attack(battle, actor, enemy))
        self.assertEqual(actor.current_mana, 1.5)
        split = actor.get_skill('split')
        self.assertEqual(set(split.legal_destinations(battle, actor)), places)
        control = self.skill(actor, 'split', cells=[cell.to_dict() for cell in sorted(places, key=lambda p: (p.y, p.x))])
        for cells in (control['cells'][:2], [control['cells'][0]] * 3):
            with self.assertRaises(core.ActionError):
                battle.perform_action(control | {'cells': cells})
        self.assertEqual((actor.current_mana, split.uses_this_turn), (1.5, 0))

        def play(board, action):
            source, attacker = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            self.play(board, action)
            copies = self.clones(board, source)
            self.assertEqual(len(copies), 3)
            self.assertEqual({source.position, *[copy.position for copy in copies]}, places | {origin})
            self.assertEqual((source.current_mana, source.turn_ready,
                              source.get_skill('split').uses_this_turn), (0, False, 1))
            self.assertTrue(all(copy.position is not None and not copy.turn_ready for copy in copies))
            self.assertTrue(all(copy.cannot_attack and copy.cannot_use_skills and not copy.action_skills() for copy in copies))
            self.assertTrue(all(copy.current_hp == source.current_hp for copy in copies))

            self.advance(board, attacker)
            victim = next(copy for copy in copies if board.distance_between_units(attacker, copy) <= 1)
            occupied_before = victim.position
            self.play(board, dict(type='attack', unit_id=attacker.unit_id, target_unit_id=victim.unit_id))
            self.assertNotIn(victim.unit_id, board.units)
            self.assertEqual(source.current_hp, 1.25)
            surviving = self.clones(board, source)
            self.assertEqual(len(surviving), 2)
            self.advance(board, source)
            clone = next(copy for copy in surviving if occupied_before in board.reachable_positions(
                copy, max_distance=copy.normal_move_distance(), use_movement_cost=True))
            self.assertTrue(clone.can_take_turn_actions(board))
            self.play(board, self.move(clone, occupied_before))
            self.assertEqual((clone.position, clone.normal_move_actions_used), (occupied_before, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(clone, 'shensu'))
            with self.assertRaises(core.ActionError):
                board.perform_action(dict(type='attack', unit_id=clone.unit_id, target_unit_id=attacker.unit_id))
            return dict(summoned=3, mana_spent=1.5, source_was_done=True,
                        damaged_clone_destroyed=True, other_clones_survived=2, later_clone_move=True)

        self.compare(battle, actor, '走完并实打后无其他进攻额度，旁有近敌威胁，三格可召分身', control, play)

    def yinglong_knockback_choice(self):
        actor = create_hero('excel_r161', 1)
        attacker, pushed, blocked, obstacle = [create_hero('bard', 2) for _ in range(4)]
        battle = self.make_board([(actor, 5, 5), (attacker, 6, 5), (pushed, 5, 4),
                                  (blocked, 5, 6), (obstacle, 5, 7)], (attacker, actor))
        actor.current_hp, actor.current_mana = 0.25, 2
        attacker.base_stats.attack = 10
        attacker.magic_immunity = True
        attack = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=actor.unit_id)
        battle.perform_action(attack)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.assertIn('knockback', {option['action_code'] for option in battle.reaction_snapshot_for(actor)['actions']})
        self.save_board(battle, actor, '邻近致命普攻，震开加盾并推邻敌，来袭者魔免不被推开')
        skipped = self.restored()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)

        def settle_reaction(board, action):
            source = board.get_unit(actor.unit_id)
            self.assertEqual(action['action_code'], 'knockback')
            self.assertEqual(source.get_skill('knockback').chain_speed, 2)
            self.play(board, action)
            self.assertEqual((source.position, source.current_hp, source.current_mana, source.total_shields()),
                             (core.Position(5, 5), 0.25, 1, 0))
            self.assertEqual(source.get_skill('knockback').uses_this_battle, 1)
            self.assertEqual(board.get_unit(attacker.unit_id).position, core.Position(6, 5))
            self.assertEqual(board.get_unit(pushed.unit_id).position, core.Position(5, 3))
            self.assertEqual(board.get_unit(blocked.unit_id).position, core.Position(5, 6))
            self.assertEqual(board.get_unit(obstacle.unit_id).position, core.Position(5, 7))
            return dict(hp=source.current_hp, mana=source.current_mana, shields=source.total_shields(),
                        pushed=board.get_unit(pushed.unit_id).position.to_dict(), blocked=True,
                        attacker_was_immune=True)

        manual = dict(type='chain_react', unit_id=actor.unit_id, action_code='knockback')
        record = dict(attack=attack, manual=manual, manual_result=settle_reaction(battle, manual))
        restored = self.restored()
        reacter = restored.get_unit(actor.unit_id)
        actions = restored.reaction_snapshot_for(reacter)['actions']
        start_wall, start_cpu = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(restored, reacter, actions, 'standard')
        sample = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        record['standard_choice'] = choice
        atomic_json(Path('outcome.json'), record)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    verified_components=['knockback'], seed=self.audit_spec['seed'],
                    selection='标准AI从正式攻击连锁窗口选择震开', samples_wall_cpu_ms=[sample],
                    candidates=len(actions), choice=choice))
        self.assertIsNotNone(choice)
        record['standard_result'] = settle_reaction(restored, choice)
        self.assertEqual(record['manual_result'], record['standard_result'])
        atomic_json(Path('outcome.json'), record)

    def yinglong_clone_bond_boundary(self):
        actor = create_hero('excel_r161', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 10, 5)], (actor, enemy))
        bond = SynergyField({1: [{'category': 'role', 'name': '弓箭', 'tier': 1},
                                 {'category': 'role', 'name': '剑士', 'tier': 1}]})
        battle.add_field_effect(bond)
        bond.apply_initial(battle)
        self.assertEqual((actor.base_stats.attack_range, actor.targeting_range()), (4, 5))
        self.assertIn('chess_synergy_pierce', actor.skill_map())
        self.assertEqual(enemy.targeting_range(), 4)
        self.save_board(battle, actor, '弓箭与剑士羁绊已激活，对比分身基础范、实际范及动态剑士技能')
        control = self.skill(actor, 'split', cells=[dict(x=4, y=5), dict(x=5, y=4), dict(x=6, y=5)])
        self.play(battle, control)
        copies = self.clones(battle, actor)
        self.assertEqual(len(copies), 3)
        observed = [dict(unit=copy.unit_id, base_range=copy.base_stats.attack_range,
                         actual_range=copy.targeting_range(), skills=list(copy.skill_map())) for copy in copies]
        atomic_json(Path('outcome.json'), dict(archer_tier=1, actor_base_range=actor.base_stats.attack_range,
                    actor_actual_range=actor.targeting_range(), copies=observed, skill_inherited=False))
        self.assertTrue(all(not copy.skills and 'chess_synergy_pierce' not in copy.skill_map() for copy in copies))
        self.assertEqual([copy.targeting_range() for copy in copies], [actor.targeting_range()] * 3)

    def yinglong_clone_cannot_swap_after_free_breath(self):
        actor = create_hero('excel_r161', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 8, 5)], (actor, enemy))
        enemy.max_health = enemy.current_hp = 5
        origin, mana = actor.position, actor.current_mana
        breath = self.skill(actor, 'remote_dragon_breath',
                            cells=[dict(x=x, y=y) for x in (7, 8) for y in (5, 6)])
        self.play(battle, breath)
        self.assertEqual((actor.position, actor.current_mana), (origin, mana))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.move(actor, core.Position(5, 4)))
        random.seed(1)
        self.save_board(battle, actor, '免费龙息已锁本轮位移，固定随机种子选择通用分身交换')
        split = self.skill(actor, 'split', cells=[dict(x=4, y=5), dict(x=5, y=4), dict(x=6, y=5)])
        try:
            self.play(battle, split)
        except core.ActionError as error:
            self.assertEqual(actor.current_mana, mana)
            self.assertFalse(self.clones(battle, actor))
            atomic_json(Path('outcome.json'), dict(action=split, rejected=str(error),
                        actor_at=actor.position.to_dict(), original=origin.to_dict()))
        else:
            copies = self.clones(battle, actor)
            self.assertEqual((len(copies), actor.current_mana), (3, mana - 1.5))
            atomic_json(Path('outcome.json'), dict(action=split, seed=1,
                        actor_at=actor.position.to_dict(), original=origin.to_dict(),
                        clone_positions=[copy.position.to_dict() for copy in copies]))
        self.assertEqual(actor.position, origin, '免费龙息已锁应龙本轮位移，额外随机换位也不能改变本体占格')
