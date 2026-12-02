"""R172 approved incoming-risk scope through the actual standard candidate path."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_beetle_toggle import BeetleToggleAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class BeetleRiskScopeAudit(BeetleToggleAudit):
    def full_force_only_expands_the_next_actionable_enemys_movement(self):
        actor = create_hero('excel_r172', 1)
        ally = create_hero('bard', 1)
        locked, first, late_direct, late_mobile = (create_hero('bard', 2) for _ in range(4))
        board = self.make_board(self.quiet_background([
            (actor, 8, 5), (ally, 5, 8), (locked, 8, 10),
            (first, 8, 8), (late_direct, 12, 5), (late_mobile, 8, 2),
        ]), (actor, ally, locked, first, late_direct, late_mobile))
        actor.max_health = actor.current_hp = 4
        actor.current_mana = 0
        locked.cannot_attack = True
        for enemy in (first, late_direct, late_mobile):
            enemy.current_mana = 0
            enemy.base_stats.attack = 6
            enemy.base_stats.speed = 3
            enemy.base_stats.attack_range = 4 if enemy is late_direct else 1
        self.save_board(board, actor, '30单位。下个能行动敌将可移动后普攻，最后的敌将也能这样做，另有晚行动远程可原地攻击。')
        original = core.Battle.resolve_attack_damage
        probes = {}

        def observe(world, source, target, *args, **kwargs):
            if target.unit_id == actor.unit_id and kwargs.get('action_name') == 'AI近敌风险':
                seen = probes.setdefault(source.unit_id, set())
                seen.add((source.position.x, source.position.y, target.stat('defense')))
            return original(world, source, target, *args, **kwargs)

        self.assertEqual(self.panel(actor), (3, 3, 5))
        window = next(action for action in board.action_snapshot_for(actor)['actions']
                      if action.get('code') == 'beetle_full_force')
        with patch.object(core.Battle, 'resolve_attack_damage', observe):
            candidates = ai.build_skill_candidates(board, actor, window, ai.difficulty_profile('standard'),
                                                  instant_only=False)
        atomic_json(Path('outcome.json'), dict(candidate_count=len(candidates),
                    probes={unit_id: sorted(poses) for unit_id, poses in probes.items()},
                    scheduled_locked=locked.unit_id, next_actionable=first.unit_id,
                    late_direct=late_direct.unit_id, late_requires_move=late_mobile.unit_id))
        for enemy, landing in ((first, (8, 6)), (late_direct, None), (late_mobile, (8, 4))):
            control = self.restore()
            source = control.get_unit(enemy.unit_id)
            pilot = control.get_unit(actor.unit_id)
            self.advance(control, source)
            if landing:
                with self.assertRaises(core.ActionError):
                    control.perform_action(dict(type='attack', unit_id=source.unit_id, target_unit_id=pilot.unit_id))
                self.play(control, dict(type='move', unit_id=source.unit_id, x=landing[0], y=landing[1]))
            self.play(control, dict(type='attack', unit_id=source.unit_id, target_unit_id=pilot.unit_id))
            self.assertEqual(pilot.current_hp, 3)

        self.assertTrue(candidates)
        self.assertEqual(self.panel(actor), (3, 3, 5))
        self.assertEqual(set(probes), {first.unit_id, late_direct.unit_id})
        self.assertEqual({defense for _, _, defense in probes[first.unit_id]}, {2, 5})
        self.assertTrue(all((x, y) != (8, 8) for x, y, _ in probes[first.unit_id]))
        self.assertEqual(probes[late_direct.unit_id], {(12, 5, 2), (12, 5, 5)})
