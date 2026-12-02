"""R178 delayed ambush and time-stop field on actual action and turn paths."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.zanci import ZanciTimeStopField
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ZanciUniqueAudit(MirrorCommonAudit):
    ambush = 'zanci_ambush'
    stop = 'zanci_time_stop'
    pending = '六武冢奇袭预告'

    @staticmethod
    def move(actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    @staticmethod
    def attack(actor, target, **options):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id, **options)

    def ambush_ai_marks_and_lands_for_a_real_two_target_ring(self):
        actor, anchor, evader, ally, decoy = [create_hero(code, side) for code, side in (
            ('excel_r178', 1), ('excel_r031', 2), ('excel_r168', 2), ('elite_soldier', 1), ('elite_soldier', 2))]
        board = self.make_board([(actor, 3, 3), (anchor, 10, 7), (evader, 12, 7), (ally, 11, 8), (decoy, 2, 9)],
                                (actor, anchor))
        board.blocked_cells.add((11, 6))
        actor.current_mana, anchor.current_mana, evader.current_mana = 0, 0, 0.5
        anchor.max_health = anchor.current_hp = 8
        control = self.skill(actor, self.ambush, target_unit_id=anchor.unit_id)
        self.assertNotIn(anchor.unit_id, board.basic_attack_target_ids_for_payload(actor))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(actor, self.ambush, target_unit_id=ally.unit_id))
        self.save_board(board, actor, '远处高血锚点旁有第二敌，唯一能同时包进环击的位置是11,7')

        def settle(world, action, *, standard):
            source, target, escaping, friend, outside = [world.get_unit(unit.unit_id)
                                                         for unit in (actor, anchor, evader, ally, decoy)]
            before = tuple(unit.current_hp for unit in (target, escaping, friend, outside))
            started = source.position
            guard = source.stat('defense')
            skill = source.get_skill(self.ambush)
            self.assertEqual(action['target_unit_id'], target.unit_id)
            self.play(world, action)
            self.assertEqual((source.position, skill.cooldown_remaining), (started, 3))
            self.assertEqual(source.get_status(self.pending).target_id, target.unit_id)
            self.assertEqual(tuple(unit.current_hp for unit in (target, escaping, friend, outside)), before)
            with self.assertRaises(core.ActionError):
                world.perform_action(action)
            self.advance(world, target)
            self.assertEqual((source.position, skill.cooldown_remaining), (started, 2))
            world.perform_action({'type': 'end_turn'})
            prompt = world.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['choice_context']['target_unit_id']),
                             ('required_placement', target.unit_id))
            self.assertNotIn('10,7', prompt['options'])
            self.assertNotIn('11,6', prompt['options'])
            manual_landing = dict(type='damage_choice', unit_id=source.unit_id, target_unit_id='11,7')
            landing = ai.choose_damage_choice_action(world) if standard else manual_landing
            self.assertEqual(landing['target_unit_id'], '11,7')
            world.perform_action(landing)
            self.assertEqual((source.position, source.stat('defense'), source.attacks_used),
                             (core.Position(11, 7), guard + 2, 0))
            self.assertIsNotNone(world.pending_chain)
            queued = world.pending_chain.queued_action
            self.assertEqual(queued.payload['effect_code'], 'zanci_ambush_attack')
            self.assertCountEqual(queued.target_unit_ids, [target.unit_id, escaping.unit_id])
            for _ in range(30):
                if world.pending_chain is None or world.pending_chain.current_unit_id() == escaping.unit_id:
                    break
                world.perform_action({'type': 'chain_skip'})
            self.assertIsNotNone(world.pending_chain)
            self.assertEqual(world.pending_chain.current_unit_id(), escaping.unit_id)
            reaction = dict(type='chain_react', unit_id=escaping.unit_id, action_code='evasion', x=13, y=7)
            self.play(world, reaction)
            self.assertEqual((escaping.position, escaping.current_hp, escaping.current_mana),
                             (core.Position(13, 7), before[1], 0))
            self.assertLess(target.current_hp, before[0])
            self.assertEqual((friend.current_hp, outside.current_hp), before[2:])
            self.assertFalse(source.has_status(self.pending))
            self.assertEqual(source.stat('defense'), guard + 2)
            self.advance(world, target)
            self.assertEqual((source.stat('defense'), skill.cooldown_remaining), (guard, 1))
            self.advance(world, source)
            self.assertFalse(skill.can_use(world, source, action)[0])
            self.advance(world, source)
            self.assertEqual(skill.cooldown_remaining, 0)
            self.assertTrue(skill.can_use(world, source, action)[0])
            return dict(mark=action['target_unit_id'], landing=landing, reaction=reaction,
                        enemy_health=[target.current_hp, escaping.current_hp])

        manual = settle(board, control, standard=False)
        standard = self.restore()
        choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(manual=manual, standard=choice)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(choice.get('skill_code'), self.ambush)
        record['standard_result'] = settle(standard, choice, standard=True)
        self.assertEqual(record['standard_result'], manual)
        atomic_json(Path('outcome.json'), record)

    def ambush_expends_cooldown_when_anchor_or_all_legal_landings_are_lost(self):
        for destroyed in (False, True):
            actor, ally, anchor, reserve = [create_hero(code, side) for code, side in (
                ('excel_r178', 1), ('elite_soldier', 1), ('excel_r031', 2), ('elite_soldier', 2))]
            board = self.make_board([(actor, 4, 4), (ally, 8, 7), (anchor, 9, 7), (reserve, 1, 9)],
                                    (actor, ally, anchor))
            ally.base_stats.attack, anchor.current_hp = 8, 0.25
            anchor.current_mana = 0
            control = self.skill(actor, self.ambush, target_unit_id=anchor.unit_id)
            self.play(board, control)
            self.assertTrue(actor.has_status(self.pending))
            self.advance(board, ally)
            if destroyed:
                self.play(board, self.attack(ally, anchor))
                self.assertNotIn(anchor.unit_id, board.units)
            else:
                board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(anchor.position)
                                           if cell != ally.position)
                self.assertEqual(actor.get_status(self.pending).landings(board), [])
            self.advance(board, actor)
            self.assertIsNone(board.pending_damage_choice)
            self.assertEqual(actor.position, core.Position(4, 4))
            self.assertFalse(actor.has_status(self.pending) or actor.has_status('六武冢奇袭守备'))
            self.assertEqual((actor.get_skill(self.ambush).cooldown_remaining, reserve.current_hp), (2, 1))

    def time_stop_ai_freezes_the_useful_direction_and_expires_on_five_owner_turns(self):
        actor, frozen, east, immune, entrant, clan = [create_hero(code, side) for code, side in (
            ('excel_r178', 1), ('excel_r031', 2), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 2), ('excel_r179', 1))]
        board = self.make_board([(actor, 5, 5), (frozen, 7, 5), (east, 14, 6), (immune, 10, 4),
                                 (entrant, 10, 2), (clan, 8, 5)], (actor, frozen, entrant, immune))
        actor.current_mana = 0
        frozen.current_mana = entrant.current_mana = immune.current_mana = 2
        frozen.max_health = frozen.current_hp = clan.max_health = clan.current_hp = 8
        immune.magic_immunity = True
        south_background = [unit for unit in board.enemy_units(actor.player_id)
                            if unit.position.y >= 12 and 4 <= unit.position.x <= 6]
        for unit in south_background[1:]:
            unit.magic_immunity = True
        self.assertEqual(sum(not unit.magic_immunity for unit in south_background), 1)
        cells = [dict(x=x, y=y) for x in range(6, 16) for y in range(4, 7)]
        control = self.skill(actor, self.stop, cells=cells)
        with self.assertRaises(core.ActionError):
            board.perform_action(control)
        weather = SimpleGlobalWeatherEffect('紫炎的霞城', marker='霞')
        board.add_field_effect(weather, source=actor)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(actor, self.stop, cells=cells[:-1]))
        skill = actor.get_skill(self.stop)
        self.assertEqual(skill.uses_this_battle, 0)
        self.assertTrue(board.unit_in_weather('紫炎的霞城', actor))
        self.assertEqual(skill.preview(board, actor)['selection']['mode'], 'pattern_cells')
        self.save_board(board, actor, '霞城东侧三列直达棋边，压制两个敌人并加速同族，魔免和外圈有对照')

        def place(world, action):
            source, positive, distant, exempt, outside, friend = [world.get_unit(unit.unit_id)
                                                                   for unit in (actor, frozen, east, immune, entrant, clan)]
            speed = friend.stat('speed')
            self.play(world, action)
            field = next(effect for effect in world.field_effects if isinstance(effect, ZanciTimeStopField))
            self.assertCountEqual(field.affected_cells(world), [core.Position(**point) for point in cells])
            self.assertEqual((field.remaining_owner_turns, source.get_skill(self.stop).uses_this_battle), (5, 1))
            self.assertTrue(field.frozen(world, positive) and field.frozen(world, distant))
            self.assertFalse(field.frozen(world, exempt) or field.frozen(world, outside))
            self.assertEqual(friend.stat('speed'), speed + 3)
            return field, speed

        field, _ = place(board, control)
        standard = self.restore()
        choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(manual=control, standard=choice)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(choice.get('skill_code'), self.stop)
        place(standard, choice)

        alternate = self.restore()
        source = alternate.get_unit(actor.unit_id)
        south = next(pattern for pattern in source.get_skill(self.stop).patterns(alternate, source)
                     if core.Position(5, 15) in pattern)
        alternative = self.skill(source, self.stop, cells=[point.to_dict() for point in south])
        self.play(alternate, alternative)
        south_field = next(effect for effect in alternate.field_effects if isinstance(effect, ZanciTimeStopField))
        self.assertEqual([unit.unit_id for unit in alternate.enemy_units(source.player_id)
                          if south_field.frozen(alternate, unit)], [south_background[0].unit_id])
        self.assertFalse(south_field.inside(alternate, alternate.get_unit(clan.unit_id)))
        self.play(board, self.move(actor, 6, 5))
        self.assertCountEqual(field.affected_cells(board), [core.Position(**point) for point in cells])
        board.perform_action(self.attack(actor, frozen, choice_code='right'))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), frozen.unit_id)
        self.play(board, dict(type='chain_react', unit_id=frozen.unit_id, action_code='natsume_wind_wall',
                             target_unit_ids=[frozen.unit_id]))
        self.assertEqual((frozen.current_hp, frozen.current_mana), (8, 1))
        board.remove_field_effect(weather)
        self.assertFalse(board.unit_in_weather('紫炎的霞城', actor))
        self.advance(board, frozen)
        self.assertEqual(field.remaining_owner_turns, 4)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(frozen, 7, 4))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(frozen, 'shensu'))
        clan_hp = clan.current_hp
        self.play(board, self.attack(frozen, clan))
        self.assertLess(clan.current_hp, clan_hp)
        self.advance(board, entrant)
        self.play(board, self.move(entrant, 9, 4))
        self.assertTrue(field.frozen(board, entrant))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(entrant, 'shensu'))
        self.advance(board, immune)
        self.play(board, self.skill(immune, 'shensu'))
        self.play(board, self.move(immune, 11, 4))
        self.assertEqual(immune.position, core.Position(11, 4))
        self.advance(board, actor)
        self.assertEqual(field.remaining_owner_turns, 4)
        for left in (3, 2, 1, 0):
            speed_before_handoff = clan.stat('speed')
            self.advance(board, frozen)
            self.assertEqual(field.remaining_owner_turns, left)
            self.assertEqual(field in board.field_effects, left > 0)
            if left:
                self.advance(board, actor)
        self.play(board, self.skill(frozen, 'shensu'))
        self.play(board, self.move(frozen, 7, 4))
        self.assertEqual((frozen.position, clan.stat('speed')), (core.Position(7, 4), speed_before_handoff - 3))
        self.advance(board, actor)
        board.add_field_effect(SimpleGlobalWeatherEffect('紫炎的霞城', marker='霞'), source=actor)
        second_area = next(pattern for pattern in skill.patterns(board, actor) if core.Position(15, 5) in pattern)
        second_cast = self.skill(actor, self.stop, cells=[point.to_dict() for point in second_area])
        with self.assertRaises(core.ActionError):
            board.perform_action(second_cast)
        self.assertEqual(skill.uses_this_battle, 1)
        atomic_json(Path('outcome.json'), record | dict(owner_turns=5, expired=True, recovered_move=frozen.position.to_dict()))
