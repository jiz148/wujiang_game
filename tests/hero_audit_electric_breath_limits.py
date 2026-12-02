"""R166 远程龙息的范、边缘、当前攻和本人轮次数。"""

from pathlib import Path
import random

from hero_audit_electric_common import ElectricCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ElectricBreathLimits(ElectricCommonAudit):
    def edge_current_attack_and_owner_turn_limit(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        actor = create_hero('excel_r166', 1)
        target, neighbor, far = (create_hero('elite_soldier', 2) for _ in range(3))
        battle = core.Battle(width=12, height=10)
        battle.fast_ai_simulation = True
        battle.chess_rng = random.Random(seed)
        for unit, position in ((actor, (4, 5)), (target, (0, 5)), (neighbor, (0, 6)), (far, (9, 5))):
            battle.add_unit(unit, core.Position(*position))
        for unit in (target, neighbor, far):
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 4
            unit.shields = 0
        battle.configure_turn_order([unit.unit_id for unit in (actor, target, neighbor, far)])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual((actor.targeting_range(), actor.stat('attack'), actor.max_mana()), (4, 3, 4))
        self.assertFalse(any(unit.has_status('电风') for unit in (target, neighbor, far)))

        breath = actor.get_skill('remote_dragon_breath')
        edge = self.skill(actor, breath.code, cells=[dict(x=0, y=y) for y in (4, 5)])
        interior = self.skill(actor, breath.code, cells=[dict(x=1, y=y) for y in (4, 5)])
        beyond = self.skill(actor, breath.code, cells=[dict(x=x, y=y) for x in (9, 10) for y in (4, 5)])
        self.assertEqual(battle.unit_distance_to_cell(actor, target.position), 4)
        self.assertTrue(all(battle.unit_distance_to_cell(actor, core.Position(**cell)) > 4
                            for cell in beyond['cells']))
        actor.current_mana = 1.5
        with self.assertRaisesRegex(core.ActionError, '魔力不足'):
            battle.perform_action(edge)
        self.assertEqual((actor.current_mana, breath.uses_this_battle, target.current_hp), (1.5, 0, 8))

        # Three casts would be affordable here, so the third attempt can
        # distinguish the per-owner-turn quota from a lack of mana.
        actor.base_stats.mana = actor.current_mana = 6
        for invalid in (interior, beyond):
            with self.assertRaisesRegex(core.ActionError, '形状'):
                battle.perform_action(invalid)
        self.assertEqual((actor.current_mana, breath.uses_this_battle, target.current_hp, far.current_hp), (6, 0, 8, 8))
        declared = battle.build_queued_action(edge)
        self.assertEqual(declared.target_unit_ids, [target.unit_id])
        self.assertCountEqual(declared.target_cells, [core.Position(0, 4), core.Position(0, 5)])

        self.play(battle, edge)
        self.assertEqual((actor.current_mana, target.current_hp, breath.uses_this_turn, breath.cooldown_remaining),
                         (4, 7.75, 1, 0))
        actor.add_status(StatModifierStatus('审计临时加攻', attack_delta=2, duration=1), source=actor)
        self.assertEqual((actor.base_stats.attack, actor.stat('attack')), (3, 5))
        self.play(battle, edge)
        self.assertEqual((actor.current_mana, target.current_hp, breath.uses_this_turn, breath.cooldown_remaining),
                         (2, 6.75, 2, 0))
        with self.assertRaisesRegex(core.ActionError, '本回合使用次数已满'):
            battle.perform_action(edge)
        self.assertEqual((actor.current_mana, target.current_hp, breath.uses_this_battle), (2, 6.75, 2))

        original_turn = battle.turn_number
        for next_actor in (target, neighbor, far, actor):
            self.play(battle, {'type': 'end_turn'})
            self.assertIs(battle.current_turn_unit(), next_actor)
        self.assertGreater(battle.turn_number, original_turn)
        self.assertEqual((actor.stat('attack'), actor.current_mana, breath.uses_this_turn,
                          target.current_hp, target.has_status('电风')), (3, 2, 0, 6.75, False))
        self.play(battle, edge)
        self.assertEqual((actor.current_mana, target.current_hp, breath.uses_this_turn, breath.uses_this_battle),
                         (0, 6.5, 1, 3))
        self.assertEqual((neighbor.current_hp, far.current_hp), (8, 8))
        atomic_json(Path('outcome.json'), dict(edge=edge, rejected_interior=interior, rejected_out_of_range=beyond,
                    attack_before_buff=3, attack_during_buff=5, attack_after_buff=actor.stat('attack'),
                    target_final_hp=target.current_hp, mana_after=actor.current_mana,
                    total_casts=breath.uses_this_battle, owner_turn_reopened=battle.turn_number))
