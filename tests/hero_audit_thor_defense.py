"""Verify Thor's free defensive reactions and the actual lightning lock turn."""
import gzip
from pathlib import Path
import random
import time

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools import ai_stress_state as snapshots


class ThorDefenseAudit(Factory):
    def lightning_locks_next_turn(self):
        battle = core.Battle(width=12, height=12)
        thor, enemy = create_hero('excel_r143', 1), create_hero('excel_r143', 2)
        enemy.attribute = '水'
        enemy.base_stats.defense = 5
        battle.add_unit(thor, core.Position(4, 4))
        battle.add_unit(enemy, core.Position(5, 4))
        battle.configure_turn_order([thor.unit_id, enemy.unit_id])
        battle.start_battle()
        battle.perform_action(dict(type='skill', unit_id=thor.unit_id, skill_code='thor_destroy_lightning',
                                   cells=[dict(x=x, y=4) for x in range(5, 10)]))
        self.settle(battle)
        self.assertTrue(enemy.alive and enemy.has_status('毁灭电击'))
        self.assertTrue(battle.unit_can_use_block_counter(enemy))
        battle.perform_action(dict(type='end_turn'))
        self.assertEqual(battle.active_turn_unit_id, enemy.unit_id)
        self.assertTrue(enemy.cannot_attack and enemy.cannot_move and enemy.cannot_use_skills)
        self.assertFalse(battle.unit_can_use_block_counter(enemy))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=thor.unit_id))
        battle.perform_action(dict(type='end_turn'))
        self.assertFalse(enemy.has_status('毁灭电击'))
        self.assertFalse(enemy.cannot_attack or enemy.cannot_move or enemy.cannot_use_skills)
        self.assertTrue(battle.unit_can_use_block_counter(enemy))

    def block_counter_and_free_choice(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=14, height=14)
        battle.chess_rng = random.Random(seed)
        thor, attacker = create_hero('excel_r143', 1), create_hero('elite_soldier', 2)
        battle.add_unit(attacker, core.Position(5, 4))
        battle.add_unit(thor, core.Position(4, 4))
        for i in range(28):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(unit, core.Position(1 + i % 12, 10 + i // 12))
        battle.configure_turn_order([unit.unit_id for unit in battle.all_units()])
        battle.start_battle()
        attacker.current_hp = 0.125
        attacker.base_stats.attack = thor.stat('defense')
        thor.current_hp, thor.current_mana = 0.4, 0
        battle.perform_action(dict(type='attack', unit_id=attacker.unit_id, target_unit_id=thor.unit_id))
        self.assertIsNotNone(battle.pending_chain)
        self.save_board(battle, thor, '贴身残血敌人的普攻将击倒零魔托尔，有免费格挡与反击窗口', attacker=attacker.unit_id)
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())

        manual_block = dict(type='chain_react', unit_id=thor.unit_id, action_code='block')
        battle.perform_action(manual_block)
        self.settle(battle)
        block_hp = thor.current_hp
        self.assertAlmostEqual(block_hp, 0.15)
        self.assertTrue(attacker.alive)
        self.assertEqual(thor.current_mana, 0)
        self.assertFalse(thor.has_status('格挡'))

        manual_counter = dict(type='chain_react', unit_id=thor.unit_id, action_code='counter')
        restored, actor, foe = self.restore(raw)
        restored.perform_action(manual_counter)
        self.settle(restored)
        self.assertFalse(foe.alive)
        self.assertEqual(actor.current_mana, 1)

        restored, actor, foe = self.restore(raw)
        options = restored.reaction_snapshot_for(actor)['actions']
        wall, cpu = time.perf_counter(), time.process_time()
        action = ai.choose_chain_reaction(restored, actor, options, 'standard')
        self.assertIsNotNone(action)
        self.assertIn(action.get('action_code'), ('block', 'counter'))
        restored.perform_action(action)
        self.settle(restored)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertTrue(actor.alive)
        self.assertGreaterEqual(actor.current_hp, block_hp)
        self.assertEqual(actor.current_mana, 0 if foe.alive else 1)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
                                               action=action, before=dict(hp=0.4,mana=0),
                                               after=dict(hp=actor.current_hp,mana=actor.current_mana, attacker_alive=foe.alive),
                                               selection='正式普攻连锁中的标准AI免费防御及真实结算',
                                               samples_wall_cpu_ms=[sample]))

    @staticmethod
    def restore(raw):
        battle, uid, info, rng, ids = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        return battle, battle.get_unit(uid), battle.get_unit(info['attacker'])
