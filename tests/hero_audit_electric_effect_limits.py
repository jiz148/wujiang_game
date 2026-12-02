"""Formal R166 checks for damage-only immunity and overlapping skill seals."""

from pathlib import Path

from hero_audit_electric_common import ElectricCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ElectricEffectLimitsAudit(ElectricCommonAudit):
    def east_wind(self, actor):
        return self.skill(actor, 'electric_wind', cells=[
            dict(x=actor.position.x + dx, y=actor.position.y + dy)
            for dx in (1, 2) for dy in (-1, 0, 1)
        ])

    def end_turn(self, battle, actor):
        self.assertIs(battle.current_turn_unit(), actor)
        self.play(battle, {'type': 'end_turn'})

    def offered(self, battle, actor):
        self.assertIsNotNone(battle.pending_chain)
        return {option.action_code: option.action_type
                for option in battle.pending_chain.options_by_unit.get(actor.unit_id, ())}

    def damage_only_immunity_still_checks_control_defenses(self):
        electric = create_hero('excel_r166', 1)
        damage_only, also_magic_immune, plain = (create_hero('excel_r127', 2) for _ in range(3))
        targets = (damage_only, also_magic_immune, plain)
        battle = self.make_board([(electric, 3, 5), (damage_only, 6, 4),
                                  (also_magic_immune, 6, 5), (plain, 6, 6)],
                                 (damage_only, also_magic_immune, electric, plain))
        for unit in targets:
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense = 4
        for bird in (damage_only, also_magic_immune):
            self.play(battle, self.skill(bird, 'friendly_mirror'))
            self.assertTrue(bird.has_status('友好镜'))
            self.assertEqual(bird.get_skill('friendly_mirror').uses_this_battle, 1)
            self.end_turn(battle, bird)
        also_magic_immune.magic_immunity = True
        self.assertIs(battle.current_turn_unit(), electric)
        self.assertEqual(electric.stat('attack'), 3)
        self.assertTrue(all(unit.current_hp == 8 and not unit.has_status('电风') for unit in targets))
        self.play(battle, dict(type='move', unit_id=electric.unit_id, x=5, y=5))
        cast = self.east_wind(electric)
        self.play(battle, cast)

        self.assertEqual((damage_only.current_hp, damage_only.get_status('电风').duration,
                          damage_only.stat('speed')), (8, 2, 3))
        self.assertEqual((also_magic_immune.current_hp, also_magic_immune.has_status('电风'),
                          also_magic_immune.stat('speed')), (8, False, 4))
        self.assertEqual((plain.current_hp, plain.get_status('电风').duration, plain.stat('speed')),
                         (7.75, 2, 3))
        atomic_json(Path('outcome.json'), dict(action=cast,
            damage_only=dict(hp=damage_only.current_hp, sealed=damage_only.has_status('电风')),
            also_magic_immune=dict(hp=also_magic_immune.current_hp, sealed=also_magic_immune.has_status('电风')),
            unprotected=dict(hp=plain.current_hp, sealed=plain.has_status('电风'))))

    def free_reactions_and_independent_seal_survive_electric_wind(self):
        electric, fire, kiku = (create_hero(code, side) for code, side in
                               (('excel_r166', 1), ('fire_funeral', 2), ('excel_r379', 1)))
        electric.base_attack_actions_per_turn = 2
        battle = self.make_board([(electric, 3, 5), (fire, 6, 5), (kiku, 8, 5)], (electric, kiku, fire))
        for unit in (electric, fire):
            unit.current_hp = unit.max_health = 8
        self.play(battle, dict(type='move', unit_id=electric.unit_id, x=4, y=5))
        wind = self.east_wind(electric)
        battle.perform_action(wind)
        self.assertEqual(self.offered(battle, fire).get('knockback'), 'skill')
        self.settle(battle)
        self.assertEqual(fire.get_status('电风').duration, 2)

        attack = dict(type='attack', unit_id=electric.unit_id, target_unit_id=fire.unit_id)
        knockback = dict(type='chain_react', unit_id=fire.unit_id, action_code='knockback')
        hp, mana, ordinary_uses = fire.current_hp, fire.current_mana, fire.attacks_used
        defense = fire.stat('defense')
        damage = battle.damage_rule.calculate_damage(electric.stat('attack'), defense)
        blocked = battle.damage_rule.calculate_damage(electric.stat('attack'), defense + 1)
        self.assertLess(blocked, damage)
        battle.perform_action(attack)
        sealed_options = self.offered(battle, fire)
        self.assertNotIn('knockback', sealed_options)
        self.assertEqual((sealed_options.get('block'), sealed_options.get('counter')),
                         ('reaction_action', 'reaction_action'))
        self.play(battle, dict(knockback, action_code='block'))
        self.assertEqual((fire.current_hp, fire.current_mana, fire.stat('defense'), fire.attacks_used),
                         (hp - blocked, mana, defense, ordinary_uses))
        self.assertFalse(fire.has_status('格挡'))

        source_hp = electric.current_hp
        counter_damage = battle.damage_rule.calculate_damage(fire.stat('attack'), electric.stat('defense'))
        battle.perform_action(attack)
        self.assertEqual(self.offered(battle, fire).get('counter'), 'reaction_action')
        self.play(battle, dict(knockback, action_code='counter'))
        self.assertEqual((electric.current_hp, fire.current_mana, fire.attacks_used),
                         (source_hp - counter_damage, mana, ordinary_uses))

        self.end_turn(battle, electric)
        self.play(battle, dict(type='move', unit_id=kiku.unit_id, x=7, y=6))
        independent = self.skill(kiku, 'sun_slash', target_unit_id=fire.unit_id)
        self.play(battle, independent)
        seal = fire.get_status('被动封锁')
        self.assertEqual((fire.get_status('电风').duration, seal.duration), (2, 3))
        self.end_turn(battle, kiku)
        self.play(battle, dict(type='move', unit_id=fire.unit_id, x=7, y=5))
        self.assertEqual(fire.position, core.Position(7, 5))
        self.end_turn(battle, fire)
        self.assertEqual((fire.get_status('电风').duration, seal.duration), (1, 2))
        self.end_turn(battle, electric)
        self.end_turn(battle, kiku)
        self.end_turn(battle, fire)
        self.assertFalse(fire.has_status('电风'))
        self.assertIs(fire.get_status('被动封锁'), seal)
        self.assertEqual(seal.duration, 1)

        battle.perform_action(attack)
        remaining_options = self.offered(battle, fire)
        self.assertNotIn('knockback', remaining_options)
        with self.assertRaises(core.ActionError):
            battle.perform_action(knockback)
        self.settle(battle)
        self.end_turn(battle, electric)
        self.end_turn(battle, kiku)
        base_defense = fire.stat('defense')
        self.play(battle, self.skill(fire, 'harden'))
        self.assertEqual(fire.stat('defense'), base_defense + 1)
        self.end_turn(battle, fire)
        self.assertFalse(fire.has_status('被动封锁'))
        battle.perform_action(attack)
        restored_options = self.offered(battle, fire)
        self.assertEqual(restored_options.get('knockback'), 'skill')
        mana = fire.current_mana
        self.play(battle, knockback)
        self.assertEqual((fire.current_mana, fire.get_skill('knockback').uses_this_battle), (mana - 1, 1))
        atomic_json(Path('outcome.json'), dict(wind=wind, separately_sealed_by=independent,
            while_sealed=sealed_options, independently_sealed_after_expiry=remaining_options,
            after_independent_expiry=restored_options, blocked_damage=blocked, counter_damage=counter_damage))
