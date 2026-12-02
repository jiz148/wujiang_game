"""Formal defense, allied targeting and trait-reset checks for R146."""

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.heroes.mechanics.foundation import PermanentMagicImmunityTrait
from wujiang.tactical.heroes.registry import create_hero


class MiracleBoundaries(Factory):
    def wavelength_ally_and_magic_immunity(self):
        battle = core.Battle(width=12, height=12)
        mage, ally, enemy = (create_hero('excel_r146', 1), create_hero('excel_r145', 1), create_hero('excel_r031', 2))
        for unit, cell in ((mage, core.Position(4, 4)), (ally, core.Position(5, 4)), (enemy, core.Position(4, 6))):
            battle.add_unit(unit, cell)
        battle.configure_turn_order([mage.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_battle()
        enemy.traits.append(PermanentMagicImmunityTrait().bind(enemy))
        enemy.shields = 1
        before = (enemy.stat('attack'), enemy.stat('attack_range'))
        cast = dict(type='skill', unit_id=mage.unit_id, skill_code='wavelength_conversion',
                    target_unit_id=enemy.unit_id, option_code='attack:attack_range')
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual((enemy.stat('attack'), enemy.stat('attack_range')), before)
        self.assertIsNone(enemy.get_status('波长转化'))
        self.assertEqual(enemy.total_shields(), 1)
        for _ in range(3):
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
        self.assertIs(battle.current_turn_unit(), mage)
        allied_stats = (ally.stat('attack'), ally.stat('attack_range'))
        battle.perform_action(cast | dict(target_unit_id=ally.unit_id))
        self.settle(battle)
        self.assertEqual((ally.stat('attack'), ally.stat('attack_range')), allied_stats[::-1])

    def flight_trait_reset(self):
        battle = core.Battle(width=12, height=12)
        mage, ally, purifier = (create_hero('excel_r146', 1), create_hero('elite_soldier', 1), create_hero('excel_r146', 2))
        for unit, cell in ((mage, core.Position(4, 4)), (ally, core.Position(7, 4)), (purifier, core.Position(9, 4))):
            battle.add_unit(unit, cell)
        battle.configure_turn_order([mage.unit_id, purifier.unit_id, ally.unit_id])
        battle.start_battle()
        skill = mage.get_skill('flying_king_magic')
        cells = next(cells for cells in skill.patterns(battle, mage)
                     if mage.position in cells and ally.position in cells and purifier.position not in cells)
        battle.perform_action(dict(type='skill', unit_id=mage.unit_id, skill_code=skill.code,
                                   cells=[cell.to_dict() for cell in cells]))
        self.settle(battle)
        original = next(trait for trait in ally.traits if isinstance(trait, FlyingTrait))
        self.assertGreater(len(ally.traits), 1)
        self.assertTrue(ally.has_flying)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), purifier)
        battle.perform_action(dict(type='skill', unit_id=purifier.unit_id,
                                   skill_code='miracle_purification', target_unit_id=ally.unit_id))
        self.settle(battle)
        self.assertEqual([type(trait) for trait in ally.traits], [FlyingTrait])
        self.assertNotIn(original, ally.traits)
        self.assertIsNot(ally.traits[0], original)

    def wall_ally_line(self):
        for cell, expected in ((core.Position(3, 4), True), (core.Position(3, 5), False), (core.Position(0, 4), False)):
            with self.subTest(mage_cell=cell):
                battle = core.Battle(width=10, height=10)
                mage, ally, enemy = (create_hero('excel_r146', 1), create_hero('bard', 1), create_hero('excel_r031', 2))
                for unit, pos in ((mage, cell), (ally, core.Position(5, 4)), (enemy, core.Position(4, 4))):
                    battle.add_unit(unit, pos)
                battle.configure_turn_order([enemy.unit_id, mage.unit_id, ally.unit_id])
                battle.start_battle()
                mage.current_mana = 2
                ally.max_health = ally.current_hp = 8
                battle.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id))
                offered = [action for action in battle.reaction_snapshot_for(mage)['actions'] if action['action_code'] == 'light_wall']
                self.assertEqual(bool(offered), expected)
                if not expected:
                    self.settle(battle)
                    self.assertLess(ally.current_hp, 8)
                    self.assertEqual(mage.current_mana, 2)
                    continue
                self.assertIn(ally.unit_id, offered[0]['preview']['target_unit_ids'])
                self.assertEqual(mage.get_skill('light_wall').chain_speed, 2)
                if battle.pending_chain.current_unit_id() == ally.unit_id:
                    battle.perform_action(dict(type='chain_skip'))
                self.assertEqual(battle.pending_chain.current_unit_id(), mage.unit_id)
                battle.perform_action(dict(type='chain_react', unit_id=mage.unit_id, action_code='light_wall',
                                           target_unit_ids=[ally.unit_id]))
                self.settle(battle)
                self.assertEqual((ally.current_hp, mage.current_mana, ally.temporary_shields), (8, 1, 0))
