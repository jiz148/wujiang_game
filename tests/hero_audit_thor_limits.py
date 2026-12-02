"""Check real same-turn rejection with enough mana and legal geometry."""
from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class ThorLimitsAudit(Factory):
    def paid_line_limits(self):
        battle = core.Battle(width=14, height=12)
        thor = create_hero('excel_r143', 1)
        target = create_hero('excel_r031', 2)
        obstacle = create_hero('elite_soldier', 1)
        battle.add_unit(thor, core.Position(3, 4))
        battle.add_unit(target, core.Position(4, 4))
        battle.add_unit(obstacle, core.Position(8, 4))
        battle.configure_turn_order([thor.unit_id, target.unit_id, obstacle.unit_id])
        battle.start_battle()
        target.max_health = target.current_hp = 10
        thor.current_mana = 4

        def attack(skill, columns):
            return dict(type='skill', unit_id=thor.unit_id, skill_code=skill,
                        cells=[dict(x=x, y=4) for x in columns])

        hammer = attack('thor_heavy_hammer', [4])
        battle.perform_action(hammer)
        self.settle(battle)
        with self.assertRaises(core.ActionError):
            battle.perform_action(hammer)
        self.assertEqual(thor.current_mana, 3)

        rage = attack('thor_rage_impact', [4, 5, 6, 7])
        with self.assertRaises(core.ActionError):
            battle.perform_action(rage)
        self.assertEqual(thor.current_mana, 3)
        self.assertEqual(thor.get_skill('thor_rage_impact').uses_this_turn, 0)
        battle.move_unit(obstacle, core.Position(8, 5), via_skill=True, forced=True)
        battle.perform_action(rage)
        self.settle(battle)
        self.assertEqual(thor.position, core.Position(8, 4))
        with self.assertRaises(core.ActionError):
            battle.perform_action(attack('thor_rage_impact', [7, 6, 5, 4]))
        self.assertEqual(thor.current_mana, 2)

        lightning = attack('thor_destroy_lightning', [7, 6, 5, 4, 3])
        battle.perform_action(lightning)
        self.settle(battle)
        with self.assertRaises(core.ActionError):
            battle.perform_action(lightning)
        self.assertEqual(thor.current_mana, 1)
        self.assertTrue(all(thor.get_skill(code).uses_this_turn == 1 for code in
                            ('thor_heavy_hammer', 'thor_rage_impact', 'thor_destroy_lightning')))
