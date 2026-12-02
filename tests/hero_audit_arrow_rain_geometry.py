"""R167 箭雨的棋盘边缘、多格伤害和原区域回避。"""

from pathlib import Path
import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.arrow_king import ArrowRainField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ArrowRainGeometryAudit(Factory):
    @staticmethod
    def cast(actor, columns, rows):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='arrow_rain',
                    cells=[dict(x=x, y=y) for y in rows for x in columns])

    def rain_board(self, origin, pieces):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        actor = create_hero('excel_r167', 1)
        battle.add_unit(actor, core.Position(*origin))
        for unit, position in pieces:
            battle.add_unit(unit, core.Position(*position))
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 4
            unit.shields = 0
        battle.configure_turn_order([actor.unit_id, *(unit.unit_id for unit, _ in pieces)])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), actor)
        return battle, actor

    def edge_clips_only_at_the_board_and_checks_range_and_footprints(self):
        large, single, neighbor, distant = (create_hero('elite_soldier', 2) for _ in range(4))
        large.set_footprint_offsets(((0, 0), (0, 1)))
        pieces = [(large, (15, 3)), (single, (15, 5)), (neighbor, (13, 4)), (distant, (4, 13))]
        battle, actor = self.rain_board((4, 1), pieces)
        clipped = self.cast(actor, (14, 15), (3, 4, 5))
        interior = self.cast(actor, (12, 13), (3, 4, 5))
        beyond = self.cast(actor, (3, 4, 5), (12, 13, 14))
        edge_cells = battle.payload_positions(clipped, 'cells')
        edge_distances = [battle.unit_distance_to_cell(actor, cell) for cell in edge_cells]
        self.assertEqual((len(edge_cells), min(edge_distances), max(edge_distances)), (6, 10, 11))
        self.assertEqual(battle.unit_distance_to_cell(actor, large.position), 11)
        self.assertEqual(battle.unit_distance_to_cell(actor, single.position), 11)
        self.assertTrue(all(battle.unit_distance_to_cell(actor, cell) <= 10
                            for cell in battle.payload_positions(interior, 'cells')))
        self.assertTrue(all(battle.unit_distance_to_cell(actor, cell) > 10
                            for cell in battle.payload_positions(beyond, 'cells')))
        for invalid in (interior, beyond):
            with self.assertRaises(core.ActionError):
                battle.perform_action(invalid)
        skill = actor.get_skill('arrow_rain')
        self.assertEqual((skill.uses_this_battle, skill.cooldown_remaining), (0, 0))
        self.assertEqual([battle.unit_hit_count_for_cells(unit, edge_cells) for unit in (large, single)], [2, 1])

        record = dict(clipped=clipped, interior_rejected=interior, beyond_rejected=beyond,
                      edge_distances=edge_distances)
        try:
            battle.perform_action(clipped)
        except core.ActionError as exc:
            atomic_json(Path('outcome.json'), record | {'accepted': False, 'rejection': str(exc)})
            self.fail(f'触边的六格足够声明箭雨：{exc}')
        self.settle(battle)
        field, = (effect for effect in battle.field_effects if isinstance(effect, ArrowRainField))
        records = {unit.unit_id: dict(hp=unit.current_hp, slow_count=sum(s.name == '箭雨降速' for s in unit.statuses))
                   for unit, _ in pieces}
        atomic_json(Path('outcome.json'), record | {'accepted': True, 'settlement': records})
        self.assertEqual(set(field.affected_cells(battle)), set(edge_cells))
        self.assertEqual((actor.stat('attack'), large.stat('defense'), single.stat('defense')), (4, 4, 4))
        self.assertEqual((large.current_hp, single.current_hp), (7, 7.5))
        self.assertEqual((records[large.unit_id]['slow_count'], records[single.unit_id]['slow_count']), (1, 1))
        self.assertEqual((neighbor.current_hp, distant.current_hp), (8, 8))

    def declared_recipient_can_evade_outside_but_not_inside_the_rain(self):
        def evade(destination):
            evader = create_hero('excel_r162', 2)
            battle, actor = self.rain_board((2, 4), [(evader, (7, 4))])
            evader.current_mana = 1
            cast = self.cast(actor, (7, 8, 9), (4, 5, 6))
            area = set(battle.payload_positions(cast, 'cells'))
            battle.perform_action(cast)
            self.assertIsNotNone(battle.pending_chain)
            queued = battle.pending_chain.queued_action
            self.assertEqual((queued.payload.get('effect_code'), queued.target_unit_ids,
                              battle.pending_chain.current_unit_id()), ('arrow_rain_hit', [evader.unit_id], evader.unit_id))
            self.assertIn('evasion', {option.action_code for option in battle.pending_chain.options_by_unit[evader.unit_id]})
            self.assertEqual(evader.current_hp, 8)
            reaction = dict(type='chain_react', action_code='evasion', unit_id=evader.unit_id, **destination.to_dict())
            battle.perform_action(reaction)
            self.settle(battle)
            self.assertEqual((evader.position, evader.current_mana), (destination, 0.5))
            return dict(reaction=reaction, stays_in_area=evader.position in area, hp=evader.current_hp,
                        slowed=evader.has_status('箭雨降速'))

        outside = evade(core.Position(6, 4))
        inside = evade(core.Position(8, 4))
        atomic_json(Path('outcome.json'), dict(outside=outside, inside=inside))
        self.assertEqual((outside['stays_in_area'], outside['hp'], outside['slowed']), (False, 8, False))
        self.assertEqual((inside['stays_in_area'], inside['hp'], inside['slowed']), (True, 7.5, True))
