"""Play the Raider's common abilities on identical manual and standard-AI inputs."""

from pathlib import Path
import random

from hero_audit_raider import RaiderAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class RaiderShared(RaiderAudit):
    def common_board(self, *, enemy_first):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        raider = create_hero('excel_r145', 1)
        enemy = create_hero('excel_r031' if enemy_first else 'bard', 2)
        battle.add_unit(raider, core.Position(4, 4) if enemy_first else core.Position(4, 3))
        battle.add_unit(enemy, core.Position(5 if enemy_first else 7, 4))
        for i in range(28):
            soldier = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(soldier, core.Position(1 + i % 12, 12 + i // 12))
        first, second = (enemy, raider) if enemy_first else (raider, enemy)
        battle.configure_turn_order([first.unit_id, second.unit_id])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), first)
        return battle, raider, enemy

    def evade_fatal_basic(self):
        battle, raider, enemy = self.common_board(enemy_first=True)
        raider.current_hp, raider.current_mana = 0.25, 2
        enemy.base_stats.attack = 10
        initial = raider.position
        battle.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=raider.unit_id))
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), raider.unit_id)
        options = battle.reaction_snapshot_for(raider)['actions']
        offered = next(option for option in options if option['action_code'] == 'evasion')
        cells = offered['preview']['cells']
        self.assertIn(dict(x=4, y=5), cells)
        self.assertNotIn(initial.to_dict(), cells)
        self.assertNotIn(dict(x=4, y=6), cells)
        self.assertNotIn(enemy.position.to_dict(), cells)
        self.save_board(battle, raider, '正式敌方普攻已声明，突袭者仅0.25血且有可用回避')
        self.settle(battle)
        self.assertFalse(raider.alive)

        manual = self.restore()
        target = manual.get_unit(raider.unit_id)
        cast = dict(type='chain_react', unit_id=raider.unit_id, action_code='evasion', x=4, y=5)
        manual.perform_action(cast)
        self.settle(manual)
        self.assertEqual((target.current_hp, target.current_mana, target.position), (0.25, 1.5, core.Position(4, 5)))

        restored = self.restore()
        target = restored.get_unit(raider.unit_id)
        chosen = ai.choose_chain_reaction(restored, target, restored.reaction_snapshot_for(target)['actions'], 'standard')
        record = dict(manual=cast, manual_hp=0.25, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('action_code'), 'evasion')
        restored.perform_action(chosen)
        self.settle(restored)
        self.assertEqual((target.current_hp, target.current_mana), (0.25, 1.5))
        self.assertIn(target.position.to_dict(), cells)
        atomic_json(Path('outcome.json'), record | dict(standard_hp=target.current_hp, destination=target.position.to_dict()))

    def stealth_hide(self):
        battle, raider, enemy = self.common_board(enemy_first=False)
        raider.current_hp, raider.current_mana = 0.125, 3
        battle.perform_action(dict(type='move', unit_id=raider.unit_id, x=4, y=4))
        self.settle(battle)
        self.assertIn(raider.unit_id, battle.basic_attack_target_ids_for_payload(enemy))
        self.assertFalse(battle.unit_target_in_range_and_line(raider, enemy, raider.targeting_range()))
        self.save_board(battle, raider, '突袭者已移动、近乎阵亡且离弓敌三格，只在敌方普攻范围内')
        cast = dict(type='skill', unit_id=raider.unit_id, skill_code='stealth')
        self.hide(battle, raider, enemy, cast)
        restored = self.restore()
        chosen = self.free_action(restored)
        record = dict(manual=cast, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), 'stealth')
        self.hide(restored, restored.get_unit(raider.unit_id), restored.get_unit(enemy.unit_id), chosen)
        atomic_json(Path('outcome.json'), record | dict(attack_target_excluded=True, expires_after_attack=True))

    def hide(self, battle, raider, enemy, cast):
        before = raider.current_mana
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual(raider.current_mana, before - 1.5)
        self.assertTrue(raider.is_stealthed())
        self.assertNotIn(raider.unit_id, battle.basic_attack_target_ids_for_payload(enemy))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.perform_action(dict(type='move', unit_id=enemy.unit_id, x=5, y=4))
        self.settle(battle)
        self.assertNotIn(raider.unit_id, battle.basic_attack_target_ids_for_payload(enemy))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.perform_action(dict(type='attack', unit_id=raider.unit_id, target_unit_id=enemy.unit_id))
        self.settle(battle)
        self.assertFalse(raider.is_stealthed())

    def drain_when_empty(self):
        battle, raider, target = self.board(wager=False)
        target.max_health = target.current_hp = 8
        target.current_mana = 3
        raider.current_mana = 0
        wager = self.targeted(raider, 'raider_sphinx_claw', target)
        battle.perform_action(wager)
        self.settle(battle)
        for _ in range(2):
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
        self.assertFalse(raider.get_skill('raider_sphinx_claw').can_use(battle, raider, wager)[0])
        for action in (dict(type='move', unit_id=raider.unit_id, x=4, y=5),
                       dict(type='attack', unit_id=raider.unit_id, target_unit_id=target.unit_id),
                       self.targeted(raider, 'raider_dust_claw', target)):
            battle.perform_action(action)
            self.settle(battle)
        before = (raider.current_mana, target.current_mana)
        self.assertEqual(before, (0, 3))
        self.save_board(battle, raider, '突袭者零魔、动攻及尘埃之爪已用、斯芬克斯之爪尚在冷却，敌将有三魔')
        cast = self.targeted(raider, 'drain_mana', target)
        battle.perform_action(cast)
        self.settle(battle)
        expected = (raider.current_mana, target.current_mana)
        self.assertEqual(expected, (1, 2))
        self.assertFalse(raider.get_skill('drain_mana').can_use(battle, raider, cast)[0])
        restored = self.restore()
        chosen = self.free_action(restored)
        record = dict(manual=cast, manual_result=expected, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), 'drain_mana')
        self.assertEqual(chosen.get('target_unit_id'), target.unit_id)
        restored.perform_action(chosen)
        self.settle(restored)
        observed = (restored.get_unit(raider.unit_id).current_mana, restored.get_unit(target.unit_id).current_mana)
        self.assertEqual(observed, expected)
        atomic_json(Path('outcome.json'), record | dict(standard_result=observed))
