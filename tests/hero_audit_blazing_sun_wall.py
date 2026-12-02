"""R173 Tianhuo's approved paid support from outside the three-slot window."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_blazing_sun import BlazingSunAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_weather_scoring import AIWeatherAndThreatScoring
from wujiang.tools.ai_stress import atomic_json


class BlazingSunWallAudit(BlazingSunAudit):
    def sun_values_a_paid_magic_wall_from_outside_the_weather_slots(self):
        caster, enemy, victim, helper = (create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('fire_funeral', 2), ('bard', 1), ('ellie', 1)))
        order = (caster, enemy, victim, helper)
        board = self.make_board([(caster, 3, 3), (enemy, 8, 5), (victim, 9, 5), (helper, 10, 5)], order)
        for unit in board.all_units():
            unit.cannot_move = True
            unit.cannot_attack = unit is not enemy
            unit.cannot_use_skills = unit not in (caster, helper)
        for code in ('blaze_breath', 'blazing_charge', 'fire_vortex'):
            caster.get_skill(code).cooldown_remaining = 1
        caster.current_mana = enemy.current_mana = victim.current_mana = 0
        helper.current_mana = 1
        enemy.base_stats.attack, enemy.base_stats.attack_range = 4, 1
        victim.base_stats.defense, victim.current_hp, victim.shields = 4, 0.75, 0
        incoming = self.attack(enemy, victim)
        magic_wall = dict(type='chain_react', unit_id=helper.unit_id, action_code='magic_wall',
                          target_unit_ids=[victim.unit_id])
        self.assertEqual(board.turn_order_unit_ids[:4], [unit.unit_id for unit in order])
        self.save_board(board, caster, '30单位，火方敌将下一槽普攻己方0.75血，窗外艾莉可实付1魔替队友挡下烈日后的致命一击')

        controls = {}
        for label in ('cold_skip', 'sun_skip', 'sun_wall'):
            world = self.restore()
            owner, attacker, ally, shield = (world.get_unit(unit.unit_id) for unit in order)
            if label != 'cold_skip':
                self.cast_sun(world, owner)
            self.next_turn(world, attacker)
            world.perform_action(incoming)
            while world.pending_chain is not None and world.pending_chain.current_unit_id() != shield.unit_id:
                world.perform_action(dict(type='chain_skip'))
            self.assertIsNotNone(world.pending_chain)
            action = next(option for option in world.reaction_snapshot_for(shield)['actions']
                          if option['action_code'] == 'magic_wall')
            self.assertEqual(action['preview']['target_unit_ids'], [ally.unit_id])
            self.assertEqual((shield.current_mana, ally.current_hp, ally.total_shields()), (1, 0.75, 0))
            if label == 'sun_wall':
                self.play(world, magic_wall)
            else:
                self.settle(world)
            alive = ally.unit_id in world.units
            controls[label] = dict(hp=ally.current_hp, alive=alive, helper_mana=shield.current_mana,
                                   shields_after=ally.total_shields())
        atomic_json(Path('outcome.json'), dict(formal=controls, attack=incoming, shield=magic_wall))
        self.assertEqual(controls, dict(
            cold_skip=dict(hp=0.25, alive=True, helper_mana=1, shields_after=0),
            sun_skip=dict(hp=0, alive=False, helper_mana=1, shields_after=0),
            sun_wall=dict(hp=0.75, alive=True, helper_mana=0, shields_after=0),
        ))

        reaction_scores, immediate = [], []
        score_option = ai.score_reaction_payload
        immediate_value = AIWeatherAndThreatScoring.sky_fire_immediate_value

        def observe_reaction(world, reactor, declared, option, payload, profile):
            score = score_option(world, reactor, declared, option, payload, profile)
            if reactor.unit_id == helper.unit_id and option['action_code'] == 'magic_wall':
                reaction_scores.append(dict(hot=world.has_weather('烈日'), source=declared.actor_id,
                    threatened=declared.target_unit_ids, targets=world.payload_target_unit_ids(payload), score=score))
            return score

        def observe_immediate(service, world, actor, windows, profile, *, scheduled_ids):
            result = immediate_value(service, world, actor, windows, profile, scheduled_ids=scheduled_ids)
            immediate.append(dict(hot=world.has_weather('烈日'), scheduled=sorted(scheduled_ids), score=result))
            return result

        sky = next(action for action in board.action_snapshot_for(caster)['actions']
                   if action.get('code') == self.sky_code)
        with patch.object(ai, 'score_reaction_payload', observe_reaction), patch.object(
                AIWeatherAndThreatScoring, 'sky_fire_immediate_value', observe_immediate):
            candidates = ai.build_skill_candidates(board, caster, sky, ai.difficulty_profile('standard'),
                                                  instant_only=False)
        atomic_json(Path('outcome.json'), dict(formal=controls, attack=incoming, shield=magic_wall,
                    reaction_scores=reaction_scores, immediate=immediate,
                    candidates=[dict(payload=item.payload, score=item.score) for item in candidates]))
        self.assertTrue(candidates)
        self.assertEqual((helper.current_mana, victim.current_hp, board.has_weather('烈日')), (1, 0.75, False))
        phases = {row['hot']: row for row in immediate}
        self.assertEqual(set(phases), {False, True})
        scheduled = sorted(unit.unit_id for unit in order[:3])
        self.assertTrue(all(row['scheduled'] == scheduled for row in phases.values()))
        warm = [row for row in reaction_scores if row['hot']]
        self.assertTrue(warm)
        self.assertTrue(all((row['source'], row['threatened'], row['targets']) ==
                            (enemy.unit_id, [victim.unit_id], [victim.unit_id]) for row in warm))
        wall_value = max(row['score'] for row in warm)
        self.assertGreater(wall_value, 0)
        self.assertEqual(phases[True]['score'], wall_value)
