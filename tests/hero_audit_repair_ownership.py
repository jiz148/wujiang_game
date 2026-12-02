"""A returning hero remains independent of the repairing factory."""
from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class Ownership(Factory):
    def factory_destruction(self):
        battle = core.Battle(width=12, height=10)
        factory, mech, enemy = create_hero('excel_r222', 1), create_hero('excel_r221', 1), create_hero('elite_soldier', 2)
        for unit, cell in ((factory, (3, 3)), (mech, (2, 7)), (enemy, (9, 7))):
            battle.add_unit(unit, core.Position(*cell))
        battle.configure_turn_order([factory.unit_id, mech.unit_id, enemy.unit_id])
        battle.start_battle()
        battle.resolve_damage(core.DamageContext(source=None, target=mech, attack_power=0, raw_damage=99,
                              is_skill=False, from_field_effect=True, action_name='机甲被真正破坏'))
        repair = factory.get_skill('electronic_repair')
        destination = repair.legal_destinations(battle, factory, mech)[0]
        battle.perform_action(dict(type='skill', unit_id=factory.unit_id, skill_code=repair.code,
                                   revive_unit_id=mech.unit_id, **destination.to_dict()))
        self.settle(battle)
        self.assertFalse(mech.is_summon)
        self.assertIsNone(mech.summoner_id)
        battle.resolve_damage(core.DamageContext(source=None, target=factory, attack_power=0, raw_damage=99,
                              is_skill=False, from_field_effect=True, action_name='修理后的工厂被真正破坏'))
        self.assertFalse(factory.alive)
        self.assertTrue(mech.alive)
        self.assertIs(battle.get_unit(mech.unit_id), mech)
        self.assertIsNone(battle.winner)
