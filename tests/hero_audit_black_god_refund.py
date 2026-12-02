"""R164 destruction refunds after two actual six-clone summons."""

import random
import time
from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BlackGodRefundAudit(GreatGodChoices):
    def clone_deaths_roll_and_refund_only_their_source(self):
        owner = create_hero('excel_r164', 1)
        ally = create_hero('excel_r164', 1)
        enemy = create_hero('bard', 2)
        enemy.base_stats.attack = 10
        enemy.base_attack_actions_per_turn = 3
        battle = self.refund_board(owner, ally, enemy)
        left = self.summon(battle, owner, [(7, 4), (6, 5), (7, 6), (5, 3), (5, 7), (4, 8)])
        self.advance(battle, ally)
        right = self.summon(battle, ally, [(8, 5), (9, 4), (9, 6), (10, 3), (11, 4), (11, 6)])
        self.advance(battle, enemy)
        units_at_trigger = len(battle.all_units())
        self.assertEqual(units_at_trigger, 30)
        self.assertEqual((owner.max_mana(), ally.max_mana()), (5, 5))
        owner.current_mana, ally.current_mana = 1, 4.5

        # Reset only before the first and third attacks. The second destruction
        # uses the very next draw from the actual engine's random stream.
        seed = self.audit_spec['seed']
        self.assertEqual(seed, 1)
        random.seed(seed)
        expected_rng = random.Random(seed)
        hit = self.destroy(battle, enemy, left[7, 4], expected_rng, expected_hit=True)
        self.assertEqual((owner.current_mana, ally.current_mana), (2.5, 4.5))
        hit['owner_mana_after'], hit['other_owner_mana_after'] = owner.current_mana, ally.current_mana
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=units_at_trigger, seed=seed,
            selection='敌方正式普攻击破第一具分身并触发返魔',
            verified_components=['BlackGodCloneManaTrait'], samples_wall_cpu_ms=[hit['wall_cpu_ms']],
            action=hit['action'], candidate_count=None, before=dict(owner=1, other_owner=4.5),
            after=dict(owner=owner.current_mana, other_owner=ally.current_mana,
                       actual_units=len(battle.all_units())), draw=hit['draw'],
        ))

        miss = self.destroy(battle, enemy, left[6, 5], expected_rng, expected_hit=False)
        self.assertEqual((owner.current_mana, ally.current_mana), (2.5, 4.5))
        miss['owner_mana_after'], miss['other_owner_mana_after'] = owner.current_mana, ally.current_mana

        random.seed(seed)
        expected_rng.seed(seed)
        capped = self.destroy(battle, enemy, right[8, 5], expected_rng, expected_hit=True)
        self.assertEqual((owner.current_mana, ally.current_mana), (2.5, 5))
        capped['owner_mana_after'], capped['other_owner_mana_after'] = owner.current_mana, ally.current_mana
        self.assertEqual((len(battle.all_units()), enemy.attacks_used), (27, 3))
        self.assertIsNone(battle.winner)
        atomic_json(Path('outcome.json'), dict(
            seed=seed, initial_units=18, units_at_trigger=units_at_trigger,
            owner_id=owner.unit_id, other_owner_id=ally.unit_id, cap=ally.max_mana(),
            hit=hit, miss=miss, capped_other_source_hit=capped,
        ))

    def refund_board(self, owner, ally, enemy):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        battle.add_unit(owner, core.Position(4, 5))
        battle.add_unit(ally, core.Position(10, 5))
        battle.add_unit(enemy, core.Position(7, 5))
        for index in range(15):
            soldier = create_hero('elite_soldier', 1 + index % 2)
            battle.add_unit(soldier, core.Position(1 + index % 13, 12 + index // 13))
        battle.configure_turn_order([unit.unit_id for unit in (owner, ally, enemy)])
        battle.start_battle()
        self.assertEqual(len(battle.all_units()), 18)
        return battle

    def summon(self, battle, source, cells):
        # Seed 2 selects the legal no-swap branch, keeping the attack lines
        # fixed while the summon still goes through normal declaration.
        random.seed(2)
        battle.chess_rng.seed(2)
        origin, before = source.position, source.current_mana
        action = dict(type='skill', unit_id=source.unit_id, skill_code='black_god_split',
                      cells=[dict(x=x, y=y) for x, y in cells])
        battle.perform_action(action)
        self.settle(battle)
        copies = {(unit.position.x, unit.position.y): unit for unit in battle.all_units()
                  if getattr(unit, 'black_god_source_id', None) == source.unit_id}
        self.assertEqual(set(copies), set(cells))
        self.assertTrue(all(unit.summoner_id == source.unit_id for unit in copies.values()))
        self.assertEqual((source.position, source.current_mana), (origin, before - 1.5))
        return copies

    def destroy(self, battle, enemy, copy, expected_rng, *, expected_hit):
        self.assertTrue(copy.alive)
        self.assertTrue(battle.unit_target_in_range_and_line(enemy, copy, enemy.targeting_range()))
        draw = expected_rng.random()
        self.assertEqual(draw < 1 / 6, expected_hit)
        action = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=copy.unit_id)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(action)
        self.settle(battle)
        wall_cpu_ms = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertFalse(copy.alive)
        self.assertNotIn(copy.unit_id, battle.units)
        self.assertIn(copy, battle.destroyed_units)
        self.assertTrue(random.getstate() == expected_rng.getstate(), '每具正式击破的分身只消耗一次随机抽取')
        return dict(action=action, source_id=copy.summoner_id, draw=draw, wall_cpu_ms=wall_cpu_ms)
