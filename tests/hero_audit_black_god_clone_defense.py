"""R164 ordinary decoy defenses and linked current health."""

from pathlib import Path
import random
from random import Random

from hero_audit_black_god_refund import BlackGodRefundAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BlackGodCloneDefenseAudit(BlackGodRefundAudit):
    def effective_skill_breaks_clone_but_shield_protects_it_and_health_follows_source(self):
        actor, enemy = (create_hero('excel_r164', side) for side in (1, 2))
        enemy.base_stats.attack = 1
        battle = core.Battle(width=12, height=10)
        battle.chess_rng = Random(self.audit_spec['seed'])
        battle.add_unit(actor, core.Position(4, 5))
        battle.add_unit(enemy, core.Position(7, 5))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_battle()
        clones = self.summon(battle, actor, [(6, 5), (5, 4), (5, 6), (3, 4), (3, 6), (4, 7)])
        decoy = clones[6, 5]
        self.advance(battle, enemy)
        decoy.shields = 1
        mana_before = decoy.current_mana
        drain = dict(type='skill', unit_id=enemy.unit_id, skill_code='drain_mana', target_unit_id=decoy.unit_id)
        battle.perform_action(drain)
        self.settle(battle)
        self.assertEqual((decoy.alive, decoy.total_shields(), decoy.current_mana), (True, 0, mana_before))

        self.advance(battle, actor)
        self.advance(battle, enemy)
        actor.current_mana = 1
        enemy.current_mana = 1
        random.seed(1)
        expected_rng = Random(1)
        self.assertLess(expected_rng.random(), 1 / 6)
        hp_before = actor.current_hp
        before_logs = len(battle.logs)
        battle.perform_action(drain)
        self.settle(battle)
        self.assertNotIn(decoy.unit_id, battle.units)
        self.assertEqual((enemy.current_mana, actor.current_mana, actor.current_hp), (1, 2.5, hp_before))
        self.assertTrue(random.getstate() == expected_rng.getstate())
        self.assertTrue(any('分身受到【吸魔】技能效果而消散' in line for line in battle.logs[before_logs:]))
        self.assertEqual(sum(unit.alive for unit in clones.values()), 5)

        attack = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=actor.unit_id)
        battle.perform_action(attack)
        self.settle(battle)
        self.assertGreater(actor.current_hp, 0)
        self.assertLess(actor.current_hp, hp_before)
        self.assertTrue(all(unit.alive and unit.current_hp == actor.current_hp
                            for unit in clones.values() if unit is not decoy))
        atomic_json(Path('outcome.json'), dict(drain=drain, attack=attack, defeated_clone=decoy.unit_id,
                    source_before=hp_before, source_after=actor.current_hp, surviving_clones=5, source_mana=2.5))
