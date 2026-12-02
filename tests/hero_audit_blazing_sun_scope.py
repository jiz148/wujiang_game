"""R173's approved weather horizon, live counter window and rough off-slot risks."""

from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from hero_audit_blazing_sun import BlazingSunAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_weather_scoring import AIWeatherAndThreatScoring
from wujiang.tools.ai_stress import atomic_json


class BlazingSunScopeAudit(BlazingSunAudit):
    def sun_prices_three_global_slots_and_off_slot_reactions_without_extra_rollouts(self):
        caster, first_enemy, third, ready_water, responder, remote_water = (
            create_hero(code, side) for code, side in (
                ('excel_r173', 1), ('bard', 2), ('fire_funeral', 1), ('excel_r272', 2),
                ('fire_funeral', 1), ('excel_r272', 2),
            ))
        order = (caster, first_enemy, third, ready_water, responder, remote_water)
        board = self.make_board([
            (caster, 3, 3), (first_enemy, 8, 5), (third, 7, 8),
            (ready_water, 3, 4), (responder, 9, 5), (remote_water, 2, 7),
        ], order)
        for unit in board.all_units():
            if unit not in order:
                unit.cannot_move = unit.cannot_attack = unit.cannot_use_skills = True
        for unit in order[1:]:
            unit.current_mana = 0
            unit.cannot_use_skills = True
            unit.base_stats.attack_range = 1
        for code in ('blaze_breath', 'blazing_charge', 'fire_vortex'):
            caster.get_skill(code).cooldown_remaining = 1
        caster.current_mana = 0
        for unit in (first_enemy, caster):
            unit.current_hp = unit.max_health = 3
            unit.base_stats.defense = 4
        for water in (ready_water, remote_water):
            water.base_stats.attack, water.base_stats.speed = 4, 3

        self.assertIs(board.current_turn_unit(), caster)
        self.assertEqual(board.turn_order_unit_ids[:6], [unit.unit_id for unit in order])
        self.assertTrue(board.unit_target_in_range_and_line(ready_water, caster, ready_water.targeting_range()))
        self.assertFalse(any(board.unit_target_in_range_and_line(remote_water, enemy, remote_water.targeting_range())
                             for enemy in (caster, third, responder)))
        self.save_board(board, caster, '30单位，当前槽加后两槽；火葬者本人槽在窗外但可真实反击，窗外水将分别能原地打和先移动才可打')

        controls = {}
        for hot in (False, True):
            control = self.restore()
            owner, attacker, third_slot, fourth_slot, counter, moving_outsider = (
                control.get_unit(unit.unit_id) for unit in order)
            if hot:
                self.cast_sun(control, owner)
                self.assertEqual(self.current_weather(control)[0].duration, 3)
            self.next_turn(control, attacker)
            if hot:
                self.assertEqual(self.current_weather(control)[0].duration, 2)
            control.perform_action(self.attack(attacker, counter))
            self.assertEqual(control.pending_chain.current_unit_id(), counter.unit_id)
            options = control.reaction_snapshot_for(counter)['actions']
            self.assertIn('counter', {option['action_code'] for option in options})
            self.play(control, dict(type='chain_react', unit_id=counter.unit_id, action_code='counter'))
            hp_after_counter = attacker.current_hp
            self.assertEqual(hp_after_counter, 2 if hot else 2.5)
            self.next_turn(control, third_slot)
            if hot:
                self.assertEqual(self.current_weather(control)[0].duration, 1)
            self.next_turn(control, fourth_slot)
            self.assertEqual(self.current_weather(control), [])
            self.play(control, self.attack(fourth_slot, owner))
            self.assertEqual(owner.current_hp, 2.5)
            controls['after_sun' if hot else 'without_sun'] = dict(
                counter_target_hp=hp_after_counter, fourth_turn_caster_hp=owner.current_hp,
                fourth_slot_sun_active=bool(self.current_weather(control)))
            if not hot:
                self.next_turn(control, counter)
                self.next_turn(control, moving_outsider)
                with self.assertRaises(core.ActionError):
                    control.perform_action(self.attack(moving_outsider, owner))
                self.play(control, dict(type='move', unit_id=moving_outsider.unit_id, x=2, y=4))
                self.play(control, self.attack(moving_outsider, owner))
                self.assertEqual(owner.current_hp, 2)

        atomic_json(Path('outcome.json'), dict(controls=controls))
        detailed, running, rough, reactions, all_movement = [], [], [], [], []
        valuation = AIWeatherAndThreatScoring.r20_weather_combat_value
        reach = ai.ai_reachable_positions
        rough_value = getattr(AIWeatherAndThreatScoring, 'sky_fire_outside_window_value', None)
        immediate_value = getattr(AIWeatherAndThreatScoring, 'sky_fire_immediate_value', None)

        def watched_valuation(service, world, source, profile, **kwargs):
            selected = kwargs.get('unit_ids')
            entry = dict(hot=world.has_weather('烈日'), units=sorted(selected) if selected is not None else None,
                         movement_queries=[])
            detailed.append(entry)
            running.append(entry)
            try:
                return valuation(service, world, source, profile, **kwargs)
            finally:
                running.pop()

        def watched_reach(world, unit, **kwargs):
            all_movement.append(unit.unit_id)
            if running:
                running[-1]['movement_queries'].append(unit.unit_id)
            return reach(world, unit, **kwargs)

        def watched_rough(service, world, source, unit, weather):
            value = rough_value(service, world, source, unit, weather)
            rough.append(dict(hot=world.has_weather('烈日'), unit=unit.unit_id, value=value))
            return value

        def watched_immediate(service, world, source, windows, profile, **kwargs):
            windows = tuple(windows)
            offered_counter = any(queued.actor_id == first_enemy.unit_id and any(
                option.action_code == 'counter' for option in window.options_by_unit.get(responder.unit_id, ()))
                for queued, window, _ in windows)
            value = immediate_value(service, world, source, windows, profile, **kwargs)
            reactions.append(dict(hot=world.has_weather('烈日'), offered_counter=offered_counter, value=value))
            return value

        entry = next(action for action in board.action_snapshot_for(caster)['actions']
                     if action.get('code') == self.sky_code)
        with ExitStack() as patches:
            patches.enter_context(patch.object(AIWeatherAndThreatScoring, 'r20_weather_combat_value', watched_valuation))
            patches.enter_context(patch.object(ai, 'ai_reachable_positions', watched_reach))
            if rough_value is not None:
                patches.enter_context(patch.object(AIWeatherAndThreatScoring, 'sky_fire_outside_window_value', watched_rough))
            if immediate_value is not None:
                patches.enter_context(patch.object(AIWeatherAndThreatScoring, 'sky_fire_immediate_value', watched_immediate))
            candidates = ai.build_skill_candidates(board, caster, entry, ai.difficulty_profile('standard'), instant_only=False)
        atomic_json(Path('outcome.json'), dict(controls=controls, detail=detailed, rough=rough, reactions=reactions, all_movement=all_movement,
                    caster=caster.unit_id, second_slot=first_enemy.unit_id, third_slot=third.unit_id,
                    fourth_slot=ready_water.unit_id, remote=remote_water.unit_id, reactive=responder.unit_id,
                    candidates=[dict(payload=item.payload, score=item.score) for item in candidates]))

        self.assertTrue(candidates)
        self.assertFalse(board.has_weather('烈日'))
        self.assertEqual(caster.get_skill(self.sky_code).uses_this_battle, 0)
        scheduled = sorted(unit.unit_id for unit in order[:3])
        self.assertEqual({item['hot'] for item in detailed}, {False, True})
        for record in detailed:
            self.assertEqual(record['units'], scheduled)
            self.assertEqual(set(record['movement_queries']), set(scheduled))
        self.assertEqual(set(all_movement), set(scheduled))
        forecast = {item['hot']: item for item in reactions}
        self.assertEqual(set(forecast), {False, True})
        self.assertTrue(all(item['offered_counter'] for item in forecast.values()))
        self.assertGreater(forecast[True]['value'], forecast[False]['value'])
        rough_by_source = {(item['unit'], item['hot']): item['value'] for item in rough}
        ready, remote = ready_water.unit_id, remote_water.unit_id
        self.assertGreater(rough_by_source[ready, False], rough_by_source[remote, False])
        self.assertGreater(rough_by_source[ready, False], rough_by_source[ready, True])
