"""Additional formal rule boundaries for 大神 (R147)."""

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class GreatGodBoundaries(GreatGodChoices):
    def shensu_does_not_move_and_expires(self):
        battle, god, _ = self.active_board([(11, 5)], blocked=True)
        payload = dict(type='skill', unit_id=god.unit_id, skill_code='shensu')
        origin, distance = god.position, god.normal_move_distance()
        god.current_mana = 3
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(god.position, origin)
        self.assertFalse(god.move_used)
        self.assertEqual(god.normal_move_distance(), distance + 3)
        with self.assertRaises(core.ActionError):
            battle.perform_action(payload)
        self.assertEqual(god.current_mana, 2)
        self.advance(battle, god)
        self.assertFalse(god.has_status('神速'))
        self.assertEqual(god.normal_move_distance(), distance)
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(god.normal_move_distance(), distance + 3)

    def front_defenses_and_real_damage(self):
        battle, god, (exposed, shielded, immune, west) = self.active_board(
            [(7, 5), (8, 5), (8, 6), (3, 5)])
        self.form(battle, god)
        west.max_health = west.current_hp = 12
        battle.perform_action(dict(type='attack', unit_id=god.unit_id, target_unit_id=west.unit_id))
        self.settle(battle)
        self.assertEqual(god.attacks_used, 1)
        for enemy in (exposed, shielded, immune, west):
            enemy.max_health = enemy.current_hp = 12
        shielded.shields = immune.shields = west.shields = 1
        immune.magic_immunity = True
        exposed.base_stats.defense = 8
        front = god.get_skill('god_front')
        cells = next(cells for cells in front.patterns(battle, god) if exposed.position in cells)
        control = dict(type='skill', unit_id=god.unit_id, skill_code=front.code,
                       cells=[cell.to_dict() for cell in cells])

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            states = [(board.get_unit(enemy.unit_id).current_hp, board.get_unit(enemy.unit_id).total_shields())
                      for enemy in (exposed, shielded, immune, west)]
            damage = board.damage_rule.calculate_damage(8, 8)
            self.assertEqual(states, [(12 - damage, 0), (12, 0), (12, 1), (12, 1)])
            return states

        self.compare(battle, god, '已神化并普攻，东边可打实血和一盾，西边只能打盾', control, play)

    def form_edge_does_not_consume_use(self):
        god = create_hero('excel_r147', 1)
        enemy = create_hero('excel_r031', 2)
        battle = self.make_board([(god, 0, 5), (enemy, 11, 5)], (god, enemy))
        payload = dict(type='skill', unit_id=god.unit_id, skill_code='god_form')
        with self.assertRaises(core.ActionError):
            battle.perform_action(payload)
        self.assertEqual(god.get_skill('god_form').uses_this_battle, 0)
        self.assertEqual(set(battle.unit_cells(god)), {core.Position(0, 5)})
        battle.perform_action(dict(type='move', unit_id=god.unit_id, x=1, y=5))
        self.settle(battle)
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(god.get_skill('god_form').uses_this_battle, 1)
        self.assertEqual(len(battle.unit_cells(god)), 9)
