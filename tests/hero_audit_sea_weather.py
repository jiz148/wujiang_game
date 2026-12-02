"""R176 formal weather, owner-turn recovery and mixed-weather boundaries."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.mechanics.water_weather import WaterWeatherField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SeaWeatherAudit(MirrorCommonAudit):
    wave = 'sea_emperor_wave'

    def local_board(self):
        actor, friend, enemy = (create_hero(code, side) for code, side in (
            ('excel_r176', 1), ('bard', 1), ('bard', 2)))
        battle = self.make_board([(actor, 4, 5), (friend, 4, 6), (enemy, 7, 5)], (actor, friend, enemy))
        actor.current_mana = friend.current_mana = enemy.current_mana = 0
        enemy.current_hp = enemy.max_health = 20
        cast = self.skill(actor, self.wave, cells=[dict(x=x, y=y) for y in (5, 6) for x in (6, 7)])
        return battle, actor, friend, enemy, cast

    def atlantis_adds_global_sea_and_outlasts_local_weather(self):
        actor = create_hero('excel_r176', 1)
        enemy = create_hero('elite_soldier', 2)
        water_friends = [create_hero('excel_r176', 1) for _ in range(8)]
        distant = water_friends[0]
        pieces = [(actor, 1, 2), (enemy, 13, 5), (distant, 12, 5)]
        pieces.extend((unit, 8 + i, 9) for i, unit in enumerate(water_friends[1:]))
        battle = self.make_board(pieces, (actor, enemy, distant))
        actor.current_mana, enemy.current_mana, distant.current_mana = 0, 0, 0
        enemy.base_stats.attack = 1
        distant.current_hp = distant.max_health = 20
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=2, y=2))
        battle.add_field_effect(WaterWeatherField('大海', [core.Position(2, 2)], duration=1), source=actor)
        battle.add_field_effect(SimpleGlobalWeatherEffect('烈日'), source=actor)
        self.assertTrue(battle.unit_in_weather('大海', actor))
        self.assertFalse(battle.unit_in_weather('大海', distant))
        self.assertEqual((actor.stat('speed'), distant.stat('speed')), (4, 3))
        self.save_board(battle, actor, '水系远处友军得海增益，海皇已走完普通移动，局部大海和烈日均在场')
        cast = self.skill(actor, 'atlantis')

        def apply(world, action):
            owner, shooter, recipient = (world.get_unit(unit.unit_id) for unit in (actor, enemy, distant))
            skill = owner.get_skill('atlantis')
            self.play(world, action)
            global_seas = [effect for effect in world.field_effects if getattr(effect, 'global_weather', False)
                           and effect.weather_name == '大海']
            local_seas = [effect for effect in world.field_effects if isinstance(effect, WaterWeatherField)
                          and effect.weather_name == '大海']
            self.assertEqual((len(global_seas), len(local_seas), owner.current_mana), (1, 1, 0))
            global_sea, local_sea = global_seas[0], local_seas[0]
            self.assertEqual((global_sea.duration, global_sea.weather_owner_player_ids), (None, {owner.player_id}))
            self.assertTrue(all(world.unit_in_weather('大海', unit) for unit in world.all_units() if unit.alive))
            self.assertTrue(world.unit_in_weather('烈日', owner))
            self.assertTrue(world.unit_in_weather('烈日', shooter))
            self.assertEqual((owner.stat('speed'), recipient.stat('speed'), shooter.stat('speed')),
                             (4, 4, shooter.base_stats.speed))
            self.assertTrue(world.unit_passes_through_units(owner))
            self.assertTrue(world.unit_passes_through_units(recipient))
            self.assertFalse(world.unit_passes_through_units(shooter))
            self.assertEqual(skill.uses_this_battle, 1)
            with self.assertRaises(core.ActionError):
                world.perform_action(action)
            self.advance(world, shooter)
            self.assertNotIn(local_sea, world.field_effects)
            self.assertIn(global_sea, world.field_effects)
            self.assertEqual((owner.stat('speed'), recipient.stat('speed')), (4, 4))
            self.assertGreater(world.damage_rule.calculate_damage(shooter.stat('attack'), recipient.stat('defense')), 0)
            gun = self.skill(shooter, 'machine_gun', cells=[dict(x=x, y=5) for x in (12, 11, 10)])
            self.play(world, gun)
            self.assertEqual((shooter.get_skill('machine_gun').uses_this_turn, recipient.current_hp), (1, 20))
            self.advance(world, owner)
            self.assertIn(global_sea, world.field_effects)
            self.assertTrue(world.unit_in_weather('烈日', owner))
            with self.assertRaises(core.ActionError):
                world.perform_action(action)
            return dict(cast=action, weather=sorted(effect.weather_name for effect in world.field_effects),
                        local_expired=True, owner_speed=owner.stat('speed'), distant_water_speed=recipient.stat('speed'),
                        non_water_skill_hp=recipient.current_hp)

        control = apply(battle, cast)
        restored = self.restore()
        selected, _ = ai.choose_turn_bundle_action(restored, restored.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=control, standard_cast=selected))
        self.assertEqual({key: selected.get(key) for key in cast}, cast)
        standard = apply(restored, selected)
        self.assertEqual({k: v for k, v in standard.items() if k != 'cast'},
                         {k: v for k, v in control.items() if k != 'cast'})
        atomic_json(Path('outcome.json'), dict(manual=control, standard=standard))

    def natural_mana_and_sea_free_skill_follow_only_the_owners_turn(self):
        battle, actor, friend, enemy, cast = self.local_board()
        battle.add_field_effect(WaterWeatherField('大海', [core.Position(5, 5)], duration=None), source=friend)
        wave = actor.get_skill(self.wave)
        trait = next(part for part in actor.traits if part.name == '大海恩典')
        self.assertFalse(battle.unit_in_weather('大海', actor))
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        self.advance(battle, friend)
        self.assertEqual(actor.current_mana, 0)
        self.advance(battle, enemy)
        self.assertEqual(actor.current_mana, 0)
        self.save_board(battle, actor, '无海覆盖且魔为零，敌将交班至海皇本人轮触发自然回魔')
        wall_time, cpu_time = perf_counter(), process_time()
        self.advance(battle, actor)
        elapsed = [(perf_counter() - wall_time) * 1000, (process_time() - cpu_time) * 1000]
        self.assertEqual(actor.current_mana, 1)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
                    selection='敌将正式交班至海皇本人轮初', before=0, after=actor.current_mana,
                    samples_wall_cpu_ms=[elapsed], verified_components=['NaturalManaRecoveryTrait']))
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=5, y=5))
        self.assertTrue(battle.unit_in_weather('大海', actor))
        self.assertEqual((actor.stat('speed'), wave.mana_cost_for_payload(battle, actor, cast)), (4, 0))
        wet_damage = battle.damage_rule.calculate_damage(actor.stat('attack') + 1, enemy.stat('defense'))
        self.play(battle, cast)
        self.assertEqual((actor.current_mana, wave.uses_this_turn, trait.used_turn_number, enemy.current_hp),
                         (1, 0, battle.turn_number, 20 - wet_damage))
        self.advance(battle, actor)
        self.assertEqual(actor.current_mana, 2)
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=4, y=5))
        self.assertFalse(battle.unit_in_weather('大海', actor))
        self.assertEqual((actor.stat('speed'), wave.mana_cost_for_payload(battle, actor, cast)), (3, 2))
        dry_damage = battle.damage_rule.calculate_damage(actor.stat('attack'), enemy.stat('defense'))
        before_dry = enemy.current_hp
        self.play(battle, cast)
        self.assertEqual((actor.current_mana, wave.uses_this_turn, enemy.current_hp),
                         (0, 1, before_dry - dry_damage))
        self.assertGreater(wet_damage, dry_damage)
        actor.current_mana = actor.max_mana()
        self.advance(battle, actor)
        self.assertEqual(actor.current_mana, actor.max_mana())
        atomic_json(Path('outcome.json'), dict(natural_owner_recovery=1, matches_cap=True,
                    sea_entry_damage=wet_damage, after_leaving_damage=dry_damage, left_sea_paid=2))

    def coexisting_weather_does_not_grant_the_only_sea_free_skill(self):
        battle, actor, friend, enemy, cast = self.local_board()
        battle.add_field_effect(SimpleGlobalWeatherEffect('烈日'), source=friend)
        wave = actor.get_skill(self.wave)
        self.assertTrue(battle.unit_in_weather('烈日', actor))
        self.assertFalse(battle.unit_in_weather('大海', actor))
        atlantis = self.skill(actor, 'atlantis')
        self.play(battle, atlantis)
        self.assertTrue(battle.unit_in_weather('大海', actor))
        self.assertTrue(battle.unit_in_weather('烈日', actor))
        weather = sorted(effect.weather_name for effect in battle.field_effects
                         if getattr(effect, 'global_weather', False) and effect.weather_is_active(battle))
        self.assertEqual((weather, actor.current_mana, actor.get_skill('atlantis').uses_this_battle), (['大海', '烈日'], 0, 1))
        self.save_board(battle, actor, '零魔海皇在烈日还存在时实放亚特兰蒂斯，两种全局天气同时生效')
        quoted_cost = wave.mana_cost_for_payload(battle, actor, cast)
        before = enemy.current_hp
        try:
            self.play(battle, cast)
        except core.ActionError as error:
            rejected = str(error)
        else:
            rejected = None
        result = dict(atlantis=atlantis, weather=weather, cast=cast, mana=actor.current_mana, quoted_cost=quoted_cost, rejected=rejected,
                      ordinary_uses=wave.uses_this_turn, target_hp_before=before, target_hp_after=enemy.current_hp)
        atomic_json(Path('outcome.json'), result)
        self.assertEqual(quoted_cost, 2)
        self.assertIsNotNone(rejected)
        self.assertEqual((actor.current_mana, enemy.current_hp, wave.uses_this_turn), (0, before, 0))
        actor.current_mana = 2
        self.play(battle, cast)
        self.assertEqual((actor.current_mana, wave.uses_this_turn), (0, 1))
        self.assertLess(enemy.current_hp, before)
        atomic_json(Path('outcome.json'), result | dict(paid_target_hp_after=enemy.current_hp))
