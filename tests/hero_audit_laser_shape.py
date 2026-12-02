"""Run the edge and mounted-recipient geometry through official actions."""

from unittest.mock import patch

from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class LaserDragonShape(GoldHornAudit):
    def clipped_line_and_mounted_body(self):
        dragon = create_hero('excel_r224', 1)
        clipped, mount, rider = (create_hero('elite_soldier', 2) for _ in range(3))
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        mount.is_mount = True
        mount.mount_owner_id = rider.unit_id
        battle = self.make_board([(dragon, 1, 5), (clipped, 0, 5), (mount, 2, 5), (rider, 3, 5)],
                                 (dragon, clipped, mount, rider))
        battle.set_mounted_state(rider, mount)
        self.assertIs(battle.effect_recipient(rider), mount)
        self.assertEqual(set(battle.unit_cells(mount)), {core.Position(2, 5), core.Position(3, 5)})
        for enemy in (clipped, mount, rider):
            enemy.current_hp = enemy.max_health = 12
            enemy.base_stats.defense = 4
        mount.base_stats.attack = dragon.stat('attack')
        rider.base_stats.attack = dragon.stat('attack') - 1
        gun = dict(type='skill', unit_id=dragon.unit_id, skill_code='machine_gun')
        for cells in ([(4, 5), (5, 5), (6, 5)], [(2, 5), (4, 5), (5, 5)]):
            with self.assertRaises(core.ActionError):
                battle.perform_action(gun | {'cells': [core.Position(*xy).to_dict() for xy in cells]})
        battle.perform_action(gun | {'cells': [{'x': 0, 'y': 5}]})
        self.settle(battle)
        self.assertLess(clipped.current_hp, 12)
        self.assertEqual(mount.current_hp, 12)
        battle.perform_action({'type': 'end_turn'})
        self.advance(battle, dragon)

        for code, length in (('machine_gun', 3), ('electronic_laser', 7)):
            skill = dragon.get_skill(code)
            preview = skill.preview(battle, dragon)['target_unit_ids']
            self.assertEqual(preview.count(mount.unit_id), 1)
            self.assertNotIn(rider.unit_id, preview)
            mount.current_hp = 12
            request = dict(type='skill', unit_id=dragon.unit_id, skill_code=code,
                           cells=[core.Position(x, 5).to_dict() for x in range(2, 2 + length)])
            with patch.object(battle, 'resolve_damage', wraps=battle.resolve_damage) as resolved:
                battle.perform_action(request)
                self.settle(battle)
            receipts = [call.args[0] for call in resolved.call_args_list if call.args[0].target is mount]
            self.assertEqual(len(receipts), 1)
            self.assertEqual(receipts[0].area_cell_hits, 2)
            self.assertNotIn('attack', receipts[0].tags)
            self.assertEqual((mount.current_hp, rider.current_hp), (11, 12))
        battle.move_unit(dragon, core.Position(1, 8), via_skill=True, forced=True)
        dragon.set_footprint_offsets([(0, 0), (1, 0)])
        laser = dragon.get_skill('electronic_laser')
        self.assertFalse(any(set(line).intersection(battle.unit_cells(dragon))
                             for line in laser.patterns(battle, dragon)))

    def both_lines_preserve_hidden_identity(self):
        dragon = create_hero('excel_r224', 1)
        hidden = create_hero('dark_human', 2)
        battle = self.make_board([(dragon, 4, 5), (hidden, 5, 5)], (hidden, dragon))
        hidden.current_hp = hidden.max_health = 12
        battle.perform_action(dict(type='skill', unit_id=hidden.unit_id, skill_code='stealth'))
        self.settle(battle)
        battle.perform_action({'type': 'end_turn'})
        self.advance(battle, dragon)
        self.assertTrue(hidden.is_stealthed())
        for code, length in (('machine_gun', 3), ('electronic_laser', 7)):
            skill = dragon.get_skill(code)
            self.assertNotIn(hidden.unit_id, skill.preview(battle, dragon)['target_unit_ids'])
            hp = hidden.current_hp
            battle.perform_action(dict(type='skill', unit_id=dragon.unit_id, skill_code=code,
                                       cells=[core.Position(x, 5).to_dict() for x in range(5, 5 + length)]))
            self.settle(battle)
            self.assertLess(hidden.current_hp, hp)
            self.assertTrue(hidden.is_stealthed())
