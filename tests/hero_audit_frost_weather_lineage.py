"""R216 Frost remains global and follows the original summoner, not the controller."""
import random

from hero_audit_frost_dragon_edges import FrostDragonEdges
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.yasha_ship import YashaFourLegShip


class FrostWeatherLineage(FrostDragonEdges):
    def frost_keeps_original_ice_and_nonice_summon_eligibility_after_real_control_transfer(self):
        nonice = create_hero('bard', 2)
        battle, dragon = self.board((nonice, (12, 4)))
        ice_child, nonice_child = YashaFourLegShip(1), YashaFourLegShip(2)
        # Genuine summon enrollment for two identical neutral bodies. R216
        # owns no native summon action, so enrollment itself is the fixture.
        battle.summon_unit(ice_child, Position(2, 7), summoner=dragon)
        battle.summon_unit(nonice_child, Position(10, 7), summoner=nonice)
        self.assertTrue(ice_child.is_summon and nonice_child.is_summon)
        self.assertEqual((ice_child.summoner_id, nonice_child.summoner_id), (dragon.unit_id, nonice.unit_id))
        self.assertEqual(ice_child.attribute, nonice_child.attribute)

        def observe(unit):
            skill = unit.get_skill('yasha_ship_rush')
            return dict(side=unit.player_id, original_summoner=unit.summoner_id,
                        actual_controller=battle.controlling_hero_id(unit), position=unit.position.to_dict(),
                        speed=unit.stat('speed'), fee=skill.mana_cost_for_payload(battle, unit, {}))

        pre_frost = [observe(unit) for unit in (ice_child, nonice_child)]
        self.play(battle, self.skill(dragon, 'frost_weather'))
        original_control = [observe(unit) for unit in (ice_child, nonice_child)]
        battle.transfer_unit_control(ice_child, nonice)
        battle.transfer_unit_control(nonice_child, dragon)
        transferred = [observe(unit) for unit in (ice_child, nonice_child)]
        self.evidence(ice_hero=dragon.unit_id, nonice_hero=nonice.unit_id, no_frost=pre_frost,
                      frost_before_transfer=original_control, frost_after_transfer=transferred,
                      enrollment='两条召唤关系均用正式召唤入口建立，然后用正式控制权转移逻辑交换控制者。')
        self.assertEqual([(row['speed'], row['fee']) for row in pre_frost], [(3, 0), (3, 0)])
        self.assertEqual([(row['speed'], row['fee']) for row in original_control], [(3, 0), (2, 1)])
        self.assertEqual([row['side'] for row in transferred], [2, 1])
        self.assertEqual([row['actual_controller'] for row in transferred], [nonice.unit_id, dragon.unit_id])
        self.assertEqual([row['original_summoner'] for row in transferred], [dragon.unit_id, nonice.unit_id])
        self.assertEqual([row['position'] for row in transferred], [row['position'] for row in original_control])
        self.assertEqual([(row['speed'], row['fee']) for row in transferred], [(3, 0), (2, 1)])

    def same_frost_does_not_stack_coexists_with_real_sun_and_survives_caster_death(self):
        sun_caster = create_hero('excel_r173', 1)
        foe = create_hero('bard', 2)
        battle, dragon = self.board((sun_caster, (11, 10)), (foe, (7, 4)))
        foe.base_stats.attack = 8
        foe.base_stats.speed = 4
        own_spell = self.skill(dragon, 'frost_weather')
        foe_skill = foe.get_skill('defend_twice')
        base_fee = foe_skill.mana_cost_for_payload(battle, foe, {})
        self.assertEqual(foe.stat('speed'), 4)
        self.play(battle, own_spell)
        after_first = (foe.stat('speed'), foe_skill.mana_cost_for_payload(battle, foe, {}))
        self.play(battle, own_spell)
        after_repeat = (foe.stat('speed'), foe_skill.mana_cost_for_payload(battle, foe, {}))

        def count(name):
            return sum(getattr(effect, 'weather_name', None) == name for effect in battle.field_effects)

        self.assertEqual((after_first, after_repeat, count('寒霜')), ((3, base_fee + 1), (3, base_fee + 1), 1))
        self.assertEqual((dragon.stat('speed'), dragon.current_mana), (4, 0))
        self.advance(battle, sun_caster)
        sun_caster.current_mana = 1
        self.play(battle, self.skill(sun_caster, 'sky_fire'))
        self.assertEqual(sun_caster.current_mana, 0)
        self.assertEqual((count('寒霜'), count('烈日'), foe.stat('speed')), (1, 1, 2))
        self.assertEqual(foe_skill.mana_cost_for_payload(battle, foe, {}), base_fee + 1)
        self.advance(battle, foe)
        dragon.current_hp = 0.5
        random.seed(2)
        shot = dict(type='attack', unit_id=foe.unit_id, target_unit_id=dragon.unit_id, x=5, y=4)
        self.play(battle, shot)
        remainder = dict(frost=count('寒霜'), sun=count('烈日'), nonice_speed=foe.stat('speed'),
                         nonice_fee=foe_skill.mana_cost_for_payload(battle, foe, {}))
        self.evidence(frost_only=list(after_first), frost_repeated=list(after_repeat), true_sun_spell='sky_fire',
                      enemy_finishing_attack=shot, frost_caster_defeated=dragon.unit_id not in battle.units,
                      frost_damage_guard_log=[line for line in battle.logs if '青冰白玉龙寒霜免伤' in line],
                      weather_after_real_death=remainder)
        self.assertNotIn(dragon.unit_id, battle.units)
        self.assertEqual(remainder, dict(frost=1, sun=1, nonice_speed=2, nonice_fee=base_fee + 1))
