"""天火与烈日自然回魔的 R173 正式战斗对照。"""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class BlazingSunAudit(MirrorCommonAudit):
    sky_code = "sky_fire"

    def current_weather(self, board):
        return [effect for effect in board.field_effects
                if getattr(effect, "weather_name", None) == "烈日"]

    def cast_sun(self, board, actor):
        self.play(board, self.skill(actor, self.sky_code))

    def next_turn(self, board, unit):
        self.play(board, {"type": "end_turn"})
        self.assertIs(board.current_turn_unit(), unit)

    def attack(self, source, target):
        return {"type": "attack", "unit_id": source.unit_id, "target_unit_id": target.unit_id}

    def weather_choice_board(self, *, favorable):
        actor = create_hero("excel_r173", 1)
        fire = create_hero("fire_funeral", 1 if favorable else 2)
        water = create_hero("excel_r272", 2 if favorable else 1)
        members = [(actor, 1, 1), (fire, 8, 4), (water, 9, 4)]
        board = self.make_board(members, (actor, fire, water))
        for unit in board.all_units():
            unit.cannot_move = True
            if unit not in (actor, fire, water):
                unit.cannot_attack = unit.cannot_use_skills = True
        for code in ("blaze_breath", "blazing_charge", "fire_vortex"):
            actor.get_skill(code).cooldown_remaining = 1
        actor.current_mana = actor.max_mana()
        fire.current_mana = water.current_mana = 0
        fire.cannot_use_skills = water.cannot_use_skills = True
        water.cannot_attack = True
        water.base_stats.defense, water.current_hp = 4, 0.75
        return board, actor, fire, water

    def standard_ai_casts_sun_when_it_turns_a_real_attack_lethal(self):
        board, actor, fire, water = self.weather_choice_board(favorable=True)
        self.save_board(board, actor, "烈日令己方火葬者正式普攻击破守4的0.75血水将")
        baseline = self.restore()
        baseline_fire, baseline_water = (baseline.get_unit(unit.unit_id) for unit in (fire, water))
        self.next_turn(baseline, baseline_fire)
        self.play(baseline, self.attack(baseline_fire, baseline_water))
        self.assertEqual(baseline_water.current_hp, 0.25)

        self.cast_sun(board, actor)
        self.assertEqual(
            (actor.current_mana, actor.get_skill(self.sky_code).uses_this_battle,
             self.current_weather(board)[0].duration), (actor.max_mana(), 1, 3))
        self.next_turn(board, fire)
        self.play(board, self.attack(fire, water))
        self.assertNotIn(water.unit_id, board.units)

        standard = self.restore()
        owner, attacker, target = (standard.get_unit(unit.unit_id) for unit in (actor, fire, water))
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), "standard")
        atomic_json(Path("outcome.json"), dict(standard=chosen, no_sun_target_hp=baseline_water.current_hp,
                                             manual_target_destroyed=True))
        self.assertEqual((chosen or {}).get("skill_code"), self.sky_code)
        self.play(standard, chosen)
        self.assertTrue(standard.unit_in_weather("烈日", attacker))
        self.next_turn(standard, attacker)
        self.play(standard, self.attack(attacker, target))
        self.assertNotIn(target.unit_id, standard.units)
        atomic_json(Path("outcome.json"), dict(standard=chosen, no_sun_target_hp=baseline_water.current_hp,
                                             manual_target_destroyed=True, standard_target_destroyed=True,
                                             paid_mana=0, field_rounds=3))

    def standard_ai_holds_sun_when_it_would_give_the_enemy_a_kill(self):
        board, actor, fire, water = self.weather_choice_board(favorable=False)
        self.save_board(board, actor, "敌方火葬者可攻击己方0.75血水将，只有误开烈日时可击破")
        self.cast_sun(board, actor)
        self.assertTrue(board.unit_in_weather("烈日", fire))
        self.next_turn(board, fire)
        self.play(board, self.attack(fire, water))
        self.assertNotIn(water.unit_id, board.units)

        standard = self.restore()
        owner, attacker, ally = (standard.get_unit(unit.unit_id) for unit in (actor, fire, water))
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), "standard")
        atomic_json(Path("outcome.json"), dict(standard=chosen, manual_ally_destroyed=True))
        self.assertNotEqual((chosen or {}).get("skill_code"), self.sky_code)
        self.assertEqual(owner.get_skill(self.sky_code).uses_this_battle, 0)
        self.next_turn(standard, attacker)
        self.play(standard, self.attack(attacker, ally))
        self.assertEqual(ally.current_hp, 0.25)
        atomic_json(Path("outcome.json"), dict(standard=chosen, manual_ally_destroyed=True,
                                             standard_ally_hp=ally.current_hp, skill_uses=0))

    def sun_follows_real_turn_clock_and_only_regenerates_its_owner(self):
        owner = create_hero("excel_r173", 1)
        rival = create_hero("excel_r272", 2)
        slow = create_hero("bard", 1)
        slow.base_stats.speed = 1
        board = self.make_board([(owner, 5, 5), (rival, 11, 6), (slow, 13, 2)], (owner, rival))
        board.add_field_effect(SimpleGlobalWeatherEffect("天空圣域"), source=owner)
        owner.current_mana = 0
        rival.current_mana = 0
        self.assertEqual((owner.stat("speed"), rival.stat("speed"), slow.stat("speed")), (3, 2, 1))

        self.cast_sun(board, owner)
        weather, = self.current_weather(board)
        self.assertTrue(board.has_weather("天空圣域"))
        self.assertEqual((weather.duration, owner.current_mana), (3, 0))
        self.assertEqual((owner.stat("speed"), rival.stat("speed"), slow.stat("speed")), (2, 1, 1))
        with self.assertRaises(ActionError):
            self.cast_sun(board, owner)

        self.next_turn(board, rival)
        self.assertEqual((weather.duration, owner.current_mana, rival.current_mana), (2, 0, 0))
        started = (perf_counter(), process_time())
        self.next_turn(board, owner)
        sample = [(perf_counter() - started[0]) * 1000, (process_time() - started[1]) * 1000]
        self.assertEqual((weather.duration, owner.current_mana), (1, 1))
        atomic_json(Path("trigger.json"), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec["seed"], candidates=1, choice={"type": "end_turn"},
                    verified_components=["SunnyManaTrait"], samples_wall_cpu_ms=[sample],
                    selection="烈日仍在的实际本人回合开始，自动回复1魔"))
        self.next_turn(board, rival)
        self.assertEqual(self.current_weather(board), [])
        self.assertTrue(board.has_weather("天空圣域"))
        self.assertEqual((owner.stat("speed"), rival.stat("speed"), slow.stat("speed")), (3, 2, 1))
        self.next_turn(board, owner)
        self.assertEqual((owner.current_mana, owner.get_skill(self.sky_code).uses_this_battle), (1, 1))
        with self.assertRaises(ActionError):
            self.cast_sun(board, owner)

        capped, same, other = (create_hero("excel_r173", side) for side in (1, 1, 2))
        contrast = self.make_board([(capped, 5, 5), (same, 9, 4), (other, 11, 6)], (capped, same, other))
        capped.current_mana = capped.max_mana() - 0.25
        self.cast_sun(contrast, capped)
        self.next_turn(contrast, same)
        self.assertEqual(self.current_weather(contrast)[0].duration, 2)
        self.cast_sun(contrast, same)
        actual = self.current_weather(contrast)
        self.assertEqual(len(actual), 1)
        self.assertEqual((actual[0].duration, capped.stat("speed")), (3, 2))
        self.next_turn(contrast, other)
        self.next_turn(contrast, capped)
        self.assertEqual((capped.current_mana, actual[0].duration), (capped.max_mana(), 1))
        atomic_json(Path("outcome.json"), dict(clock=[3, 2, 1, 0], mana_without_sun=owner.current_mana,
                                             capped_mana=capped.current_mana, merged_weather_count=len(actual),
                                             retained_other_weather="天空圣域"))

    def sun_applies_to_original_fire_and_water_families(self):
        def run(cast):
            owner = create_hero("excel_r173", 1)
            water = create_hero("excel_r272", 2)
            fire_child, water_child = (create_hero("bard", side) for side in (1, 2))
            fire_target, water_target = (create_hero("bard", 2) for _ in range(2))
            for summon, original in ((fire_child, owner), (water_child, water)):
                summon.is_summon = True
                summon.summoner_id = original.unit_id
                summon.can_act_on_entry_turn = True
                summon.base_stats.attack = 4
            members = [(owner, 5, 5), (water, 8, 5), (fire_child, 6, 7), (water_child, 8, 8),
                       (fire_target, 6, 8), (water_target, 9, 8)]
            board = self.make_board(members, (owner, water))
            board.transfer_unit_control(water_child, owner)
            for target in (owner, water, fire_target, water_target):
                target.max_health = target.current_hp = 3
                target.base_stats.defense = 4
            water.base_stats.attack = 4
            if cast:
                self.cast_sun(board, owner)
            self.assertEqual((fire_child.player_id, water_child.player_id, water.player_id), (1, 1, 2))
            self.assertEqual((fire_child.summoner_id, water_child.summoner_id), (owner.unit_id, water.unit_id))
            self.assertEqual(board.unit_turn_slot_id(water_child), water.unit_id)
            self.play(board, self.attack(fire_child, fire_target))
            self.play(board, self.skill(owner, "blaze_breath", cells=[dict(x=x, y=y)
                          for x in (8, 9) for y in (5, 6)]))
            self.next_turn(board, water)
            self.play(board, self.skill(water, "water_wave_cannon", cells=[dict(x=x, y=y)
                          for x in (4, 5) for y in (4, 5)]))
            self.next_turn(board, water)
            self.assertEqual(board.active_player, 1)
            self.play(board, self.attack(water_child, water_target))
            return (fire_target.current_hp, water_target.current_hp, water.current_hp, owner.current_hp)

        cold, warm = run(False), run(True)
        self.assertEqual(cold, (2.5, 2.5, 2.5, 2.5))
        self.assertEqual(warm, (2, 2.75, 2, 2.75))
        atomic_json(Path("outcome.json"), dict(no_sun_hp=cold, sun_hp=warm,
                    recipients=["火系召唤物普攻", "夺权的水系召唤物普攻", "暴热之火爆炎", "水魔导师水波炮"]))
