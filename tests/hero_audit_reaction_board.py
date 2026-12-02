"""A 30-unit reaction opportunity without global rules supplied by random background heroes."""
import gzip
import hashlib
from pathlib import Path
import random
import unittest

from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools.ai_stress_fixtures import entry_position_allowed, skill_inventory


class IncomingAttack(unittest.TestCase):
    def prepare(self):
        spec = self.audit_spec
        battle = core.Battle(width=24, height=24)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(spec['seed'])
        enemy_skill = spec.get('incoming_skill')
        hero, attacker = create_hero(spec['hero'], 1), create_hero('n' if enemy_skill else 'elite_soldier', 2)
        battle.add_unit(hero, core.Position(4, 4))
        starts = [c.offset(dx, dy) for c in battle.unit_cells(hero) for dx, dy in ((-1,0),(0,-1),(1,0),(0,1))]
        cell = next((p for p in starts if entry_position_allowed(battle, attacker, p)), None)
        if cell is None:
            self.skipTest('受测单位周围没有合法攻击起点')
        battle.add_unit(attacker, cell)
        units = [attacker, hero]
        for i in range(2, spec['units']):
            unit = create_hero('elite_soldier', 1 if i % 2 == 0 else 2)
            battle.add_unit(unit, core.Position(9 + 2 * (i % 7), 7 + 2 * (i // 7)))
            units.append(unit)
        battle.configure_turn_order([u.unit_id for u in units])
        battle.start_battle()
        if battle.current_turn_unit() is not attacker:
            self.skipTest('入场机制改变了进攻行动者')
        if enemy_skill:
            footprint = set(battle.unit_cells(hero))
            skill = attacker.get_skill(enemy_skill)
            area = next((cells for cells in skill.patterns(battle, attacker) if footprint.intersection(cells)), None)
            if not area:
                self.skipTest('未找到覆盖本将的合法敌方技能选区')
            action = dict(type='skill', unit_id=attacker.unit_id, skill_code=enemy_skill, cells=[p.to_dict() for p in area])
        else:
            action = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=hero.unit_id, **hero.position.to_dict())
        try:
            battle.perform_action(action)
        except core.ActionError as exc:
            self.skipTest('真实来袭未能声明：' + str(exc))
        for _ in range(len(battle.units) * 2):
            chain = battle.pending_chain
            if chain is None:
                self.skipTest('正式来袭已结算，本人无可选反应')
            if chain.current_unit_id() == hero.unit_id:
                break
            battle.perform_action({'type':'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), hero.unit_id)
        options = battle.reaction_snapshot_for(hero)['actions']
        self.assertTrue(options)
        metadata = dict(actor_name=hero.name, actor_code=hero.hero_code, requested_units=spec['units'],
                        actual_units=len(battle.units), skills=skill_inventory(hero),
                        layout='N正式穿刺，28名精兵分置远端' if enemy_skill else '相邻精兵正式普攻，28名精兵分置远端',
                        declared_action=action,
                        offered=[o['action_code'] for o in options])
        ids = core._id_counter.peek(), base._unit_counter.peek()
        raw = snapshots.dumps((battle, hero.unit_id, metadata, random.getstate(), ids))
        Path('incoming.pkl.gz').write_bytes(gzip.compress(raw, mtime=0))
        atomic_json(Path('incoming.json'), metadata | dict(input_sha256=hashlib.sha256(raw).hexdigest()))
