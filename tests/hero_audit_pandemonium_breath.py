"""R187's weather benefit when the useful damage is native Dragon Breath."""

from pathlib import Path

from hero_audit_pandemonium_ai import PandemoniumChoiceAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class PandemoniumBreathAudit(PandemoniumChoiceAudit):
    def standard_casts_before_a_single_affordable_dragon_breath(self):
        actor, first, second = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (first, 6, 5), (second, 6, 6)], (actor, first, second))
        actor.cannot_attack = True
        actor.current_mana = 2
        for enemy in (first, second):
            enemy.current_hp, enemy.current_mana = 0.75, 0
            enemy.base_stats.defense = 3
        cast = self.skill(actor, self.code)
        skill = actor.get_skill('dragon_breath')
        cells = next(pattern for pattern in skill.patterns(board, actor) if {first.position, second.position} <= set(pattern))
        breath = self.skill(actor, skill.code, cells=[cell.to_dict() for cell in cells])
        self.assertTrue(actor.cannot_attack)
        self.assertCountEqual(board.build_queued_action(breath).target_unit_ids, [first.unit_id, second.unit_id])
        self.save_board(board, actor, '首领受普攻封锁而能施技，只有2魔；两名守3敌人各余0.75血，原地只够实放一次龙息。')

        dry = self.restore()
        self.play(dry, breath)
        self.assertEqual([dry.get_unit(unit.unit_id).current_hp for unit in (first, second)], [0.25, 0.25])
        with self.assertRaises(core.ActionError):
            dry.perform_action(breath)

        def finish(world, selected, *, free_breath=False):
            leader = world.get_unit(actor.unit_id)
            self.play(world, selected)
            self.assertEqual((world.has_weather(self.weather), leader.stat('attack'), leader.current_mana), (True, 4, 2))
            action = (ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), 'standard')[0]
                      if free_breath else breath)
            self.assertEqual(action.get('skill_code'), skill.code)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, action)
            self.assertEqual((leader.current_mana, leader.get_skill(skill.code).uses_this_turn), (0, 1))
            self.assertFalse(any(unit.unit_id in world.units for unit in (first, second)))
            return dict(destroyed=[first.unit_id, second.unit_id], mana=leader.current_mana, breath=action)

        wet = finish(board, cast)
        standard = self.restore()
        selected = self.standard_action(standard, standard.get_unit(actor.unit_id))
        result = dict(manual_dry_hp=[0.25, 0.25], manual_wet=wet, standard_choice=selected)
        atomic_json(Path('outcome.json'), result)
        self.assertEqual({key: (selected or {}).get(key) for key in cast}, cast)
        result['standard'] = finish(standard, selected, free_breath=True)
        self.assertEqual((result['standard']['destroyed'], result['standard']['mana']), (wet['destroyed'], wet['mana']))
        atomic_json(Path('outcome.json'), result)
