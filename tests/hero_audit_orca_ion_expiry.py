"""R185 temporary Ion Shield cleanup when one covered ally avoids the hit."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OrcaIonExpiryAudit(MirrorCommonAudit):
    def unused_shield_disappears_after_real_pierce_chain(self):
        ship, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r185', 1), ('elite_soldier', 1), ('excel_r102', 2)))
        battle = self.make_board([(ship, 5, 5), (ally, 4, 5), (enemy, 3, 5)], (enemy, ship, ally))
        ship.current_hp = ally.current_hp = 0.25
        enemy.current_mana = 3
        enemy.base_stats.attack = 12
        battle.perform_action(self.skill(enemy, 'pierce', cells=[dict(x=x, y=5) for x in (4, 5)]))
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != ship.unit_id:
            battle.perform_action(dict(type='chain_skip'))
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.current_unit_id(), ship.unit_id)
        self.assertCountEqual(chain.queued_action.target_unit_ids, [ship.unit_id, ally.unit_id])
        self.assertEqual((ship.temporary_shields, ally.temporary_shields), (0, 0))
        self.save_board(battle, ship, '30单位。真实双受体穿刺的离子盾响应窗口，令友军在盾后伤前实际移出声明区。')

        shield = ship.get_skill('ion_shield')
        apply, expire = shield.apply_shields, battle.expire_chain_temporary_statuses
        granted, left = [], []
        safe = core.Position(4, 6)
        self.assertTrue(battle.can_place_unit(ally, safe))

        def grant_then_move(*args):
            apply(*args)
            granted.append((ship.temporary_shields, ally.temporary_shields))
            battle.move_unit(ally, safe, via_skill=True, forced=True, triggered_by_reaction=True)

        def record_expiry():
            left.append((ship.temporary_shields, ally.temporary_shields))
            expire()

        response = dict(type='chain_react', unit_id=ship.unit_id, action_code=shield.code,
                        target_unit_ids=[ship.unit_id, ally.unit_id])
        with patch.object(shield, 'apply_shields', side_effect=grant_then_move), \
                patch.object(battle, 'expire_chain_temporary_statuses', side_effect=record_expiry):
            self.play(battle, response)
        after = ship.temporary_shields, ally.temporary_shields
        atomic_json(Path('outcome.json'), dict(declared=[ship.unit_id, ally.unit_id], response=response,
                    granted=granted, before_chain_cleanup=left, after_chain_cleanup=after,
                    ally_position=ally.position.to_dict(), hp=[ship.current_hp, ally.current_hp]))
        self.assertEqual(granted, [(1, 1)])
        self.assertIn((0, 1), left)
        self.assertEqual(ally.position, safe)
        self.assertEqual((ship.current_hp, ally.current_hp, ship.current_mana), (0.25, 0.25, 0))
        self.assertEqual(after, (0, 0))
        self.assertIsNone(battle.pending_chain)
