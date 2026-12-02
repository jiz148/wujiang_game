"""R160 饿魂回溯的正式敌轮末提示、资源和标准 AI 对照。"""

import gzip
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


REWIND = 'hungry_soul_rewind'
SACRIFICE = 'forbidden_magus_sin'
STAT_NAMES = ('attack', 'defense', 'speed', 'attack_range')
BASE_STATS = (4, 3, 4, 2)


class DeadSoulRewindAudit(GreatGodChoices):
    @staticmethod
    def stats(unit):
        return tuple(unit.stat(name) for name in STAT_NAMES)

    @staticmethod
    def choice(actor, option):
        return dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=option)

    def skill(self, battle, actor, code, **payload):
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code=code, **payload))
        self.settle(battle)

    def attack(self, battle, actor, target):
        battle.perform_action(dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id))
        self.settle(battle)

    def end_without_choice(self, battle, next_actor):
        battle.perform_action({'type': 'end_turn'})
        self.assertIsNone(battle.pending_damage_choice)
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), next_actor)

    def rewind_prompt(self, battle, actor, ending):
        self.assertIs(battle.current_turn_unit(), ending)
        battle.perform_action({'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), ending)
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['options']),
                         ('optional_skill_use', actor.unit_id, ['use']))
        self.assertEqual(prompt['choice_context']['skill_code'], REWIND)
        return prompt

    def rewind_standard_restores_nonmana(self):
        actor = create_hero('excel_r160', 1)
        ally = create_hero('bard', 1)
        first = create_hero('bard', 2)
        second = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (ally, 3, 7), (first, 6, 5), (second, 8, 6)],
                                 (actor, ally, first, second))
        first.max_health = first.current_hp = 10
        actor.current_hp, actor.mana_points = 0.625, 1.5
        actor.add_status(StatModifierStatus('额外魔上限', mana_delta=2, duration=5), source=ally)
        actor.current_mana = 6
        skill = actor.get_skill(REWIND)
        self.assertEqual(self.stats(actor), BASE_STATS)
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code=REWIND))

        for index, stat in enumerate(STAT_NAMES):
            self.attack(battle, actor, first)
            self.assertEqual(actor.attacks_used, 1)
            self.skill(battle, actor, SACRIFICE, option_code=f'{stat}|attack')
            self.assertEqual(actor.attacks_used, 0)
            self.assertEqual(self.stats(actor), tuple(value - int(i <= index)
                                                      for i, value in enumerate(BASE_STATS)))
        self.attack(battle, actor, first)
        self.assertLess(first.current_hp, 10)
        self.assertEqual((actor.attacks_used, actor.get_skill(SACRIFICE).uses_this_battle), (1, 4))

        self.end_without_choice(battle, ally)
        self.end_without_choice(battle, first)
        self.assertFalse(skill.can_use(battle, actor)[0])
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code=REWIND))
        prompt = self.rewind_prompt(battle, actor, first)
        self.assertEqual(self.stats(actor), (3, 2, 3, 1))
        self.assertEqual(skill.uses_this_battle, 0)
        preceding = dict(stats=self.stats(actor), hp=actor.current_hp, mana=actor.current_mana,
                         max_mana=actor.max_mana(), mana_points=actor.mana_points,
                         attacks=actor.attacks_used, caster_position=actor.position.to_dict())
        self.save_board(battle, actor, '真实敌将轮末挂起，死灭已在本轮正式牺牲攻守速范，且目前魔超过原上限')

        def apply(board, choice):
            board.perform_action(choice)
            self.settle(board)
            source = board.get_unit(actor.unit_id)
            rewound = source.get_skill(REWIND)
            self.assertIsNone(board.pending_damage_choice)
            self.assertEqual(board.current_turn_unit().unit_id, second.unit_id)
            self.assertEqual(self.stats(source), BASE_STATS)
            self.assertEqual((source.current_hp, source.current_mana, source.max_mana(), source.mana_points),
                             (0.625, 6, 7, 1.5))
            self.assertEqual(source.position.to_dict(), preceding['caster_position'])
            self.assertEqual((source.attacks_used, source.get_skill(SACRIFICE).uses_this_battle), (1, 4))
            self.assertTrue(source.has_status('额外魔上限'))
            self.assertEqual(rewound.uses_this_battle, 1)
            return dict(stats=self.stats(source), hp=source.current_hp, mana=source.current_mana,
                        max_mana=source.max_mana(), mana_points=source.mana_points,
                        attacks=source.attacks_used, uses=rewound.uses_this_battle,
                        next_enemy=board.current_turn_unit().unit_id)

        manual = self.choice(actor, 'use')
        record = dict(before=preceding, manual=manual, manual_result=apply(battle, manual))
        standard = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        self.assertEqual(standard.pending_damage_choice['prompt_id'], prompt['prompt_id'])
        wall_start, cpu_start = perf_counter(), process_time()
        chosen = ai.choose_damage_choice_action(standard)
        sample = [(perf_counter() - wall_start) * 1000, (process_time() - cpu_start) * 1000]
        record['standard_choice'] = chosen
        atomic_json(Path('outcome.json'), record)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
                    selection='标准AI从真实敌将轮末提示选择饿魂回溯',
                    verified_components=[REWIND], seed=self.audit_spec['seed'],
                    candidates=2, candidate_ids=['use', 'decline'], prompt_options=prompt['options'],
                    choice=chosen, samples_wall_cpu_ms=[sample]))
        self.assertEqual(chosen, manual)
        record['standard_result'] = apply(standard, chosen)
        self.assertEqual(record['standard_result'], record['manual_result'])
        atomic_json(Path('outcome.json'), record)

    def rewind_declines_then_next_enemy_can_use(self):
        actor = create_hero('excel_r160', 1)
        first = create_hero('bard', 2)
        second = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (first, 6, 5), (second, 8, 6)], (actor, first, second))
        first.max_health = first.current_hp = 5
        actor.add_status(StatModifierStatus('当前攻势增益', attack_delta=2), source=actor)
        actor.current_mana = 2
        self.end_without_choice(battle, first)
        self.rewind_prompt(battle, actor, first)
        self.save_board(battle, actor, '第一个敌将轮末只有正面属性，下一名敌将轮末出现新减益')
        skill = actor.get_skill(REWIND)
        chosen = ai.choose_damage_choice_action(battle)
        self.assertEqual(chosen, self.choice(actor, 'decline'))
        battle.perform_action(chosen)
        self.settle(battle)
        self.assertIsNone(battle.pending_damage_choice)
        self.assertIs(battle.current_turn_unit(), second)
        self.assertEqual((actor.stat('attack'), skill.uses_this_battle), (6, 0))

        actor.add_status(StatModifierStatus('第二敌轮新增减益', attack_delta=-4, speed_delta=-1), source=second)
        self.assertEqual(self.stats(actor), (2, 3, 3, 2))
        self.rewind_prompt(battle, actor, second)
        following = ai.choose_damage_choice_action(battle)
        self.assertEqual(following, self.choice(actor, 'use'))
        battle.perform_action(following)
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual((self.stats(actor), actor.current_mana, skill.uses_this_battle), (BASE_STATS, 2, 1))

        self.attack(battle, actor, first)
        self.skill(battle, actor, SACRIFICE, option_code='speed|attack')
        self.assertEqual((actor.stat('speed'), actor.attacks_used), (3, 0))
        self.end_without_choice(battle, first)
        self.rewind_prompt(battle, actor, first)
        another = ai.choose_damage_choice_action(battle)
        self.assertEqual(another, self.choice(actor, 'use'))
        battle.perform_action(another)
        self.settle(battle)
        self.assertEqual((self.stats(actor), skill.uses_this_battle), (BASE_STATS, 2))
        atomic_json(Path('outcome.json'), dict(first_enemy_declined=chosen, second_enemy_used=following,
                    new_owner_sacrifice='speed|attack', next_enemy_used=another,
                    actual_uses=skill.uses_this_battle, mana_unchanged=actor.current_mana))

    def rewind_under_continuing_field(self):
        actor = create_hero('excel_r160', 1)
        giant = create_hero('excel_r105', 2)
        battle = self.make_board([(actor, 5, 5), (giant, 8, 5)], (giant, actor))
        self.save_board(battle, actor, '大地巨人正式施放持续裂变，比较同一在场减益的回溯前后与施术者移出范围后')
        self.assertEqual(actor.stat('speed'), 4)
        self.skill(battle, giant, 'quake_fissure')
        field = next(effect for effect in battle.field_effects if effect.name == '大地的裂变')
        self.assertTrue(field.affects(battle, actor))
        self.assertEqual(actor.stat('speed'), 2)
        self.rewind_prompt(battle, actor, giant)
        manual = self.choice(actor, 'use')
        battle.perform_action(manual)
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertIn(field, battle.field_effects)
        self.assertEqual(actor.get_skill(REWIND).uses_this_battle, 1)
        speed_under_field = actor.stat('speed')
        reachable = battle.reachable_positions(actor, max_distance=actor.normal_move_distance())
        destination = core.Position(3, 5)
        self.assertIn(destination, reachable)
        battle.perform_action(dict(type='move', unit_id=actor.unit_id, **destination.to_dict()))
        self.settle(battle)
        self.assertFalse(field.affects(battle, actor))
        self.assertEqual(actor.stat('speed'), 4)
        atomic_json(Path('outcome.json'), dict(field='大地的裂变', choice=manual,
                    base_speed=4, speed_before=2, speed_after_inside=speed_under_field,
                    speed_after_leaving=actor.stat('speed'), field_still_present=field in battle.field_effects,
                    current_mana=actor.current_mana))
