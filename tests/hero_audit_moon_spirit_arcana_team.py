"""R168 Arcana's formal team-neutral target rule and standard AI choice."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_moon_spirit_arcana import ArcanaDamageTrace, MoonArcanaAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MoonArcanaTeamAudit(MoonArcanaAudit):
    def cast_on_a_legal_ally_and_standard_finishes_the_enemy_instead(self):
        moon = create_hero('excel_r168', 1)
        ally, off_line, beyond = (create_hero('elite_soldier', 1) for _ in range(3))
        enemy = create_hero('elite_soldier', 2)
        battle = self.make_board([(moon, 4, 4), (ally, 9, 4), (off_line, 7, 5),
                                  (beyond, 10, 4), (enemy, 4, 9)], (moon, enemy))
        for target in (ally, off_line, beyond, enemy):
            target.base_stats.defense = 3
            target.max_health = target.current_hp = 8
            target.current_mana = 0
        ally.shields = 1
        hit = battle.damage_rule.calculate_damage(moon.stat('attack'), ally.stat('defense'))
        self.assertGreater(hit, 0)
        enemy.current_hp = 2 * hit
        moon.current_mana = 0
        self.points(moon).arcana_points = 2
        moon.get_skill('silver_moon_wings').uses_this_battle = 1
        manual = self.cast(moon, ally)
        enemies = self.cast(moon, enemy)
        bad_targets = [self.cast(moon, target) for target in (off_line, beyond)]
        offer = moon.get_skill('moon_arcana').preview(battle, moon)['target_unit_ids']
        record = dict(manual=manual, enemy=enemies, rejected=bad_targets, preview_targets=offer)
        atomic_json(Path('outcome.json'), record)
        self.save_board(battle, moon, '两点奥义，横向范5带盾友军和纵向范5可击破敌人',
                        roster=[dict(unit_id=unit.unit_id, code=unit.hero_code) for unit in battle.all_units()])
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())

        self.assertIn(ally.unit_id, offer)
        self.assertIn(enemy.unit_id, offer)
        for action in bad_targets:
            self.assertNotIn(action['target_unit_id'], offer)
            with self.assertRaises(core.ActionError):
                battle.perform_action(action)
        skill = moon.get_skill('moon_arcana')
        self.assertEqual((self.points(moon).arcana_points, skill.uses_this_battle, skill.cooldown_remaining),
                         (2, 0, 0))
        trace = ArcanaDamageTrace()
        battle.add_field_effect(trace)
        self.play(battle, manual)
        self.assertEqual(trace.segments, [(1, 0, True, 8), (2, hit, False, 8 - hit)])
        self.assertEqual((ally.current_hp, ally.total_shields()), (8 - hit, 0))
        self.assertEqual((off_line.current_hp, beyond.current_hp, enemy.current_hp), (8, 8, 2 * hit))
        self.assertEqual((self.points(moon).arcana_points, skill.uses_this_battle, skill.cooldown_remaining),
                         (0, 1, 3))
        record['manual_segments'] = trace.segments
        atomic_json(Path('outcome.json'), record)

        standard = CatChoiceAudit.restore(raw)
        choice, selected = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record['standard'] = choice
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((choice.get('skill_code'), choice.get('target_unit_id'), selected.unit_id),
                         ('moon_arcana', enemy.unit_id, moon.unit_id))
        self.play(standard, choice)
        self.assertNotIn(enemy.unit_id, standard.units)
        friend = standard.get_unit(ally.unit_id)
        self.assertEqual((friend.current_hp, friend.total_shields()), (8, 1))
        self.assertEqual((standard.get_unit(off_line.unit_id).current_hp,
                          standard.get_unit(beyond.unit_id).current_hp), (8, 8))
        record['standard_result'] = dict(defeated=enemy.unit_id, ally_hp=friend.current_hp,
                                         ally_shields=friend.total_shields())
        atomic_json(Path('outcome.json'), record)
