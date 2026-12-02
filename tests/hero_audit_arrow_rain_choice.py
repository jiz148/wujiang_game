"""Formal 30-unit manual and standard-AI comparisons for R167 Arrow Rain."""

import gzip
from pathlib import Path
import random

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.arrow_king import ArrowRainField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ArrowRainChoiceAudit(Factory):
    @staticmethod
    def cast(actor, left, top):
        cells = [dict(x=x, y=y) for y in range(top, top + 3) for x in range(left, left + 3)]
        return dict(type='skill', unit_id=actor.unit_id, skill_code='arrow_rain', cells=cells)

    def standard_prefers_the_enemy_cluster_without_hitting_an_ally(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)

        king = create_hero('excel_r167', 1)
        ally = create_hero('elite_soldier', 1)
        cluster = [create_hero('excel_r145', 2) for _ in range(4)]
        decoys = [create_hero('excel_r145', 2) for _ in range(2)]
        enemies = [*cluster, *decoys]
        enemy_positions = [(10, 3), (10, 4), (11, 3), (11, 4), (4, 8), (5, 9)]
        pieces = [(king, 2, 1), (ally, 12, 4)]
        pieces.extend((unit, x, y) for unit, (x, y) in zip(enemies, enemy_positions))
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        for i in range(30 - len(pieces)):
            filler = create_hero('bard', 1 + i % 2)
            battle.add_unit(filler, core.Position(1 + i % 14, 14 + i // 14))
        battle.configure_turn_order([unit.unit_id for unit in (king, *cluster, *decoys, ally)])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), king)
        self.assertEqual((king.stat('attack'), king.targeting_range(), king.current_mana), (4, 5, 4))
        for unit in (ally, *enemies):
            unit.max_health = unit.current_hp = 5
            unit.base_stats.speed = 4
            unit.shields = 0
        self.assertTrue(all(battle.unit_distance_to_cell(king, unit.position) > king.targeting_range()
                            for unit in enemies))

        control = self.cast(king, 9, 2)
        friendly = self.cast(king, 10, 2)
        sparse = self.cast(king, 3, 7)
        cluster_ids = {unit.unit_id for unit in cluster}
        decoy_ids = {unit.unit_id for unit in decoys}
        self.save_board(battle, king, '完整3×3远程箭雨击中四敌并避开友军，另有四敌夹一友和安全两敌两个对照',
                        roster=[dict(code=unit.hero_code, unit_id=unit.unit_id) for unit in battle.all_units()])
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())

        def play(board, action, expected_hits, *, repeat=False):
            caster = board.get_unit(king.unit_id)
            skill = caster.get_skill('arrow_rain')
            area = board.payload_positions(action, 'cells')
            self.assertEqual(len(set(area)), 9)
            self.assertEqual({unit.unit_id for unit in board.effect_units_at_cells(area)}, expected_hits)
            initial = {unit.unit_id: unit.current_hp for unit in board.all_units()}

            def check_hits(loss):
                self.assertEqual({unit.unit_id: unit.current_hp for unit in board.all_units()},
                                 {uid: hp - (loss if uid in expected_hits else 0) for uid, hp in initial.items()})
                slowed = [unit for unit in board.all_units() if unit.has_status('箭雨降速')]
                self.assertEqual({unit.unit_id for unit in slowed}, expected_hits)
                self.assertTrue(all(unit.stat('speed') == 2 for unit in slowed))
                return {uid: board.get_unit(uid).current_hp for uid in sorted(expected_hits)}

            board.perform_action(action)
            self.settle(board)
            initial_hits = check_hits(1)
            field, = (effect for effect in board.field_effects if isinstance(effect, ArrowRainField))
            self.assertEqual(set(field.affected_cells(board)), set(area))
            self.assertEqual((caster.current_mana, skill.uses_this_battle, skill.cooldown_remaining,
                              field.duration), (4, 1, 3, 3))
            result = dict(immediate=initial_hits, ally_hp=board.get_unit(ally.unit_id).current_hp)
            if repeat:
                board.perform_action({'type': 'end_turn'})
                self.settle(board)
                self.assertEqual(board.current_turn_unit().unit_id, cluster[0].unit_id)
                self.assertFalse(board.is_army_turn())
                self.assertEqual(field.duration, 3)
                self.assertEqual(check_hits(1), initial_hits)
                board.perform_action({'type': 'end_turn'})
                self.settle(board)
                self.assertEqual(field.duration, 3)
                result['after_first_enemy_turn'] = check_hits(2)
            return result

        record = dict(
            sparse_control=play(CatChoiceAudit.restore(raw), sparse, decoy_ids),
            friendly_fire_control=play(CatChoiceAudit.restore(raw), friendly, cluster_ids | {ally.unit_id}),
            manual=control,
            manual_result=play(CatChoiceAudit.restore(raw), control, cluster_ids, repeat=True),
        )
        standard = CatChoiceAudit.restore(raw)
        choice, chosen_actor = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record['standard_choice'] = choice
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((choice.get('type'), choice.get('skill_code'), getattr(chosen_actor, 'unit_id', None)),
                         ('skill', 'arrow_rain', king.unit_id))
        record['standard_result'] = play(standard, choice, cluster_ids, repeat=True)
        self.assertEqual(record['standard_result'], record['manual_result'])
        atomic_json(Path('outcome.json'), record)
