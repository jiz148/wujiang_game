"""R211 real faster evasion versus repeated walls, and exact transfer radius."""

from hero_audit_sun_wheel_defenses import SunWheelDefenses
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class SunWheelDefenseLimits(SunWheelDefenses):
    def wall_after_actual_same_chain_evasion_rechecks_every_later_selection(self):
        owner, enemy, evader, staying = (create_hero(code, team) for code, team in (
            ('excel_r211', 1), ('excel_r052', 2), ('excel_r168', 1), ('bard', 1)))
        board = self.arena([(owner, (7, 5)), (enemy, (8, 5)), (evader, (5, 5)),
                            (staying, (6, 6))], (enemy, owner, evader, staying))
        owner.current_mana, enemy.current_mana, evader.current_mana, staying.current_mana = 1.5, 0, 0.5, 0
        owner.base_stats.speed = evader.stat('speed') + 1
        enemy.base_stats.attack = 4
        for unit in (owner, evader, staying):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense = 3
        action = self.gale(board, enemy, (owner, evader, staying))
        board.perform_action(action)
        window = self.seek_reactor(board, owner)
        option = next(option for option in window.options_by_unit[owner.unit_id]
                      if option.action_code == 'sky_sacrifice_wall')
        self.assertCountEqual(option.preview['target_unit_ids'], [owner.unit_id, evader.unit_id, staying.unit_id])
        board.perform_action(dict(type='chain_react', unit_id=owner.unit_id, action_code='sky_sacrifice_wall',
                                  target_unit_id=staying.unit_id))
        self.seek_reactor(board, evader)
        board.perform_action(dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=4, y=5))
        later = self.reach_prompt(board, owner, 'sky_sacrifice_wall')
        self.evidence(initial=option.preview['target_unit_ids'], later=later['options'],
                      evacuated_unit=evader.unit_id)
        self.assertCountEqual(later['options'], [owner.unit_id, staying.unit_id])
        with self.assertRaises(ActionError):
            self.choose_unit(board, owner, evader.unit_id)
        self.choose_unit(board, owner, 'decline')
        self.settle(board)
        self.assertEqual((owner.current_hp, evader.current_hp, staying.current_hp, owner.current_mana),
                         (7, 8, 8, 0))
        self.assertEqual(evader.position, Position(4, 5))
        self.evidence(initial_three_and_later_two=True, actually_evaded=evader.position.to_dict(),
                      fresh_options_rejected_evaded_unit=True, stayed_safe=staying.current_hp, paid_once=1.5)

    def transfer_rechecks_real_three_cell_radius_and_lucun_shield_prevents_hp_choice(self):
        branches = []
        for distance, shield in ((3, False), (4, False), (3, True)):
            owner, enemy = create_hero('excel_r211', 1), create_hero('bard', 2)
            board = self.arena([(owner, (5, 5)), (enemy, (4, 9))], (owner, enemy))
            owner.base_stats.attack_range = 3
            wheel = self.summon(board, owner, Position(5, 2))
            owner.current_hp = owner.max_health = 5
            wheel.current_hp = wheel.max_health = 4
            owner.current_mana = enemy.current_mana = 0
            enemy.base_stats.attack = 3
            at = Position(4, 3 + distance)
            self.play(board, dict(type='move', unit_id=owner.unit_id, **at.to_dict()))
            self.assertEqual(owner.position.distance_to(wheel.position.offset(1, 1)), distance)
            self.advance(board, enemy)
            if shield:
                owner.shields = 1
            board.perform_action(self.strike(enemy, owner))
            if distance == 3 and not shield:
                prompt = self.reach_prompt(board, owner, 'wheel_transfer')
                self.assertEqual(prompt['options'], [wheel.unit_id])
                self.choose_unit(board, owner, wheel.unit_id)
                self.settle(board)
                expected = (5, 3)
            else:
                for _ in range(len(board.all_units()) + 1):
                    self.assertIsNone(board.pending_damage_choice)
                    if board.pending_chain is None:
                        break
                    board.perform_action({'type': 'chain_skip'})
                self.assertIsNone(board.pending_damage_choice)
                expected = (5, 4) if shield else (4, 4)
            self.assertEqual((owner.current_hp, wheel.current_hp), expected)
            if shield:
                self.assertEqual(owner.total_shields(), 0)
            branches.append(dict(radius=distance, lucun_shield=shield, lucun_hp=owner.current_hp,
                                 wheel_hp=wheel.current_hp))
        self.evidence(branches=branches)
