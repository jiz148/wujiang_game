"""R160 machine-gun recipients on a mounted and a concealed body."""

from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class DeadSoulRecipients(GreatGodAudit):
    def machine_gun_mounted_and_hidden(self):
        shooter = create_hero('excel_r160', 1)
        rider = create_hero('elite_soldier', 2)
        mount = create_hero('elite_soldier', 2)
        hidden = create_hero('dark_human', 2)
        mount.is_mount, mount.mount_owner_id = True, rider.unit_id
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        battle = self.make_board([(shooter, 1, 5), (mount, 2, 5), (rider, 3, 5), (hidden, 4, 5)],
                                 (hidden, shooter, rider))
        battle.set_mounted_state(rider, mount)
        self.assertIs(battle.effect_recipient(rider), mount)
        mount.base_stats.defense = shooter.stat('attack') + 1
        for unit in (mount, rider, hidden):
            unit.current_hp = unit.max_health = 12
        battle.perform_action(dict(type='skill', unit_id=hidden.unit_id, skill_code='stealth'))
        self.settle(battle)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), shooter)
        self.assertTrue(hidden.is_stealthed())
        skill = shooter.get_skill('machine_gun')
        self.assertNotIn(hidden.unit_id, skill.preview(battle, shooter)['target_unit_ids'])
        gun = dict(type='skill', unit_id=shooter.unit_id, skill_code=skill.code,
                   cells=[dict(x=x, y=5) for x in (2, 3, 4)])
        with self.assertRaises(core.ActionError):
            battle.perform_action(gun | dict(cells=[dict(x=x, y=5) for x in (3, 4, 5)]))
        self.assertEqual(skill.uses_this_turn, 0)
        damage = battle.damage_rule.calculate_damage
        attack = shooter.stat('attack')
        battle.perform_action(gun)
        self.settle(battle)
        self.assertEqual(mount.current_hp, 12 - damage(attack + 1, mount.stat('defense')))
        self.assertEqual(rider.current_hp, 12)
        self.assertEqual(hidden.current_hp, 12 - damage(attack, hidden.stat('defense')))
        self.assertEqual((shooter.attacks_used, skill.uses_this_turn), (0, 1))
