"""Pair R149's inherited skills with actual outcomes and standard choices."""

import gzip
import time
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_lava_rider import LavaRiderAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LavaSharedAudit(LavaRiderAudit):
    def breath_two_casts(self):
        enemies = [create_hero('elite_soldier', 2) for _ in range(4)]
        placements = zip(enemies, ((9, 5), (9, 6), (1, 5), (1, 6)))
        battle, rider = self.lava_board([(unit, *position) for unit, position in placements])
        for enemy in enemies:
            enemy.current_hp = 0.25
            enemy.base_stats.defense = 1
        code = 'remote_dragon_breath'
        self.assertEqual(rider.current_mana, 4)

        def breath(x):
            return dict(type='skill', unit_id=rider.unit_id, skill_code=code,
                        cells=[core.Position(cell, y).to_dict() for cell in (x, x + 1) for y in (5, 6)])

        def play(board, action):
            actor = board.get_unit(rider.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((actor.current_mana, actor.get_skill(code).uses_this_turn), (2, 1))
            first = [enemy for enemy in enemies if enemy.unit_id not in board.units]
            self.assertIn(first, [enemies[:2], enemies[2:]])
            other = breath(1 if first == enemies[:2] else 8)
            board.perform_action(other)
            self.settle(board)
            self.assertTrue(all(enemy.unit_id not in board.units for enemy in enemies))
            skill = actor.get_skill(code)
            self.assertEqual((actor.current_mana, skill.uses_this_turn, skill.cooldown_turns), (0, 2, 0))
            actor.current_mana = 2
            with self.assertRaises(core.ActionError):
                board.perform_action(other)
            self.assertEqual(actor.current_mana, 2)
            return dict(defeated=4, casts=2)

        self.compare(battle, rider, '东、西两组残血超普攻范围，但两块合法远程2×2各击破两人', breath(8), play, {code})

    def chain_extended_into_basic_attack(self):
        near, far = (create_hero('elite_soldier', 2) for _ in range(2))
        battle, rider = self.lava_board([(near, 10, 5), (far, 11, 5)], initial_count=29)
        self.summon_hawk(battle, rider, x=4, y=4, code='lava_sad_song')
        self.assertFalse(rider.get_skill('lava_dragon_eagle').can_use(battle, rider)[0])
        near.current_hp = 0.25
        near.base_stats.defense = 1
        rider.current_mana = 0.5
        code = 'chain_pull'
        control = dict(type='skill', unit_id=rider.unit_id, skill_code=code,
                       cells=[core.Position(x, 5).to_dict() for x in range(6, 11)])
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.basic(rider, near))

        def play(board, selection):
            source, enemy, outside = (board.get_unit(unit.unit_id) for unit in (rider, near, far))
            board.perform_action(selection)
            self.settle(board)
            self.assertEqual(enemy.position, core.Position(6, 5))
            self.assertEqual(outside.position, core.Position(11, 5))
            self.assertEqual(enemy.current_hp, 0.25)
            self.assertEqual((source.current_mana, source.get_skill(code).uses_this_turn), (0, 1))
            source.current_mana = 0.5
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            board.perform_action(self.basic(source, enemy))
            self.settle(board)
            self.assertNotIn(enemy.unit_id, board.units)
            return dict(defeated=enemy.unit_id, move=outside.position.to_dict())

        self.compare(battle, rider, '鹰已在后方，残血敌方在直线第5格，锁链可拉近后普攻击破',
                     control, play, {code})

    def protection_against_genuine_attacks(self):
        first, second = (create_hero('elite_soldier', 2) for _ in range(2))
        battle, rider = self.lava_board([(first, 5, 4), (second, 6, 5)], enemy_first=True,
                                        after_mount_loss=True)
        for attacker in (first, second):
            attacker.base_stats.attack = 7
        rider.current_hp = 0.25
        rider.current_mana = 2
        attack = self.basic(first, rider)
        battle.perform_action(attack)
        self.assertEqual(battle.pending_chain.current_unit_id(), rider.unit_id)
        self.save_board(battle, rider, '致命普攻，手动或完整标准AI可保护自身，实耗一魔')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertNotIn(rider.unit_id, skipped.units)
        control = dict(type='chain_react', unit_id=rider.unit_id, action_code='protection')

        def play(board, reaction):
            actor = board.get_unit(rider.unit_id)
            skill = actor.get_skill('protection')
            queued = board.pending_chain.queued_action
            self.assertEqual(skill.chain_speed, 2)
            board.perform_action(reaction)
            self.settle(board)
            self.assertEqual((actor.current_hp, actor.current_mana, actor.total_shields()), (0.25, 1, 1))
            self.assertFalse(skill.can_react_to(board, actor, queued)[0])
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertEqual(actor.total_shields(), 0)
            board.perform_action(self.basic(board.get_unit(second.unit_id), actor))
            self.assertTrue(skill.can_react_to(board, actor, board.pending_chain.queued_action)[0])
            board.perform_action(control)
            self.settle(board)
            self.assertEqual((actor.current_hp, actor.current_mana), (0.25, 0))
            return dict(hp=actor.current_hp, mana=actor.current_mana)

        manual = play(battle, control)
        restored = CatChoiceAudit.restore(raw)
        actor = restored.get_unit(rider.unit_id)
        choice = ai.choose_chain_reaction(restored, actor, restored.reaction_snapshot_for(actor)['actions'], 'standard')
        self.assertEqual(choice.get('action_code'), 'protection')
        result = play(restored, choice)
        self.assertEqual(result, manual)
        atomic_json(Path('outcome.json'), dict(manual=control, standard_choice=choice, actual=result))

    def flown_then_mounted(self):
        enemy = create_hero('elite_soldier', 2)
        battle, rider = self.lava_board([(enemy, 10, 5)], initial_count=29)
        hawk = self.summon_hawk(battle, rider, x=4, y=5, code='lava_sad_song')
        flight = dict(type='move', unit_id=hawk.unit_id, x=6, y=5)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(flight)
        self.settle(battle)
        self.assertEqual(hawk.position, core.Position(6, 5))
        self.assertTrue(hawk.has_flying)
        self.assertEqual(hawk.normal_move_steps_used, 2)
        mount = dict(type='move', unit_id=rider.unit_id, x=6, y=5)
        battle.perform_action(mount)
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertIs(battle.mounted_unit_for(rider), hawk)
        self.assertEqual(rider.position, hawk.position)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            verified_components=['lava_dragon_hawk/FlyingTrait', 'lava_dragon_hawk/LavaHawkRideable'],
            samples_wall_cpu_ms=[sample], selection='龙鹰正式飞行后，召唤者正式移动合格进入骑乘',
            flight=flight, action=mount))
