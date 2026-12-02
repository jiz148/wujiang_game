"""Preserve legal 30-unit opportunities for the contract and whirlwind."""
import gzip
from pathlib import Path
import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools import ai_stress_state as snapshots


class ContractChoice(Factory):
    def contact_board(self, enemy_cell):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=14, height=14)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        demon = create_hero('excel_r121', 1)
        ally = create_hero('elite_soldier', 1)
        enemy = create_hero('excel_r031', 2)
        battle.add_unit(demon, core.Position(4, 4))
        battle.add_unit(ally, core.Position(4, 3))
        battle.add_unit(enemy, enemy_cell)
        for i in range(27):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(unit, core.Position(1 + i % 12, 10 + i // 12))
        battle.configure_turn_order([unit.unit_id for unit in battle.all_units()])
        battle.start_battle()
        self.assertEqual(battle.active_turn_unit_id, demon.unit_id)
        return battle, demon, ally, enemy

    def close_ally(self):
        battle, demon, ally, _ = self.contact_board(core.Position(12, 4))
        ally.base_stats.attack = 4
        self.assertEqual(demon.get_skill('demon_contract').targets(battle, demon), [ally])
        self.save_board(battle, demon, '近处唯一可签约友将以普通攻击为主，对方均在交战区外',
                        partner=ally.unit_id)
        manual = dict(type='skill', unit_id=demon.unit_id, skill_code='demon_contract',
                      target_unit_id=ally.unit_id)
        result = self.sign_and_observe(battle, demon, ally, manual)
        self.assertEqual(result, dict(stat_deltas=[(1, 1), (1, 1)], caster_second_active_blocked=True))

        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        battle, uid, metadata, rng, ids = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        demon, ally = battle.get_unit(uid), battle.get_unit(metadata['partner'])
        chosen, _ = ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
        atomic_json(Path('contract.json'), dict(manual=manual, manual_result=result, standard_choice=chosen))
        self.assertEqual((chosen.get('skill_code'), chosen.get('target_unit_id')),
                         ('demon_contract', ally.unit_id))
        actual = self.sign_and_observe(battle, demon, ally, chosen)
        atomic_json(Path('contract.json'), dict(manual=manual, manual_result=result, standard_choice=chosen,
                                               standard_result=actual))
        self.assertEqual(actual, result)

    def sign_and_observe(self, battle, demon, ally, payload):
        before = [(unit.stat('attack'), unit.stat('defense')) for unit in (demon, ally)]
        self.assertTrue(demon.get_skill('demon_contract').can_use(battle, demon, payload)[0])
        battle.perform_action(payload)
        self.settle(battle)
        after = [(unit.stat('attack'), unit.stat('defense')) for unit in (demon, ally)]
        return dict(stat_deltas=[(a - x, d - y) for (a, d), (x, y) in zip(after, before)],
                    caster_second_active_blocked=not demon.get_skill('contract_release').can_use(battle, demon)[0])

    def third_cell(self):
        battle, demon, _, enemy = self.contact_board(core.Position(7, 4))
        skill = demon.get_skill('contract_whirlwind')
        expected_cells = {core.Position(x, 4) for x in (5, 6, 7)}
        matches = [pattern for pattern in skill.patterns(battle, demon) if set(pattern) == expected_cells]
        self.assertTrue(matches)
        cells = matches[0]
        self.save_board(battle, demon, '敌将在旋风第三格，前两格无遮拦且无友伤', target=enemy.unit_id)
        hp = enemy.current_hp
        battle.perform_action(dict(type='skill', unit_id=demon.unit_id, skill_code=skill.code,
                                   cells=[cell.to_dict() for cell in cells]))
        self.settle(battle)
        self.assertLess(enemy.current_hp, hp)
        atomic_json(Path('whirlwind.json'), dict(hp_before=hp, hp_after=enemy.current_hp,
                                                selected_cells=[cell.to_dict() for cell in cells]))
