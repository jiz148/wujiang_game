"""R187 native Pandemonium recipients, spell declaration and weather lifetime."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DemonWeatherAudit(MirrorCommonAudit):
    @staticmethod
    def global_weather(board, name):
        return [effect for effect in board.field_effects
                if getattr(effect, 'global_weather', False)
                and board.canonical_weather_name(getattr(effect, 'weather_name', '')) == name]

    @staticmethod
    def stats(unit):
        return unit.stat('attack'), unit.stat('speed')

    def native_demon_summons_and_both_sides_gain_only_their_eligible_weather(self):
        actor, rival, remi, second_remi, sea, neutral = (
            create_hero(code, player) for code, player in (
                ('excel_r187', 1), ('excel_r187', 2), ('excel_r056', 1),
                ('excel_r056', 2), ('excel_r176', 1), ('bard', 2)))
        board = self.make_board([(actor, 3, 6), (rival, 11, 5), (remi, 4, 4), (second_remi, 9, 4),
                                 (sea, 4, 8), (neutral, 11, 8)], (remi, second_remi, sea, actor, rival, neutral))
        second_remi.magic_immunity = True

        def summon(owner, code, x, y, child_code, replacement_x):
            space = core.Position(x, y)
            filler = next(unit for unit in board.all_units() if unit.position == core.Position(replacement_x, 12))
            board.remove_unit(filler)
            self.play(board, self.skill(owner, code, **space.to_dict()))
            child = next(unit for unit in board.all_units() if unit.position == space)
            self.assertEqual((child.hero_code, child.summoner_id, child.player_id, child.is_summon),
                             (child_code, owner.unit_id, owner.player_id, True))
            return child

        allied_bat = summon(remi, 'summon_remi_bat', 5, 4, 'remi_bat', 1)
        self.advance(board, second_remi)
        opposing_bat = summon(second_remi, 'summon_remi_bat', 8, 4, 'remi_bat', 2)
        self.advance(board, sea)
        fish = summon(sea, 'sea_spine_fish', 5, 8, 'sea_spine_fish', 3)
        self.advance(board, actor)
        self.assertEqual((allied_bat.original_weather_race, opposing_bat.original_weather_race, fish.original_weather_race),
                         ('恶魔', '恶魔', sea.race))
        self.assertNotEqual(fish.original_weather_race, '恶魔')
        self.assertTrue(second_remi.magic_immunity)
        actual_units = len(board.all_units())
        self.assertEqual(actual_units, 30)
        actor.current_mana = 0
        self.save_board(board, actor, '双方正式召唤两只蝙蝠和非恶魔海刺鱼，法术免疫恶魔在原盘')
        lineup = (actor, rival, remi, second_remi, allied_bat, opposing_bat, sea, fish, neutral)
        base = {unit.unit_id: self.stats(unit) for unit in lineup}

        cast = self.skill(actor, 'pandemonium')
        skill = actor.get_skill('pandemonium')
        preview = skill.preview(board, actor)
        self.assertEqual((preview['target_unit_ids'], preview['cells'], preview['requires_target']), ([], [], False))
        queued = board.build_queued_action(cast)
        self.assertEqual((queued.target_unit_ids, queued.target_cells, queued.hostile), ([actor.unit_id], board.unit_cells(actor), False))
        wall, cpu = perf_counter(), process_time()
        board.perform_action(cast)
        self.assertIsNone(board.pending_chain)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((actor.current_mana, skill.uses_this_battle), (0, 1))
        weather, = self.global_weather(board, '万魔殿')
        self.assertEqual((weather.duration, weather.weather_owner_player_ids), (None, {actor.player_id}))
        leaders = {actor.unit_id, rival.unit_id}
        demons = leaders | {unit.unit_id for unit in (remi, second_remi, allied_bat, opposing_bat)}
        self.assertTrue(all(board.unit_in_weather('万魔殿', unit) for unit in lineup))
        for unit in lineup:
            old_attack, old_speed = base[unit.unit_id]
            self.assertEqual(self.stats(unit),
                             (old_attack + int(unit.unit_id in demons), old_speed + 3 * int(unit.unit_id in leaders)))

        slot = board.unit_turn_slot_id(allied_bat)
        board.transfer_unit_control(allied_bat, neutral)
        board.transfer_unit_control(fish, rival)
        self.assertEqual((allied_bat.player_id, fish.player_id), (2, 2))
        self.assertEqual((allied_bat.summoner_id, fish.summoner_id, board.unit_turn_slot_id(allied_bat)),
                         (remi.unit_id, sea.unit_id, slot))
        self.assertEqual((allied_bat.original_weather_race, fish.original_weather_race), ('恶魔', sea.race))
        self.assertEqual((allied_bat.stat('attack'), fish.stat('attack')),
                         (base[allied_bat.unit_id][0] + 1, base[fish.unit_id][0]))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=1, choice=cast,
                    verified_components=['PandemoniumSpeedTrait'], samples_wall_cpu_ms=[elapsed],
                    selection='正式万魔殿施放，双方首领实际速+3'))
        atomic_json(Path('outcome.json'), dict(action=cast, declaration=dict(targets=queued.target_unit_ids,
                    cells=[cell.to_dict() for cell in queued.target_cells]), original_stats=base,
                    effective_stats={unit.unit_id: self.stats(unit) for unit in lineup},
                    magic_immune_demon=second_remi.unit_id,
                    controlled={allied_bat.unit_id: allied_bat.original_weather_race,
                                fish.unit_id: fish.original_weather_race}))

    def permanent_same_weather_merges_without_replacing_distinct_weather_or_dying_with_owner(self):
        actor, rival, sunny, gunner, reserve = (create_hero(code, player) for code, player in (
            ('excel_r187', 1), ('excel_r187', 2), ('excel_r173', 1),
            ('elite_soldier', 2), ('bard', 1)))
        board = self.make_board([(actor, 5, 5), (rival, 11, 9), (sunny, 1, 1),
                                 (gunner, 5, 2), (reserve, 13, 10)], (actor, sunny, gunner, rival, reserve))
        actor.current_hp, actor.current_mana = 0.125, 0
        rival.current_mana = 0
        own_cast = self.skill(actor, 'pandemonium')
        self.save_board(board, actor, '同方先万魔殿后烈日，只有一方持有万魔殿时原施术者真正阵亡')
        self.play(board, own_cast)
        weather, = self.global_weather(board, '万魔殿')
        self.assertEqual((weather.duration, weather.weather_owner_player_ids, self.stats(actor), self.stats(rival)),
                         (None, {1}, (4, 6), (4, 6)))
        with self.assertRaises(core.ActionError):
            board.perform_action(own_cast)
        self.assertEqual(actor.get_skill('pandemonium').uses_this_battle, 1)

        self.advance(board, sunny)
        sun_cast = self.skill(sunny, 'sky_fire')
        self.play(board, sun_cast)
        sun, = self.global_weather(board, '烈日')
        self.assertEqual((sun.duration, sun.weather_owner_player_ids, weather.weather_owner_player_ids,
                          self.stats(actor), self.stats(rival)),
                         (3, {1}, {1}, (4, 5), (4, 5)))
        self.assertIn(weather, self.global_weather(board, '万魔殿'))

        self.advance(board, gunner)
        line = next(cells for cells in gunner.get_skill('machine_gun').patterns(board, gunner)
                    if {unit.unit_id for unit in board.effect_units_at_cells(cells)} == {actor.unit_id})
        killed = self.skill(gunner, 'machine_gun', cells=[cell.to_dict() for cell in line])
        self.play(board, killed)
        self.assertNotIn(actor.unit_id, board.units)
        self.assertIn(weather, self.global_weather(board, '万魔殿'))
        self.assertEqual((weather.duration, weather.weather_owner_player_ids, self.stats(rival)), (None, {1}, (4, 5)))

        self.advance(board, rival)
        self.assertEqual(sun.duration, 1)
        self.play(board, self.skill(rival, 'pandemonium'))
        self.assertEqual(self.global_weather(board, '万魔殿'), [weather])
        self.assertEqual((weather.duration, weather.weather_owner_player_ids, self.stats(rival)),
                         (None, {1, 2}, (4, 5)))
        self.advance(board, reserve)
        self.assertEqual(self.global_weather(board, '烈日'), [])
        self.assertEqual((weather.duration, weather.weather_owner_player_ids, self.stats(rival)), (None, {1, 2}, (4, 6)))
        rival.add_status(StatModifierStatus('独立已有增益', attack_delta=2, speed_delta=1), source=rival)
        self.assertEqual(self.stats(rival), (6, 7))
        board.remove_field_effect(weather)
        self.assertEqual((self.global_weather(board, '万魔殿'), self.stats(rival)), ([], (5, 4)))
        atomic_json(Path('outcome.json'), dict(cast=own_cast, sun=sun_cast, owner_killed_by=killed,
                    persisted_after_death=True, same_name_owned_by=[1, 2],
                    distinct_sun_expired=True, final_stats=self.stats(rival)))
