"""Official R188 declarations and turn advancement for native Sky Sanctuary."""
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class JeraSkyWeatherAudit(MirrorCommonAudit):
    @staticmethod
    def weather(board, name, *, global_only=True):
        return [effect for effect in board.field_effects
                if board.canonical_weather_name(getattr(effect, 'weather_name', '')) == name
                and (not global_only or getattr(effect, 'global_weather', False))]

    @staticmethod
    def supply(unit):
        return unit.max_mana(), unit.current_mana, unit.current_hp

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def angel_summons_and_both_sides_receive_capacity_and_their_own_slot_supply(self):
        actor, rival, sakura, rival_sakura, sea, mundane = (
            create_hero(code, side) for code, side in (
                ('excel_r188', 1), ('excel_r188', 2), ('excel_r034', 1),
                ('excel_r034', 2), ('excel_r176', 1), ('bard', 2)))
        board = self.make_board([(actor, 3, 7), (rival, 11, 7), (sakura, 4, 4),
                                 (rival_sakura, 9, 4), (sea, 4, 9), (mundane, 11, 9)],
                                (sakura, rival_sakura, sea, actor, rival, mundane))
        fillers = iter([unit for unit in board.all_units() if unit.position.y >= 12][:9])

        def activate_summon(owner, code, x, y, child_code, count):
            for _ in range(count):
                board.remove_unit(next(fillers))
            self.play(board, self.skill(owner, code, x=x, y=y))
            units = [unit for unit in board.all_units() if unit.summoner_id == owner.unit_id]
            self.assertEqual(len(units), count)
            self.assertTrue(all(unit.hero_code == child_code and unit.is_summon
                                and unit.player_id == owner.player_id for unit in units))
            return units

        ally_cannons = activate_summon(sakura, 'floating_cannons', 5, 4, 'floating_cannon', 4)
        self.advance(board, rival_sakura)
        enemy_cannons = activate_summon(rival_sakura, 'floating_cannons', 8, 4, 'floating_cannon', 4)
        self.advance(board, sea)
        fish, = activate_summon(sea, 'sea_spine_fish', 5, 9, 'sea_spine_fish', 1)
        self.advance(board, actor)
        self.assertEqual(len(board.all_units()), 30)
        eligible = (actor, rival, sakura, rival_sakura, *ally_cannons, *enemy_cannons)
        ineligible = (sea, fish, mundane)
        self.assertTrue(all(unit.race == '机械' and unit.magic_immunity
                            and unit.original_weather_race == '天使' for unit in (*ally_cannons, *enemy_cannons)))
        self.assertNotEqual(fish.original_weather_race, '天使')
        rival.magic_immunity = True
        rival.cannot_heal = True
        for unit in (*eligible, *ineligible):
            unit.max_health, unit.current_hp, unit.current_mana = 2, 1, 0
        base_caps = {unit.unit_id: unit.max_mana() for unit in (*eligible, *ineligible)}

        cast = self.skill(actor, 'sky_sanctuary')
        skill = actor.get_skill('sky_sanctuary')
        preview = skill.preview(board, actor)
        self.assertEqual((preview['target_unit_ids'], preview['cells'], preview['requires_target']), ([], [], False))
        queued = board.build_queued_action(cast)
        self.assertEqual((queued.target_unit_ids, queued.target_cells, queued.hostile),
                         ([actor.unit_id], board.unit_cells(actor), False))
        self.save_board(board, actor, '30单位，双方樱火实际布置八门浮游炮，另有原非天使召唤物；洁拉零魔可开永久全场天气。')
        self.play(board, cast)
        weather, = self.weather(board, '天空圣域')
        self.assertEqual((weather.duration, weather.weather_owner_player_ids, skill.uses_this_battle), (None, {1}, 1))
        self.assertTrue(all(board.unit_in_weather('天空的圣域', unit) for unit in (*eligible, *ineligible)))
        self.assertEqual([self.supply(unit) for unit in eligible], [
            (base_caps[unit.unit_id] + 1, 0, 1) for unit in eligible])
        self.assertEqual([self.supply(unit) for unit in ineligible], [
            (base_caps[unit.unit_id], 0, 1) for unit in ineligible])

        captured = ally_cannons[0]
        original_slot = board.unit_turn_slot_id(captured)
        board.transfer_unit_control(captured, mundane)
        board.transfer_unit_control(fish, rival)
        self.assertEqual((captured.player_id, captured.summoner_id, board.unit_turn_slot_id(captured),
                          fish.player_id, fish.summoner_id),
                         (2, sakura.unit_id, original_slot, 2, sea.unit_id))
        self.assertEqual((captured.max_mana(), fish.max_mana()),
                         (base_caps[captured.unit_id] + 1, base_caps[fish.unit_id]))

        self.advance(board, rival)
        self.assertEqual(self.supply(rival), (6, 1, 1))
        self.assertEqual(self.supply(actor), (6, 0, 1))
        self.assertEqual((captured.current_mana, captured.current_hp, fish.current_mana, fish.current_hp), (0, 1, 0, 1))
        self.advance(board, sakura)
        self.assertEqual((sakura.current_mana, sakura.current_hp), (1, 1.25))
        self.assertEqual([(unit.current_mana, unit.current_hp) for unit in ally_cannons], [(1, 1.25)] * 4)
        self.assertEqual([(unit.current_mana, unit.current_hp) for unit in enemy_cannons], [(0, 1)] * 4)
        self.advance(board, rival_sakura)
        self.assertEqual((rival_sakura.current_mana, rival_sakura.current_hp), (1, 1.25))
        self.assertEqual([(unit.current_mana, unit.current_hp) for unit in enemy_cannons], [(1, 1.25)] * 4)
        self.advance(board, actor)
        self.assertEqual(self.supply(actor), (6, 1, 1.25))
        self.assertEqual(self.supply(fish), (base_caps[fish.unit_id], 0, 1))
        atomic_json(Path('outcome.json'), dict(action=cast, moved_cannon=captured.unit_id, moved_fish=fish.unit_id,
                    supplies={unit.unit_id: self.supply(unit) for unit in (*eligible, *ineligible)}))

    def local_and_both_global_sources_do_not_stack_and_original_caster_can_die(self):
        actor, rival, sunny, gunner, aura_owner, reserve = (
            create_hero(code, side) for code, side in (
                ('excel_r188', 1), ('excel_r188', 2), ('excel_r173', 1),
                ('elite_soldier', 2), ('excel_r036', 1), ('excel_r188', 1)))
        board = self.make_board([(actor, 5, 5), (rival, 11, 9), (sunny, 1, 1),
                                 (gunner, 5, 2), (aura_owner, 13, 9), (reserve, 2, 10)],
                                (actor, sunny, gunner, rival, reserve, aura_owner))
        self.assertEqual((actor.max_mana(), rival.max_mana(), reserve.max_mana()), (5, 6, 5))
        self.assertTrue(board.unit_in_weather('天空圣域', rival))
        self.assertFalse(board.unit_in_weather('天空的圣域', reserve))
        actor.current_hp, actor.current_mana = 0.125, 0
        rival.current_hp, rival.current_mana = 0.5, 0
        reserve.current_hp, reserve.current_mana = 0.5, 0
        first = self.skill(actor, 'sky_sanctuary')
        self.play(board, first)
        sky, = self.weather(board, '天空圣域')
        self.assertEqual((sky.duration, sky.weather_owner_player_ids, rival.max_mana(), reserve.max_mana()), (None, {1}, 6, 6))
        with self.assertRaises(core.ActionError):
            board.perform_action(first)
        self.assertEqual((actor.current_mana, actor.get_skill('sky_sanctuary').uses_this_battle), (0, 1))

        self.advance(board, sunny)
        sun_cast = self.skill(sunny, 'sky_fire')
        self.play(board, sun_cast)
        sun, = self.weather(board, '烈日')
        self.assertIn(sky, self.weather(board, '天空圣域'))
        self.assertEqual((sun.duration, sun.weather_owner_player_ids, sky.weather_owner_player_ids), (3, {1}, {1}))

        self.advance(board, gunner)
        cells = next(cells for cells in gunner.get_skill('machine_gun').patterns(board, gunner)
                     if {unit.unit_id for unit in board.effect_units_at_cells(cells)} == {actor.unit_id})
        kill = self.skill(gunner, 'machine_gun', cells=[cell.to_dict() for cell in cells])
        self.play(board, kill)
        self.assertNotIn(actor.unit_id, board.units)
        self.assertEqual((self.weather(board, '天空圣域'), sky.weather_owner_player_ids, reserve.max_mana()), ([sky], {1}, 6))

        self.advance(board, rival)
        self.assertEqual(self.supply(rival), (6, 1, 0.75))
        self.assertEqual(sun.duration, 1)
        second = self.skill(rival, 'sky_sanctuary')
        self.play(board, second)
        self.assertEqual((self.weather(board, '天空圣域'), len(self.weather(board, '天空圣域', global_only=False)),
                          sky.weather_owner_player_ids, self.supply(rival)), ([sky], 2, {1, 2}, (6, 1, 0.75)))
        self.advance(board, reserve)
        self.assertEqual((self.weather(board, '烈日'), self.supply(reserve)), ([], (6, 1, 0.75)))
        reserve.current_mana = 6
        board.remove_field_effect(sky)
        self.assertEqual(self.supply(reserve), (5, 5, 0.75))
        self.assertEqual((self.weather(board, '天空圣域'), rival.max_mana()), ([], 6))
        atomic_json(Path('outcome.json'), dict(first=first, second=second, sun=sun_cast, killed_by=kill,
                    rival_supply=self.supply(rival), reserve_after_removal=self.supply(reserve)))

    def real_full_and_half_piercing_hit_dry_and_leave_the_weather_target_untouched(self):
        actor, full, half, piercer, axe, iro, ordinary, ordinary_skill = (
            create_hero(code, side) for code, side in (
                ('excel_r188', 1), ('excel_r053', 2), ('blood_eater', 2), ('excel_r138', 2),
                ('excel_r160', 2), ('excel_r181', 2), ('bard', 2), ('elite_soldier', 2)))
        attackers = (full, half, piercer, axe, iro, ordinary, ordinary_skill)
        board = self.make_board([(actor, 5, 5), (full, 5, 4), (half, 6, 5), (piercer, 5, 6),
                                 (axe, 4, 5), (iro, 8, 8), (ordinary, 4, 4), (ordinary_skill, 4, 6)],
                                (actor, *attackers))
        for unit in attackers:
            unit.base_stats.attack, unit.max_health, unit.current_hp = 8, 10, 10
        actor.current_mana = 0
        piercer.current_mana = 1.5
        actor.max_health = actor.current_hp = 10
        self.assertEqual(len(board.all_units()), 30)
        self.save_board(board, actor, '30单位，同盘干地和天空圣域；正式破魔与半破魔攻击及技能，另有普通普攻和普通机枪对照。')
        results = {}
        for mode in ('dry', 'weather'):
            world = self.restore()
            recipient = world.get_unit(actor.unit_id)
            if mode == 'weather':
                self.play(world, self.skill(recipient, 'sky_sanctuary'))
            self.assertEqual(world.unit_in_weather('天空圣域', recipient), mode == 'weather')
            observations = {}
            for native in attackers:
                source = world.get_unit(native.unit_id)
                self.advance(world, source)
                shield = int(native not in (ordinary, ordinary_skill))
                recipient.current_hp, recipient.shields = 10, shield
                if native is piercer:
                    action = self.skill(source, 'pierce', cells=[recipient.position.to_dict(), dict(x=6, y=6)])
                elif native is axe:
                    skill = source.get_skill('spirit_axe')
                    option = next(row['code'] for row in skill.options(world, source)
                                  if recipient in skill.targets(world, source, row['code']))
                    action = self.skill(source, 'spirit_axe', option_code=option)
                elif native is iro:
                    action = self.skill(source, 'iro_eye', target_unit_id=recipient.unit_id)
                elif native is ordinary_skill:
                    cells = next(cells for cells in source.get_skill('machine_gun').patterns(world, source)
                                 if recipient.position in cells)
                    action = self.skill(source, 'machine_gun', cells=[cell.to_dict() for cell in cells])
                else:
                    action = self.attack(source, recipient)
                queued = world.build_queued_action(action)
                self.assertIn(recipient.unit_id, queued.target_unit_ids)
                flags = queued.payload.get('ignore_shield'), queued.payload.get('half_ignore_shield')
                expected_flags = native in (full, piercer, iro), native in (half, axe)
                self.assertEqual(flags, expected_flags)
                self.play(world, action)
                status = recipient.has_status('六武冢之眼束缚')
                observations[native.hero_code] = dict(action=action, hp=recipient.current_hp,
                                                      shields=recipient.total_shields(), binding=status, flags=flags)
                atomic_json(Path('outcome.json'), {**results, mode: observations})
                if native in (ordinary, ordinary_skill):
                    self.assertLess(recipient.current_hp, 10)
                elif mode == 'weather':
                    self.assertEqual((recipient.current_hp, recipient.total_shields(), status), (10, 1, False))
                elif native is iro:
                    self.assertEqual((recipient.current_hp, recipient.total_shields(), status), (10, 0, True))
                else:
                    self.assertLess(recipient.current_hp, 10)
                    self.assertEqual(recipient.total_shields(), 0)
            results[mode] = observations
        for native in (ordinary, ordinary_skill):
            self.assertEqual(results['dry'][native.hero_code]['hp'], results['weather'][native.hero_code]['hp'])
        atomic_json(Path('outcome.json'), results)
