"""An unused R152 Magic Shield expires when the declared chain ends."""

from unittest.mock import patch

from hero_audit_mind_shield import MindShieldAudit
from wujiang.tactical.engine import core


class MindShieldExpiry(MindShieldAudit):
    def unused_shield_expires(self):
        battle, actor, ally, attacker = self.incoming_board('excel_r102', (4, 5), 6)
        ally.max_health = ally.current_hp = 8
        battle.perform_action(dict(type='skill', unit_id=attacker.unit_id, skill_code='pierce',
                                   cells=[actor.position.to_dict(), ally.position.to_dict()]))
        self.shield_option(battle, actor)
        shield = actor.get_skill('magic_shield')
        apply, expire = shield.apply_shields, battle.expire_chain_temporary_statuses
        landing = core.Position(6, 6)
        at_expiry = []

        def relocate_after_shield(*args):
            apply(*args)
            battle.move_unit(ally, landing, via_skill=True, forced=True, triggered_by_reaction=True)

        def observe_expiry():
            at_expiry.append(ally.temporary_shields)
            expire()

        with patch.object(shield, 'apply_shields', side_effect=relocate_after_shield), \
                patch.object(battle, 'expire_chain_temporary_statuses', side_effect=observe_expiry):
            battle.perform_action(self.shield(actor, ally))
            self.settle(battle)
        self.assertIn(1, at_expiry)
        self.assertEqual((ally.position, ally.current_hp, ally.temporary_shields, actor.current_mana), (landing, 8, 0, 1))
