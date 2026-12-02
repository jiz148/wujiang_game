"""Separate legal-mana, per-turn limit, and renewal controls for Iro's evasion."""

from pathlib import Path

from hero_audit_yaichi_fence import YaichiFenceAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import AttackCountTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class IroEvasionLimits(YaichiFenceAudit):
    def unshielded_third_attack_differs_from_insufficient_mana_and_renewal(self):
        owner, attacker = create_hero('excel_r181', 1), create_hero('bard', 2)
        attacker.traits.append(AttackCountTrait(3).bind(attacker))
        attacker.base_stats.attack, attacker.base_stats.attack_range = 10, 4
        board = self.board([(owner, 0, 3), (attacker, 3, 3)], (attacker, owner), width=10, thirty=True)
        owner.current_hp, owner.current_mana = 0.25, 1.5
        attack = self.attack(attacker, owner)
        dodge = dict(type='chain_react', unit_id=owner.unit_id, action_code='evasion', x=1, y=3)

        def options(world, unit):
            return [row['action_code'] for row in world.reaction_snapshot_for(unit)['actions']]

        self.assertEqual((len(board.all_units()), owner.total_shields()), (30, 0))
        insufficient = snapshots.loads(snapshots.dumps(board))
        poor = insufficient.get_unit(owner.unit_id)
        poor.current_mana = 0.25
        self.assertIn(core.Position(1, 3), poor.get_skill('evasion').evade_cells(insufficient, poor))
        insufficient.perform_action(attack)
        self.assertNotIn('evasion', options(insufficient, poor))
        self.settle(insufficient)
        self.assertNotIn(poor.unit_id, insufficient.units)
        self.assertEqual((poor.current_mana, poor.get_skill('evasion').uses_this_turn), (0.25, 0))

        for destination, mana, uses in ((1, 1, 1), (0, 0.5, 2)):
            board.perform_action(attack)
            self.assertIn('evasion', options(board, owner))
            self.play(board, dodge | {'x': destination})
            self.assertEqual((owner.position, owner.current_mana, owner.get_skill('evasion').uses_this_turn,
                              owner.current_hp), (core.Position(destination, 3), mana, uses, 0.25))

        at_limit = snapshots.loads(snapshots.dumps(board))
        spent = at_limit.get_unit(owner.unit_id)
        spent_skill = spent.get_skill('evasion')
        self.assertEqual((spent.current_mana, spent.total_shields(), spent_skill.uses_this_turn), (0.5, 0, 2))
        self.assertIn(core.Position(1, 3), spent_skill.evade_cells(at_limit, spent))
        at_limit.perform_action(attack)
        self.assertNotIn('evasion', options(at_limit, spent))
        self.settle(at_limit)
        self.assertNotIn(spent.unit_id, at_limit.units)
        self.assertEqual(spent.current_mana, 0.5)

        self.advance(board, owner)
        self.advance(board, attacker)
        self.assertEqual((owner.current_hp, owner.current_mana), (0.25, 0.5))
        board.perform_action(attack)
        self.assertIn('evasion', options(board, owner))
        self.play(board, dodge)
        self.assertEqual((owner.position, owner.current_hp, owner.current_mana,
                          owner.get_skill('evasion').uses_this_turn), (core.Position(1, 3), 0.25, 0, 1))
        atomic_json(Path('outcome.json'), dict(insufficient_defeated=True, insufficient_mana=poor.current_mana,
                    same_turn_third_defeated=True, mana_at_limit=spent.current_mana,
                    renewed_dodge=dodge, renewed_mana=owner.current_mana))
