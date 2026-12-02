"""Formal R166 Electric Wind declaration and recipient checks."""

from pathlib import Path
import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MoveEntrantAfterEvasion(core.Trait):
    def __init__(self, entrant, evader):
        super().__init__('电风审计连锁位移')
        self.entrant_id = entrant.unit_id
        self.evader_id = evader.unit_id
        self.destination = evader.position
        self.record = None

    def on_chain_reaction_resolved(self, battle, declared_action, reaction):
        if (declared_action.payload.get('skill_code') != 'electric_wind'
                or reaction.payload.get('action_code') != 'evasion' or reaction.actor_id != self.evader_id):
            return
        entrant = battle.get_unit(self.entrant_id)
        evader = battle.get_unit(self.evader_id)
        move = battle.move_unit(entrant, self.destination, via_skill=True, forced=True,
                                triggered_by_reaction=True, straight_only=True, max_distance=1)
        self.record = dict(start=move.start.to_dict(), end=entrant.position.to_dict(),
                           cancelled=move.cancelled, evader_position=evader.position.to_dict(),
                           before_wind_hp=entrant.current_hp, before_wind_sealed=entrant.has_status('电风'))


class WindDamageTrace(core.BattleFieldEffect):
    def __init__(self):
        super().__init__('电风审计实际受体')
        self.hits = []

    def on_after_damage(self, battle, ctx):
        if ctx.action_name == '电风' and ctx.actual_damage > 0:
            self.hits.append((ctx.target.unit_id, ctx.area_cell_hits, ctx.actual_damage))


class ElectricRecipientsAudit(Factory):
    def wind_board(self, pieces):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=12, height=12)
        battle.chess_rng = random.Random(seed)
        actor = create_hero('excel_r166', 1)
        battle.add_unit(actor, core.Position(3, 5))
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
            unit.max_health = unit.current_hp = 5
            unit.base_stats.defense = 4
            unit.shields = 0
        battle.configure_turn_order([actor.unit_id, *(unit.unit_id for unit, _, _ in pieces)])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertTrue(all(unit.current_hp == 5 and not unit.has_status('电风') for unit, _, _ in pieces))
        battle.perform_action(dict(type='move', unit_id=actor.unit_id, x=5, y=5))
        self.settle(battle)
        self.assertEqual(actor.position, core.Position(5, 5))
        cells = [dict(x=x, y=y) for x in (6, 7) for y in (4, 5, 6)]
        action = dict(type='skill', unit_id=actor.unit_id, skill_code='electric_wind', cells=cells)
        return battle, actor, action

    def evader_leaves_declared_area(self):
        self.resolve_evasion(with_entrant=False)

    def late_entrant_is_excluded(self):
        self.resolve_evasion(with_entrant=True)

    def resolve_evasion(self, *, with_entrant):
        evader, witness, entrant = (create_hero(code, 2) for code in ('excel_r162', 'bard', 'bard'))
        battle, actor, action = self.wind_board([(evader, 7, 4), (witness, 7, 5), (entrant, 8, 5)])
        evader.current_mana = 1
        battle.perform_action(action)
        self.assertIsNotNone(battle.pending_chain)
        declared = battle.pending_chain.queued_action
        self.assertCountEqual(declared.target_unit_ids, (evader.unit_id, witness.unit_id))
        self.assertCountEqual(declared.target_cells, [core.Position(**cell) for cell in action['cells']])
        for _ in range(8):
            if battle.pending_chain is None or battle.pending_chain.current_unit_id() == evader.unit_id:
                break
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), evader.unit_id)
        self.assertIn('evasion', {option.action_code for option in battle.pending_chain.options_by_unit[evader.unit_id]})
        observer = None
        if with_entrant:
            # Use the completed-reaction hook and real forced movement to
            # isolate the late arrival from any specific hero's extra skill.
            observer = MoveEntrantAfterEvasion(entrant, evader).bind(actor)
            actor.traits.append(observer)
        dodge = dict(type='chain_react', action_code='evasion', unit_id=evader.unit_id, x=8, y=4)
        battle.perform_action(dodge)
        self.settle(battle)
        self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (core.Position(8, 4), 5, 0.5))
        self.assertFalse(evader.has_status('电风'))
        self.assertEqual((witness.current_hp, witness.get_status('电风').duration), (4.75, 2))
        atomic_json(Path('outcome.json'), dict(action=action, reaction=dodge,
                    declared_recipients=list(declared.target_unit_ids),
                    movement=observer.record if observer is not None else None,
                    evader_hp=evader.current_hp, witness_hp=witness.current_hp,
                    entrant_hp=entrant.current_hp, entrant_sealed=entrant.has_status('电风')))
        if with_entrant:
            self.assertEqual(observer.record, dict(start=dict(x=8, y=5), end=dict(x=7, y=4),
                             cancelled=False, evader_position=dict(x=8, y=4), before_wind_hp=5, before_wind_sealed=False))
        else:
            self.assertEqual(entrant.position, core.Position(8, 5))
        self.assertEqual((entrant.current_hp, entrant.has_status('电风')), (5, False))

    def multi_cell_recipient_is_resolved_once(self):
        large, single = (create_hero('bard', side) for side in (1, 2))
        large.set_footprint_offsets(((0, 0), (0, 1)))
        battle, actor, action = self.wind_board([(large, 7, 4), (single, 7, 6)])
        cells = [core.Position(**cell) for cell in action['cells']]
        self.assertEqual(actor.stat('attack'), 3)
        self.assertEqual([battle.unit_hit_count_for_cells(unit, cells) for unit in (large, single)], [2, 1])
        self.assertCountEqual(battle.build_queued_action(action).target_unit_ids, (large.unit_id, single.unit_id))
        trace = WindDamageTrace()
        battle.add_field_effect(trace)
        battle.perform_action(action)
        self.settle(battle)
        atomic_json(Path('outcome.json'), dict(action=action, hits=trace.hits, friendly_large_hp=large.current_hp,
                    enemy_single_hp=single.current_hp, status_counts=[sum(s.name == '电风' for s in unit.statuses)
                                                                     for unit in (large, single)]))
        self.assertCountEqual(trace.hits, [(large.unit_id, 2, 0.5), (single.unit_id, 1, 0.25)])
        self.assertEqual((large.current_hp, single.current_hp), (4.5, 4.75))
        for unit in (large, single):
            self.assertEqual([s.duration for s in unit.statuses if s.name == '电风'], [2])
