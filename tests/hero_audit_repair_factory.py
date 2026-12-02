"""R222 repair and ion-shield opportunities. Each uses a real declaration and a 30-unit board."""
import gzip
import hashlib
import random
from pathlib import Path
import unittest

from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools.ai_stress_fixtures import skill_inventory
from wujiang.tools import ai_stress_state as snapshots


class Factory(unittest.TestCase):
    def board(self, reacting=False):
        random.seed(self.audit_spec['seed'])
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(self.audit_spec['seed'])
        factory, ally, attacker = create_hero('excel_r222', 1), create_hero('elite_soldier', 1), create_hero('n', 2)
        battle.add_unit(factory, core.Position(4, 2))
        battle.add_unit(ally, core.Position(3, 2))
        battle.add_unit(attacker, core.Position(2, 2) if reacting else core.Position(13, 4))
        for i in range(27):
            background = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(background, core.Position(1 + i % 12, 12 + i // 12))
        return battle, factory, ally, attacker

    def save_board(self, battle, actor, label, **detail):
        live = [u for u in battle.all_units() if u.position is not None and u.alive and not u.banished]
        self.assertEqual(len(live), 30)
        metadata = dict(actor_name=actor.name, actor_code=actor.hero_code, skills=skill_inventory(actor),
                        requested_units=30, actual_units=len(live), layout=label, **detail)
        ids = core._id_counter.peek(), base._unit_counter.peek()
        raw = snapshots.dumps((battle, actor.unit_id, metadata, random.getstate(), ids))
        Path('opportunity.pkl.gz').write_bytes(gzip.compress(raw, mtime=0))
        atomic_json(Path('opportunity.json'), metadata | dict(input_sha256=hashlib.sha256(raw).hexdigest()))

    def repair(self):
        battle, actor, _, _ = self.board()
        casualties = [create_hero(code, side) for code, side in [('excel_r221', 1), ('excel_r221', 2),
                                                                 ('bard', 1), ('excel_r221', 1), ('excel_r221', 1)]]
        friendly, enemy, _, summon, clone = casualties
        summon.is_summon = True
        clone.is_clone = True
        for i, body in enumerate(casualties):
            battle.add_unit(body, core.Position(2 * i, 8))
        battle.configure_turn_order([actor.unit_id, *(u.unit_id for u in battle.all_units() if u is not actor)])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), actor)
        for body in casualties:
            battle.resolve_damage(core.DamageContext(source=None, target=body, attack_power=0, raw_damage=99,
                                  is_skill=False, from_field_effect=True, action_name='维修对照：受体真正阵亡'))
        repair = actor.get_skill('electronic_repair')
        self.assertEqual({u.unit_id for u in repair.destroyed_candidates(battle)}, {friendly.unit_id, enemy.unit_id})
        choices = repair.legal_destinations(battle, actor, friendly)
        self.assertTrue(choices)
        self.assertNotIn(actor.position, choices)
        self.save_board(battle, actor, '己方和对方各有一名已破坏的机甲真武将', ally=friendly.unit_id, enemy=enemy.unit_id)
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code=repair.code,
                                   revive_unit_id=friendly.unit_id, **choices[0].to_dict()))
        self.settle(battle)
        self.assertIs(battle.get_unit(friendly.unit_id), friendly)
        self.assertEqual(friendly.position, choices[0])
        self.assertEqual((friendly.player_id, friendly.current_hp, friendly.current_mana),
                         (1, friendly.max_health, friendly.max_mana()))
        self.assertFalse(enemy.alive)
        self.assertEqual(repair.uses_this_turn, 1)
        self.assertFalse(repair.can_use(battle, actor)[0])

    def settle(self, battle):
        for _ in range(96):
            if battle.pending_chain is not None:
                battle.perform_action({'type': 'chain_skip'})
            elif battle.pending_damage_choice is not None:
                battle.perform_action(ai.choose_damage_choice_action(battle))
            else:
                return
        self.fail('连锁未在96次响应内结束')

    def free_repair(self):
        spec = self.audit_spec
        raw = gzip.decompress(Path(spec['board_file']).read_bytes())
        self.assertEqual(hashlib.sha256(raw).hexdigest(), spec['board_sha256'])
        battle, uid, metadata, rng, ids = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        for _ in range(6):
            action, _ = ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
            print('标准 AI', action, flush=True)
            battle.perform_action(action)
            self.settle(battle)
            if action.get('skill_code') == 'electronic_repair' or action['type'] == 'end_turn':
                break
        self.assertEqual(action.get('revive_unit_id'), metadata['ally'])
        self.assertEqual(battle.get_unit(metadata['ally']).player_id, 1)
        self.assertNotIn(metadata['enemy'], battle.units)

    def incoming(self):
        battle, actor, ally, attacker = self.board(reacting=True)
        battle.configure_turn_order([attacker.unit_id, actor.unit_id, *(u.unit_id for u in battle.all_units()
                                                                      if u not in (actor, attacker))])
        battle.start_battle()
        actor.base_stats.defense = ally.base_stats.defense = 1
        battle.perform_action(dict(type='skill', unit_id=attacker.unit_id, skill_code='pierce',
                                   cells=[core.Position(x, 2).to_dict() for x in (3, 4)]))
        for _ in range(60):
            if not battle.pending_chain or battle.pending_chain.current_unit_id() == actor.unit_id:
                break
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(set(battle.pending_chain.queued_action.target_unit_ids), {actor.unit_id, ally.unit_id})
        options = battle.reaction_snapshot_for(actor)['actions']
        self.assertTrue(any(option['action_code'] == 'ion_shield' for option in options))
        self.save_board(battle, actor, '敌方正式穿刺同时命中工厂及邻格友军', targets=[actor.unit_id, ally.unit_id])

    def shield_limits(self):
        battle, actor, ally, attacker = self.board(reacting=True)
        battle.configure_turn_order([attacker.unit_id, actor.unit_id, *(u.unit_id for u in battle.all_units()
                                                                      if u not in (actor, attacker))])
        battle.start_battle()
        for unit in (actor, ally):
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 1
        attacker.base_stats.mana = 4
        attacker.current_mana = attacker.max_mana()
        mana = actor.current_mana
        shield = actor.get_skill('ion_shield')
        self.assertEqual(shield.chain_speed, 2)
        positions = [core.Position(x, 2).to_dict() for x in (3, 4)]
        for count, targets in enumerate(([actor], [actor, ally]), start=1):
            ally_hp = ally.current_hp
            battle.perform_action(dict(type='skill', unit_id=attacker.unit_id, skill_code='pierce', cells=positions))
            for _ in range(64):
                if not battle.pending_chain or battle.pending_chain.current_unit_id() == actor.unit_id:
                    break
                battle.perform_action(dict(type='chain_skip'))
            self.assertIsNotNone(battle.pending_chain)
            self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
            battle.perform_action(dict(type='chain_react', unit_id=actor.unit_id, action_code=shield.code,
                                       target_unit_ids=[u.unit_id for u in targets]))
            self.settle(battle)
            self.assertEqual(actor.current_hp, 8)
            if ally in targets:
                self.assertEqual(ally.current_hp, ally_hp)
            else:
                self.assertLess(ally.current_hp, ally_hp)
            self.assertEqual((actor.current_mana, shield.uses_this_turn), (mana, count))
            self.assertEqual((actor.total_shields(), ally.total_shields()), (0, 0))
        ally_hp = ally.current_hp
        battle.perform_action(dict(type='attack', unit_id=attacker.unit_id, target_unit_id=ally.unit_id))
        for _ in range(64):
            if not battle.pending_chain:
                break
            if battle.pending_chain.current_unit_id() == actor.unit_id:
                options = battle.reaction_snapshot_for(actor)['actions']
                self.assertNotIn(shield.code, [option['action_code'] for option in options])
            battle.perform_action(dict(type='chain_skip'))
        self.settle(battle)
        self.assertLess(ally.current_hp, ally_hp)
        self.assertEqual(shield.uses_this_turn, 2)
        battle.perform_action(dict(type='end_turn', unit_id=attacker.unit_id))
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual(shield.uses_this_turn, 0)
