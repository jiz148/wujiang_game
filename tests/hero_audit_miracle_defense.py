"""A real shielded declaration and an independent repeated area attack."""

from pathlib import Path
import random
import time

from hero_audit_miracle_choices import MiracleChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MiracleDefense(MiracleChoices):
    def light_wall_and_focus(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        attacker, mage, ally = (create_hero('n', 2), create_hero('excel_r146', 1),
                               create_hero('elite_soldier', 1))
        for unit, cell in ((attacker, core.Position(3, 4)), (mage, core.Position(4, 4)),
                           (ally, core.Position(5, 4))):
            battle.add_unit(unit, cell)
        for i in range(27):
            background = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(background, core.Position(1 + i % 12, 12 + i // 12))
        battle.configure_turn_order([attacker.unit_id, mage.unit_id, ally.unit_id])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), attacker)
        mage.current_mana, mage.current_hp = 2, 0.25
        attacker.current_mana = attacker.max_mana()
        attacker.base_stats.attack = 10
        ally.max_health = ally.current_hp = 12
        attack = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=mage.unit_id)
        actual_units = len(battle.all_units())

        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(attack)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), mage.unit_id)
        self.assertIn('light_wall', [action['action_code'] for action in battle.reaction_snapshot_for(mage)['actions']])
        self.save_board(battle, mage, '正式敌方致命普攻打开光墙窗口，本次声明已记录奇迹防线')
        self.settle(battle)
        self.assertFalse(mage.alive)

        manual = self.restore()
        protected = manual.get_unit(mage.unit_id)
        cast = dict(type='chain_react', unit_id=mage.unit_id, action_code='light_wall', target_unit_ids=[mage.unit_id])
        manual.perform_action(cast)
        self.settle(manual)
        self.assertEqual((protected.current_hp, protected.current_mana, protected.temporary_shields), (0.25, 1, 0))

        restored = self.restore()
        protected, enemy, friend = (restored.get_unit(uid) for uid in (mage.unit_id, attacker.unit_id, ally.unit_id))
        options = restored.reaction_snapshot_for(protected)['actions']
        chosen = ai.choose_chain_reaction(restored, protected, options, 'standard')
        record = dict(first_attack=attack, manual=cast, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('action_code'), 'light_wall')
        restored.perform_action(chosen)
        self.settle(restored)
        self.assertEqual((protected.current_hp, protected.current_mana, protected.temporary_shields), (0.25, 1, 0))

        line = dict(type='skill', unit_id=enemy.unit_id, skill_code='pierce', cells=[dict(x=x, y=4) for x in (4, 5)])
        restored.perform_action(line)
        self.settle(restored)
        self.assertEqual(protected.current_hp, 0.25)
        self.assertLess(friend.current_hp, 12)
        first_turn = restored.turn_number
        for _ in range(3):
            restored.perform_action(dict(type='end_turn'))
            self.settle(restored)
        self.assertGreater(restored.turn_number, first_turn)
        self.assertIs(restored.current_turn_unit(), enemy)
        self.assertIn(protected.unit_id, restored.basic_attack_target_ids_for_payload(enemy))
        restored.perform_action(attack)
        self.settle(restored)
        self.assertFalse(protected.alive)
        atomic_json(Path('outcome.json'), record | dict(protected_from_repeated_line=True, ally_hit=True,
                                                       next_turn_legal_attack_killed=True))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units, action=attack,
            selection='正式普攻声明触发奇迹防线', target=mage.unit_id, samples_wall_cpu_ms=[sample],
            verified_components=['MiracleFocusTrait']))
