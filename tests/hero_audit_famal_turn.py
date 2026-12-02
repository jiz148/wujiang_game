"""法玛尔进攻轮初的能力转化、巨大化维持和标准 AI 对照。"""

import gzip
from itertools import product
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.frost_weather import FrostWeatherEffect
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class FamalTurnAudit(GreatGodChoices):
    @staticmethod
    def stats(actor):
        return tuple(actor.stat(stat) for stat in ('attack', 'defense', 'attack_range'))

    @staticmethod
    def choose(actor, value):
        return dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=value)

    def allocation_prompt(self, battle, actor):
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['choice_context']['famal_rebalance']),
                         ('required_option_selection', actor.unit_id, actor.unit_id))
        return prompt

    def allocation_and_giant_upkeep_follow_real_owner_turns(self):
        actor = create_hero('excel_r163', 1)
        enemy = create_hero('bard', 2)
        ally = create_hero('elite_soldier', 1)
        battle = core.Battle(width=12, height=10)
        for unit, x, y in ((actor, 5, 5), (enemy, 10, 6), (ally, 7, 5)):
            battle.add_unit(unit, core.Position(x, y))
        actor.current_mana = 2
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_battle()
        prompt = self.allocation_prompt(battle, actor)
        allowed = {','.join(map(str, values)) for values in product(range(1, 8), repeat=3) if sum(values) == 12}
        self.assertEqual(set(prompt['options']), allowed)
        rejected = ['8,3,1', '0,5,7', '4,4,5', '7,1,3', 'decline']
        for option in rejected:
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.choose(actor, option))
        self.assertEqual((battle.pending_damage_choice['prompt_id'], self.stats(actor)), (prompt['prompt_id'], (4, 4, 4)))
        opening = self.choose(actor, '7,4,1')
        battle.perform_action(opening)
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertIsNone(battle.pending_damage_choice)
        self.assertEqual((self.stats(actor), actor.current_mana, actor.has_flying), ((7, 4, 1), 2, True))
        allocation = actor.get_status('法玛尔能力转化').to_public_dict(battle)['allocation']
        self.assertEqual(allocation, dict(attack=7, defense=4, attack_range=1))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.choose(actor, '4,4,4'))

        giant = dict(type='skill', unit_id=actor.unit_id, skill_code='famal_giant_form')
        battle.perform_action(giant)
        self.settle(battle)
        self.assertEqual((self.stats(actor), actor.current_mana, actor.has_flying), ((8, 5, 2), 1, False))
        with self.assertRaises(core.ActionError):
            battle.perform_action(giant)

        def next_allocation(mana_before):
            for other in (enemy, ally):
                battle.perform_action({'type': 'end_turn'})
                self.assertIs(battle.current_turn_unit(), other)
                self.assertIsNone(battle.pending_damage_choice)
                self.assertEqual(actor.current_mana, mana_before)
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.choose(actor, '4,4,4'))
            battle.perform_action({'type': 'end_turn'})
            self.allocation_prompt(battle, actor)

        def events_since(cursor, first_message):
            events = [line for line in battle.logs[cursor:]
                      if first_message in line or '将攻守范转化为' in line]
            self.assertEqual(len(events), 2)
            self.assertIn(first_message, events[0])
            self.assertIn('将攻守范转化为', events[1])
            return events

        next_allocation(1)
        cursor = len(battle.logs)
        paid = self.choose(actor, '7,1,4')
        battle.perform_action(paid)
        paid_events = events_since(cursor, '为维持巨大化支付1魔')
        self.assertEqual((self.stats(actor), actor.current_mana, actor.has_flying), ((8, 2, 5), 0, False))
        self.assertTrue(actor.has_status('法玛尔巨大化'))
        blocked_path = dict(type='move', unit_id=actor.unit_id,
                            path=[dict(x=x, y=5) for x in (6, 7, 8)])
        with self.assertRaises(core.ActionError):
            battle.perform_action(blocked_path)
        battle.perform_action(dict(type='move', unit_id=actor.unit_id, x=6, y=5))
        self.settle(battle)
        self.assertEqual(actor.position, core.Position(6, 5))
        with self.assertRaisesRegex(core.ActionError, '回合开始'):
            battle.perform_action(giant)
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.choose(actor, '4,4,4'))

        next_allocation(0)
        cursor = len(battle.logs)
        expired = self.choose(actor, '4,4,4')
        battle.perform_action(expired)
        expired_events = events_since(cursor, '魔不足，巨大化自动关闭')
        self.assertEqual((self.stats(actor), actor.current_mana, actor.has_flying), ((4, 4, 4), 0, True))
        self.assertFalse(actor.has_status('法玛尔巨大化'))
        with self.assertRaisesRegex(core.ActionError, '魔力不足'):
            battle.perform_action(giant)
        flight = dict(type='move', unit_id=actor.unit_id, path=[dict(x=7, y=5), dict(x=8, y=5)])
        battle.perform_action(flight)
        self.settle(battle)
        self.assertEqual((actor.position, ally.position), (core.Position(8, 5), core.Position(7, 5)))
        atomic_json(Path('outcome.json'), dict(opening=opening, rejected_allocations=rejected, giant=giant,
                    upkeep_choice=paid, upkeep_log=paid_events, expiry_choice=expired, expiry_log=expired_events,
                    flight=flight, final_position=actor.position.to_dict(), remaining_mana=actor.current_mana))

    def standard_allocates_to_reach_and_defeat_the_same_enemy(self):
        actor = create_hero('excel_r163', 1)
        enemy = create_hero('bard', 2)
        enemy.max_health, enemy.current_hp, enemy.current_mana = 2, 0.75, 0
        enemy.base_stats.defense = 5
        battle = self.make_board([(actor, 5, 5), (enemy, 10, 5)], (actor, enemy))
        prompt = self.allocation_prompt(battle, actor)
        self.assertEqual(battle.distance_between_units(actor, enemy), 5)
        self.assertFalse(battle.unit_target_in_range_and_line(actor, enemy, actor.targeting_range()))
        self.save_board(battle, actor, '默认范4够不到距5守5敌军；合法攻6范5可在原格实际击破')

        def enact(board, choice):
            source, victim = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            board.perform_action(choice)
            self.assertIsNone(board.pending_damage_choice)
            self.assertEqual(self.stats(source), (6, 1, 5))
            self.assertEqual((source.attacks_used, source.normal_move_actions_used), (0, 0))
            self.assertTrue(board.unit_target_in_range_and_line(source, victim, source.targeting_range()))
            attack = dict(type='attack', unit_id=source.unit_id, target_unit_id=victim.unit_id)
            board.perform_action(attack)
            self.settle(board)
            self.assertNotIn(victim.unit_id, board.units)
            self.assertEqual((source.position, source.attacks_used), (core.Position(5, 5), 1))
            return dict(stats=self.stats(source), attack=attack, defeated=victim.unit_id, chosen=choice)

        manual = enact(battle, self.choose(actor, '6,1,5'))
        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        self.assertEqual(restored.pending_damage_choice['prompt_id'], prompt['prompt_id'])
        wall, cpu = perf_counter(), process_time()
        decision = ai.choose_damage_choice_action(restored)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        record = dict(manual=manual, standard_choice=decision, candidates=len(prompt['options']))
        atomic_json(Path('outcome.json'), record)
        self.assertIn(decision.get('target_unit_id'), prompt['options'])
        record['standard_result'] = enact(restored, decision)
        self.assertEqual(record['standard_result'], manual)
        atomic_json(Path('outcome.json'), record)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
                    candidates=len(prompt['options']), selection='正式本人轮初分配攻守范的标准AI选项',
                    verified_components=['FamalRebalanceTrait'], seed=self.audit_spec['seed'],
                    choice=decision, samples_wall_cpu_ms=[sample]))

    def frost_adds_to_giant_open_cost_but_not_to_its_base_close_cost(self):
        actor = create_hero('excel_r163', 1)
        enemy = create_hero('bard', 2)
        battle = core.Battle(width=10, height=8)
        battle.add_unit(actor, core.Position(4, 4))
        battle.add_unit(enemy, core.Position(8, 4))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_battle()
        self.allocation_prompt(battle, actor)
        battle.perform_action(self.choose(actor, '4,4,4'))
        frost = FrostWeatherEffect()
        battle.add_field_effect(frost, source=enemy)
        self.assertTrue(battle.weather_effect_applies(frost, actor))
        self.assertEqual(actor.stat('speed'), 2)
        giant = actor.get_skill('famal_giant_form')
        toggle = dict(type='skill', unit_id=actor.unit_id, skill_code=giant.code)

        actor.current_mana = 1
        legal_at_one, precheck_reason = giant.can_use(battle, actor, toggle)
        open_cost = giant.mana_cost_for_payload(battle, actor, toggle)
        with self.assertRaises(core.ActionError) as rejected:
            battle.perform_action(toggle)
        self.assertEqual((actor.current_mana, giant.uses_this_battle, actor.has_flying), (1, 0, True))
        self.assertFalse(actor.has_status('法玛尔巨大化'))
        record = dict(skill=toggle, at_one_mana=dict(menu_allows=legal_at_one, cost=open_cost,
                      precheck_reason=precheck_reason, rejection=str(rejected.exception), mana=actor.current_mana))
        atomic_json(Path('outcome.json'), record)

        actor.current_mana = 2
        self.assertTrue(giant.can_use(battle, actor, toggle)[0])
        battle.perform_action(toggle)
        self.settle(battle)
        self.assertEqual((actor.current_mana, giant.uses_this_battle, actor.has_flying), (0, 1, False))
        self.assertTrue(actor.has_status('法玛尔巨大化'))
        record['opening'] = dict(before=2, after=actor.current_mana, flying=actor.has_flying)

        self.assertEqual(actor.gain_mana(2), 2)
        battle.perform_action({'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), enemy)
        battle.perform_action({'type': 'end_turn'})
        self.allocation_prompt(battle, actor)
        battle.perform_action(self.choose(actor, '4,4,4'))
        self.assertEqual((actor.current_mana, actor.has_flying), (1, False))
        self.assertTrue(battle.weather_effect_applies(frost, actor))
        self.assertEqual((giant.base_mana_cost_for_payload(battle, actor, toggle),
                          giant.mana_cost_for_payload(battle, actor, toggle)), (0, 1))
        self.assertTrue(giant.can_use(battle, actor, toggle)[0])
        battle.perform_action(toggle)
        self.settle(battle)
        self.assertEqual((actor.current_mana, giant.uses_this_battle, actor.has_flying), (0, 2, True))
        self.assertFalse(actor.has_status('法玛尔巨大化'))
        record['closing'] = dict(base_cost=0, before=1, after=actor.current_mana, flying=actor.has_flying)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((legal_at_one, open_cost), (False, 2))
