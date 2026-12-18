"""Formal revival, aura, and turn progression for 地狱的金角 (R148)."""

from pathlib import Path
import time

from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class GoldHornAudit(GreatGodAudit):
    def death_board(self, *, with_window=False):
        gold = create_hero('excel_r148', 1)
        ally = create_hero('elite_soldier', 1)
        killer, far = (create_hero('excel_r102', 2) for _ in range(2))
        covered = create_hero('excel_r156' if with_window else 'excel_r102', 2)
        battle = self.make_board([(gold, 6, 6), (ally, 2, 2), (killer, 5, 6),
                                 (covered, 11, 6), (far, 12, 7)], (killer, gold, covered, far, ally))
        for actor in (killer, covered, far):
            actor.max_health = actor.current_hp = 16
        killer.base_stats.attack = 10
        gold.current_hp = 0.25
        return battle, gold, killer, covered, far

    def ordinary_death_keeps_hole_locked(self):
        battle, gold, killer, _, _ = self.death_board()
        skill = gold.get_skill('hell_gold_hole')
        self.assertFalse(skill.can_use(battle, gold)[0])
        battle.perform_action(dict(type='attack', unit_id=killer.unit_id, target_unit_id=gold.unit_id))
        self.settle(battle)
        self.assertFalse(gold.alive)
        self.assertNotIn(gold.unit_id, battle.hell_rebirth_unit_ids)
        battle.perform_action(dict(type='end_turn'))
        self.assertIsNone(battle.current_respawn_prompt())
        self.assertFalse(gold.alive)

    def advance(self, battle, actor):
        for _ in range(len(battle.turn_order_unit_ids) + 1):
            if battle.current_turn_unit() is actor:
                return
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
        self.fail(f'等待{actor.name}本人轮时轮序未到达')

    def revived_board(self, *, with_window=False):
        battle, gold, killer, covered, far = self.death_board(with_window=with_window)
        attack = dict(type='skill', unit_id=killer.unit_id, skill_code='pierce', cells=[
            {'x': 6, 'y': 6}, {'x': 7, 'y': 6}])
        wall_start, cpu_start = time.perf_counter(), time.process_time()
        battle.perform_action(attack)
        self.settle(battle)
        self.assertFalse(gold.alive)
        self.assertIn(gold.unit_id, battle.hell_rebirth_unit_ids)
        self.assertIsNone(battle.current_respawn_prompt())
        battle.perform_action(dict(type='end_turn'))
        prompt = battle.current_respawn_prompt()
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt.kind, prompt.unit_id), ('hell_rebirth', gold.unit_id))
        self.assertIn(core.Position(2, 3), prompt.options)
        self.assertNotIn(core.Position(1, 10), prompt.options)
        self.assertNotIn(core.Position(5, 6), prompt.options)
        landing = core.Position(6, 6)
        self.assertIn(landing, prompt.options)
        battle.perform_action(dict(type='respawn_select', unit_id=gold.unit_id, **landing.to_dict()))
        sample = [(time.perf_counter() - wall_start) * 1000, (time.process_time() - cpu_start) * 1000]
        self.assertTrue(gold.alive)
        self.assertEqual((gold.position, gold.current_mana, gold.player_id), (landing, 0, 1))
        self.assertEqual(gold.get_skill('hell_gold_hole').uses_this_battle, 0)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            selection='正式穿刺、下个敌方轮末选择金角回场', samples_wall_cpu_ms=[sample],
            verified_components=['HellGoldRebirthTrait'], action=attack,
            landing=landing.to_dict(), mana=gold.current_mana))
        self.settle(battle)
        self.advance(battle, gold)
        self.assertTrue(gold.get_skill('hell_gold_hole').can_use(battle, gold)[0])
        return battle, gold, killer, covered, far

    def revival_and_black_hole_duration(self):
        battle, gold, _, covered, far = self.revived_board()
        hole = gold.get_skill('hell_gold_hole')
        self.save_board(battle, gold, '金角真实被穿刺击破、正式择格复活，黑洞区域内和区边有敌将')
        defense = gold.stat('defense')
        covered.shields = 1
        battle.perform_action(dict(type='skill', unit_id=gold.unit_id, skill_code=hole.code))
        self.settle(battle)
        self.assertEqual(gold.stat('defense'), defense + 2)
        self.assertEqual(hole.uses_this_battle, 1)
        self.assertFalse(hole.can_use(battle, gold)[0])
        self.assertTrue(covered.cannot_move)
        self.assertFalse(far.cannot_move)
        self.assertEqual(covered.total_shields(), 0)
        old_pos = covered.position
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.advance(battle, covered)
        self.assertEqual((old_pos, covered.position), (core.Position(11, 6), core.Position(9, 6)))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=covered.unit_id, x=9, y=5))
        self.assertFalse(covered.get_skill('pierce').can_use(battle, covered)[0])
        for remaining in (3, 2, 1):
            self.assertEqual(gold.get_status('地狱黑洞').duration, remaining)
            self.advance(battle, gold)
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
        self.assertFalse(gold.has_status('地狱黑洞'))
        self.assertEqual(gold.stat('defense'), defense)
        self.assertFalse(covered.cannot_move)
        self.assertFalse(hole.can_use(battle, gold)[0])

    def aura_owner_team_chain(self):
        gold = create_hero('excel_r148', 1)
        ally = create_hero('elite_soldier', 1)
        unaffected = create_hero('elite_soldier', 1)
        enemy = create_hero('elite_soldier', 2)
        hisoka = create_hero('excel_r156', 2)
        leaving, entering = (create_hero('elite_soldier', 2) for _ in range(2))
        battle = self.make_board([(gold, 7, 7), (ally, 4, 4), (unaffected, 6, 7), (enemy, 11, 11),
                                  (hisoka, 8, 7), (leaving, 7, 8), (entering, 9, 8)], (enemy, gold, ally, hisoka))
        for actor in (unaffected, hisoka, leaving, entering):
            actor.max_health = actor.current_hp = 12
        wall_start, cpu_start = time.perf_counter(), time.process_time()
        battle.perform_action({'type': 'end_turn'})
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.current_unit_id(), hisoka.unit_id)
        self.assertEqual(set(chain.queued_action.target_unit_ids), {hisoka.unit_id, leaving.unit_id})
        battle.move_unit(leaving, core.Position(7, 9), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(entering, core.Position(7, 8), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                   action_code='hisoka_reactive_move', x=8, y=8))
        self.settle(battle)
        sample = [(time.perf_counter() - wall_start) * 1000, (time.process_time() - cpu_start) * 1000]
        self.assertIs(battle.current_turn_unit(), gold)
        hit_hp = [12 - battle.damage_rule.calculate_damage(3, unit.stat('defense')) for unit in (hisoka, unaffected)]
        self.assertEqual([a.current_hp for a in (hisoka, leaving, entering, unaffected)], [hit_hp[0], 12, 12, hit_hp[1]])
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            selection='敌方交班到金角本人，炽热对敌我双方结算', samples_wall_cpu_ms=[sample],
            verified_components=['HellGoldAuraTrait'], action={'type': 'end_turn'}, before=12, after=hit_hp))
