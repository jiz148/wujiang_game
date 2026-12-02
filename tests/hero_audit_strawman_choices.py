"""R189 formal Corn Bomb and Harvest comparisons for the single-hero audit."""
from pathlib import Path
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class StrawmanCornHarvestAudit(MirrorCommonAudit):
    corn = 'corn_bomb'
    harvest = 'harvest_autumn'
    lock_name = '玉米炸弹禁移'

    @staticmethod
    def hit(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def stats(actor):
        return actor.stat('attack'), actor.stat('speed'), actor.targeting_range()

    @staticmethod
    def standard(world):
        return ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), 'standard')[0]

    def corn_rectangle(self, actor, xs, ys):
        return self.skill(actor, self.corn, cells=[dict(x=x,y=y) for x in xs for y in ys])

    def durations(self, *units):
        records = [unit.get_status(self.lock_name) for unit in units]
        return [status.duration if status else None for status in records]

    def standard_corn_locks_both_mobile_enemies_before_their_real_actions(self):
        actor, front, second, decoy, ally = (create_hero(code, side) for code, side in (
            ('excel_r189', 1), ('excel_r034', 2), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.make_board([(actor, 5, 5), (front, 8, 5), (second, 8, 6), (decoy, 2, 5), (ally, 2, 6)],
                                (actor, front, second, decoy, ally))
        actor.current_mana, actor.cannot_move = 0, True
        front.current_mana = 0
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.get_skill(self.harvest).uses_this_battle = 1
        good = self.corn_rectangle(actor, (7,8), (5,6))
        self.assertEqual(len(board.all_units()), 30)
        self.save_board(board, actor, '东侧两敌可被真封普通移动，西侧至多一敌且有邻友。30单位同盘手动和完整标准对照。')
        outcomes = {}
        for mode in ('manual','standard'):
            world = self.restore()
            owner, first, other, foil, friend = (world.get_unit(unit.unit_id) for unit in (actor, front, second, decoy, ally))
            rng = world.chess_rng.getstate()
            action = good if mode == 'manual' else self.standard(world)
            outcomes[mode] = dict(first=action)
            atomic_json(Path('outcome.json'), outcomes)
            self.assertEqual(world.chess_rng.getstate(), rng)
            self.assertEqual((action or {}).get('skill_code'), self.corn)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, other.unit_id])
            with patch('wujiang.tactical.prediction.random.randint', return_value=6) as dice:
                self.play(world, action)
            self.assertEqual((dice.call_count, dice.call_args.args, sum('【玉米炸弹】公开掷得6' in line for line in world.logs)), (1,(1,6),1))
            self.assertEqual(self.durations(first, other, foil, friend), [12,12,None,None])
            self.advance(world, first)
            with self.assertRaises(core.ActionError):
                world.perform_action(dict(type='move', unit_id=first.unit_id, x=9, y=5))
            outcomes[mode]['duration'] = self.durations(first, other, foil, friend)
            atomic_json(Path('outcome.json'), outcomes)

    def standard_harvest_converts_an_adjacent_plain_attack_into_a_lethal_one(self):
        actor, enemy, reserve = create_hero('excel_r189', 1), create_hero('bard', 2), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 6, 5), (reserve, 13, 2)], (actor, enemy, reserve))
        actor.current_mana, actor.cannot_move = 0, True
        actor.get_skill(self.corn).cooldown_remaining = 3
        enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.75, 0, 2
        harvest, hit = self.skill(actor, self.harvest), self.hit(actor, enemy)
        self.assertEqual(len(board.all_units()), 30)
        self.save_board(board, actor, '相邻守2敌人剩0.75血，攻2单打留0.25血，免费强化后攻3可实际击破。')
        dry = self.restore()
        self.play(dry, hit)
        self.assertEqual(dry.get_unit(enemy.unit_id).current_hp, 0.25)
        outcomes = {}
        for mode in ('manual','standard'):
            world = self.restore()
            owner = world.get_unit(actor.unit_id)
            first = harvest if mode == 'manual' else self.standard(world)
            outcomes[mode]=dict(first=first)
            atomic_json(Path('outcome.json'),outcomes)
            if (first or {}).get('type') == 'attack':
                self.play(world, first)
                outcomes[mode]['enemy_hp_after_unbuffed_attack'] = world.get_unit(enemy.unit_id).current_hp
                atomic_json(Path('outcome.json'),outcomes)
            self.assertEqual((first or {}).get('skill_code'), self.harvest)
            self.play(world, first)
            self.assertEqual((self.stats(owner), owner.current_mana, owner.get_skill(self.harvest).uses_this_battle),
                             ((3,5,1),0,1))
            attack = hit if mode == 'manual' else self.standard(world)
            self.assertEqual(((attack or {}).get('type'), (attack or {}).get('target_unit_id')), ('attack', enemy.unit_id))
            self.play(world, attack)
            self.assertNotIn(enemy.unit_id, world.units)
            self.advance(world, owner)
            self.assertEqual(self.stats(owner), (3,5,1))
            self.assertFalse(owner.get_skill(self.harvest).can_use(world, owner, harvest)[0])
            outcomes[mode].update(attack=attack, destroyed=True)
        atomic_json(Path('outcome.json'),outcomes)

    def standard_holds_harvest_with_no_approach_and_preserves_next_turns_range_three(self):
        actor, enemy, reserve = create_hero('excel_r189', 1), create_hero('elite_soldier', 2), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 8, 5), (reserve, 13, 2)], (actor, enemy, reserve))
        actor.current_mana, actor.cannot_move = 0, True
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.get_skill(self.corn).cooldown_remaining = 3
        enemy.current_hp, enemy.current_mana, enemy.base_stats.defense, enemy.cannot_move = 0.125, 0, 2, True
        harvest, hit = self.skill(actor, self.harvest), self.hit(actor, enemy)
        self.assertEqual(len(board.all_units()), 30)
        self.save_board(board, actor, '普通攻击本轮已花且稻草人及对方均无法靠近。保留范3，下个本人轮能实际击破。')
        lost = self.restore()
        lost_owner, lost_enemy = (lost.get_unit(unit.unit_id) for unit in (actor, enemy))
        self.play(lost, harvest)
        self.advance(lost, lost_owner)
        self.assertEqual(lost_owner.targeting_range(), 1)
        with self.assertRaises(core.ActionError):
            lost.perform_action(hit)
        self.assertEqual(lost_enemy.current_hp, 0.125)
        outcomes = {}
        for mode in ('manual','standard'):
            world = self.restore()
            owner = world.get_unit(actor.unit_id)
            first = dict(type='end_turn') if mode == 'manual' else self.standard(world)
            outcomes[mode]=dict(first=first)
            atomic_json(Path('outcome.json'),outcomes)
            if (first or {}).get('skill_code') == self.harvest:
                self.play(world, first)
                self.advance(world, owner)
                outcomes[mode].update(range_after=owner.targeting_range(),
                                      next_attack_legal=world.attack_target_allowed(owner, world.get_unit(enemy.unit_id))[0])
                atomic_json(Path('outcome.json'),outcomes)
            self.assertIn((first or {}).get('type'), (None,'end_turn','pass_unit'))
            self.assertFalse(owner.has_status('丰收之秋'))
            self.advance(world, owner)
            self.assertEqual(owner.targeting_range(), 3)
            self.play(world, hit)
            self.assertNotIn(enemy.unit_id, world.units)
            outcomes[mode].update(destroyed=True)
        atomic_json(Path('outcome.json'),outcomes)

    def harvest_preserves_the_range_floor_below_three(self):
        actor, enemy = create_hero('excel_r189', 1), create_hero('elite_soldier', 2)
        actor.base_stats.attack_range = 2
        board = self.make_board([(actor, 5, 5), (enemy, 6, 5)], (actor, enemy))
        actor.current_mana, enemy.current_mana = 0, 0
        self.assertEqual(self.stats(actor), (2, 4, 2))
        self.play(board, self.skill(actor, self.harvest))
        self.assertEqual((self.stats(actor), actor.current_mana), ((3, 5, 1), 0))
        self.assertTrue(board.attack_target_allowed(actor, enemy)[0])
        enemy.current_hp, enemy.base_stats.defense = 0.25, 1
        self.play(board, self.hit(actor, enemy))
        self.assertNotIn(enemy.unit_id, board.units)
        self.assertEqual(actor.current_mana, 1)
