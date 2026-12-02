"""R184 Cheer through native turns, actual battle results, and standard choices."""

import json
from pathlib import Path

from hero_audit_yaichi_fence import YaichiFenceAudit
from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AshigaruCheerAudit(YaichiFenceAudit):
    compare = ZiyanCommonAudit.compare
    cheer = 'ashigaru_cheer'
    status = '六武冢的应援'

    @staticmethod
    def combat_stats(unit):
        return unit.stat('attack'), unit.stat('defense')

    def improves_real_attack_and_ticks_on_each_owner(self):
        actor, ally, left, north, opponent, enemy = [create_hero(code, side) for code, side in (
            ('excel_r184', 1), ('excel_r181', 1), ('excel_r180', 1), ('excel_r179', 1),
            ('bard', 2), ('excel_r184', 2))]
        far = create_hero('excel_r178', 1)
        points = [(actor, 5, 5), (ally, 6, 5), (left, 4, 5), (north, 5, 4),
                  (opponent, 7, 5), (enemy, 5, 6), (far, 9, 4)]
        points.extend((create_hero('elite_soldier', 1), x, y) for x in (4, 6) for y in (4, 6))
        board = self.make_board(points, (actor, enemy, ally, opponent))
        actor.current_mana = 0
        actor.cannot_move = True
        actor.cannot_attack = True
        enemy.current_mana = 0
        opponent.current_mana = 0
        ally.base_stats.attack = 3
        opponent.base_stats.defense = 3
        opponent.current_hp = 0.75
        cast = self.skill(actor, self.cheer)
        hit = self.attack(ally, opponent)
        recipients = (ally, left, north, enemy)
        declared = board.build_queued_action(cast).payload['declared_cheer_ids']
        self.assertCountEqual(declared, [u.unit_id for u in recipients])
        self.assertFalse(actor.get_skill('ashigaru_gather').can_use(board, actor)[0])
        self.assertLess(board.damage_rule.calculate_damage(3, 3), opponent.current_hp)

        def resolve(world, action):
            owner, friend, foe, victim, distant = [world.get_unit(u.unit_id) for u in (actor, ally, enemy, opponent, far)]
            actual_recipients = [world.get_unit(u.unit_id) for u in recipients]
            before = {u.unit_id: self.combat_stats(u) for u in actual_recipients}
            untouched = {u.unit_id: self.combat_stats(u) for u in (owner, victim, distant)}
            self.assertEqual(action.get('skill_code'), self.cheer)
            self.play(world, action)
            for unit in actual_recipients:
                self.assertEqual(self.combat_stats(unit), tuple(value + 1 for value in before[unit.unit_id]))
                self.assertEqual(unit.get_status(self.status).duration, 3)
            for unit in (owner, victim, distant):
                self.assertFalse(unit.has_status(self.status))
                self.assertEqual(self.combat_stats(unit), untouched[unit.unit_id])

            skill = owner.get_skill(self.cheer)
            self.assertEqual(skill.cooldown_remaining, 3)
            with self.assertRaisesRegex(core.ActionError, '冷却'):
                world.perform_action(cast)
            self.advance(world, foe)
            self.assertEqual((skill.cooldown_remaining, friend.get_status(self.status).duration), (2, 3))
            self.advance(world, friend)
            self.assertEqual((friend.get_status(self.status).duration, foe.get_status(self.status).duration), (3, 2))
            self.play(world, hit)
            self.assertNotIn(victim.unit_id, world.units)
            self.play(world, self.walk(friend, 7, 5))
            self.assertEqual(friend.position, core.Position(7, 5))
            self.assertEqual(friend.get_status(self.status).duration, 3)
            for remaining in (2, 1):
                self.advance(world, owner)
                self.assertEqual(friend.get_status(self.status).duration, remaining)
                self.assertEqual(skill.cooldown_remaining, remaining)
                with self.assertRaisesRegex(core.ActionError, '冷却'):
                    world.perform_action(cast)
            self.advance(world, owner)
            self.assertFalse(friend.has_status(self.status))
            self.assertEqual(self.combat_stats(friend), before[friend.unit_id])
            self.assertEqual(skill.cooldown_remaining, 0)
            self.play(world, cast)
            self.assertEqual(skill.cooldown_remaining, 3)
            self.assertFalse(friend.has_status(self.status))
            return dict(defeated=victim.unit_id, boosted=sorted(before), exited=friend.position.to_dict(), recast=True)

        self.compare(board, actor, '30单位，本轮已无普攻机会。三名友军和一名敌将相邻，应援使下一次友军普攻越过击破门槛。', cast, resolve)
        skipped = self.restore()
        friend, victim = (skipped.get_unit(u.unit_id) for u in (ally, opponent))
        self.advance(skipped, friend)
        self.play(skipped, hit)
        self.assertEqual(victim.current_hp, 0.25)
        output = Path('outcome.json')
        atomic_json(output, json.loads(output.read_text(encoding='utf8')) | {'skipped_cheer_target_hp': victim.current_hp})

    def standard_reserves_cheer_that_would_destroy_own_clone(self):
        actor = create_hero('excel_r184', 1)
        enemy = create_hero('excel_r181', 2)
        clone = StandardCloneSummon(1, actor)
        board = self.make_board([(actor, 5, 5), (enemy, 6, 5), (clone, 5, 6)], (actor, enemy))
        clone.summoner_id = actor.unit_id
        actor.current_mana = 0
        actor.cannot_move = True
        actor.cannot_attack = True
        enemy.current_mana = 0
        cast = self.skill(actor, self.cheer)
        declared = board.build_queued_action(cast).payload['declared_cheer_ids']
        self.assertCountEqual(declared, [enemy.unit_id, clone.unit_id])
        self.save_board(board, actor, '30单位，只有自己的普通分身和敌方六武冢在身边，使用应援会失去分身并增强敌人')
        before_foe = self.combat_stats(enemy)
        self.play(board, cast)
        self.assertNotIn(clone.unit_id, board.units)
        self.assertEqual(self.combat_stats(enemy), tuple(value + 1 for value in before_foe))
        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        decision, _ = ai.choose_turn_bundle_action(restored, restored.current_turn_bundle_units(), 'standard')
        record = dict(manual=cast, manual_clone_destroyed=True, manual_enemy_stats=self.combat_stats(enemy),
                      standard_choice=decision)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(decision.get('type'), 'end_turn')
        self.play(restored, decision)
        self.assertIn(clone.unit_id, restored.units)
        self.assertFalse(restored.get_unit(enemy.unit_id).has_status(self.status))
        self.assertEqual(self.combat_stats(restored.get_unit(enemy.unit_id)), before_foe)
        self.assertEqual(owner.get_skill(self.cheer).cooldown_remaining, 0)
        atomic_json(Path('outcome.json'), record | dict(standard_clone_alive=True, standard_enemy_stats=before_foe))
