"""Machine gun reaches a mounted recipient and a hidden unit through cells."""

from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.registry import create_hero


class RoseGunRecipients(GreatGodAudit):
    def mounted_hidden_and_no_life_steal(self):
        rose = create_hero('excel_r155', 1)
        rider = create_hero('elite_soldier', 2)
        mount = create_hero('elite_soldier', 2)
        hidden = create_hero('dark_human', 2)
        mount.is_mount, mount.mount_owner_id = True, rider.unit_id
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        battle = self.make_board([(rose, 1, 5), (mount, 2, 5), (rider, 3, 5), (hidden, 4, 5)],
                                 (hidden, rose, rider))
        battle.set_mounted_state(rider, mount)
        self.assertIs(battle.effect_recipient(rider), mount)
        mount.base_stats.defense = 5
        for unit in (mount, rider, hidden):
            unit.current_hp = unit.max_health = 12
        battle.perform_action(dict(type='skill', unit_id=hidden.unit_id, skill_code='stealth'))
        self.settle(battle)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), rose)
        storm = [core.Position(x, y) for x in range(5) for y in range(5, 10)]
        battle.perform_action(dict(type='skill', unit_id=rose.unit_id, skill_code='chainsaw_storm',
                                   cells=positions_to_dict(storm)))
        self.settle(battle)
        rose.current_hp = 0.25
        self.assertTrue(hidden.is_stealthed())
        self.assertEqual(rose.attack_actions_per_turn(), 2)
        gun_preview = rose.get_skill('machine_gun').preview(battle, rose)
        self.assertNotIn(hidden.unit_id, gun_preview['target_unit_ids'])
        gun = dict(type='skill', unit_id=rose.unit_id, skill_code='machine_gun',
                   cells=[dict(x=x, y=5) for x in (2, 3, 4)])
        damage = battle.damage_rule.calculate_damage
        attack = rose.stat('attack')
        battle.perform_action(gun)
        self.settle(battle)
        self.assertEqual(mount.current_hp, 12 - damage(attack + 1, mount.stat('defense')))
        self.assertEqual(rider.current_hp, 12)
        self.assertEqual(hidden.current_hp, 12 - damage(attack, hidden.stat('defense')))
        self.assertEqual(rose.current_hp, 0.25)
        self.assertEqual(rose.attacks_used, 0)
