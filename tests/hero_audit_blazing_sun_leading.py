"""R173 approved leading ready window, with a real lower-window shield option."""

from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from hero_audit_blazing_sun import BlazingSunAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_weather_scoring import AIWeatherAndThreatScoring
from wujiang.tools.ai_stress import atomic_json


class BlazingSunLeadingAudit(BlazingSunAudit):
    def sun_prices_only_the_leading_ready_window_after_actual_sun_changes_its_rank(self):
        caster, enemy, fragile, wall = (create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('fire_funeral', 2), ('bard', 1), ('ellie', 1)))
        order = (caster, enemy, fragile, wall)
        board = self.make_board([(caster, 7, 5), (enemy, 8, 5), (fragile, 9, 5), (wall, 10, 5)], order)
        for unit in board.all_units():
            unit.cannot_move = True
            unit.cannot_attack = unit is not enemy
            unit.cannot_use_skills = unit not in (caster, wall)
        caster.max_health = caster.current_hp = 4
        caster.current_mana, caster.base_stats.defense = 1, 4
        fragile.current_hp, fragile.current_mana, fragile.base_stats.defense = 0.015, 0, 9
        wall.current_mana = 1
        enemy.base_stats.attack, enemy.base_stats.attack_range, enemy.current_mana = 4, 1, 0
        self.assertEqual(board.turn_order_unit_ids[:4], [unit.unit_id for unit in order])
        self.save_board(board, caster, '30单位，火葬者同槽的两次可能普攻在冷热两态交换损血及击破排序，低血友军可真用场外魔墙')

        controls = {}

        def formal(target, *, hot, shield=False):
            world = self.restore()
            owner, attacker, victim, helper = (world.get_unit(unit.unit_id) for unit in order)
            defender = world.get_unit(target.unit_id)
            before = defender.current_hp
            if hot:
                self.cast_sun(world, owner)
            self.next_turn(world, attacker)
            world.perform_action(self.attack(attacker, defender))
            self.assertEqual(world.pending_chain.queued_action.target_unit_ids, [defender.unit_id])
            magic_wall = [item for item in world.reaction_snapshot_for(helper)['actions']
                          if item['action_code'] == 'magic_wall']
            self.assertEqual([item['preview']['target_unit_ids'] for item in magic_wall],
                             [[victim.unit_id]] if target is fragile else [])
            if shield:
                while world.pending_chain is not None and world.pending_chain.current_unit_id() != helper.unit_id:
                    world.perform_action(dict(type='chain_skip'))
                self.assertIsNotNone(world.pending_chain)
                self.play(world, dict(type='chain_react', unit_id=helper.unit_id, action_code='magic_wall',
                                      target_unit_ids=[victim.unit_id]))
            else:
                self.settle(world)
            return dict(loss=round(before - defender.current_hp, 4), hp=defender.current_hp,
                        defeated=defender.unit_id not in world.units, helper_mana=helper.current_mana,
                        wall_offered=bool(magic_wall))

        for hot in (False, True):
            for target in (caster, fragile):
                controls[f'{hot}-{target.unit_id}'] = formal(target, hot=hot)
        rescued = formal(fragile, hot=True, shield=True)
        atomic_json(Path('outcome.json'), dict(formal=controls, rescued=rescued))
        self.assertEqual([controls[f'{hot}-{caster.unit_id}']['loss'] for hot in (False, True)], [0.5, 1])
        self.assertTrue(all(not controls[f'{hot}-{caster.unit_id}']['defeated'] for hot in (False, True)))
        self.assertEqual([(controls[f'{hot}-{fragile.unit_id}']['loss'],
                           controls[f'{hot}-{fragile.unit_id}']['defeated']) for hot in (False, True)],
                         [(0.015, True), (0.015, True)])
        self.assertEqual(rescued, dict(loss=0, hp=0.015, defeated=False, helper_mana=0, wall_offered=True))

        windows = []
        phase = []
        opened = []
        paid_scores = []
        direct_scores = []
        original_windows = AIWeatherAndThreatScoring.sky_fire_reaction_windows
        original_open = core.Battle.create_reaction_window
        original_price = ai.score_reaction_payload
        original_direct = getattr(AIWeatherAndThreatScoring, 'sky_fire_direct_attack_value', None)

        def observe_windows(service, world, scheduled):
            hot = world.has_weather('烈日')
            phase.append(hot)
            try:
                result = original_windows(service, world, scheduled)
            finally:
                phase.pop()
            windows.append(dict(hot=hot, targets=[queued.target_unit_ids for queued, _, _ in result
                                                 if queued.actor_id == enemy.unit_id]))
            return result

        def observe_open(world, declared):
            if phase and declared.action_type == 'attack' and declared.actor_id == enemy.unit_id:
                opened.append(dict(hot=phase[-1], targets=declared.target_unit_ids))
            return original_open(world, declared)

        def observe_price(world, reactor, declared, option, payload, profile):
            value = original_price(world, reactor, declared, option, payload, profile)
            if (reactor.unit_id == wall.unit_id and declared.actor_id == enemy.unit_id
                    and option.get('action_code') == 'magic_wall'):
                paid_scores.append(dict(hot=world.has_weather('烈日'), target=declared.target_unit_ids, score=value))
            return value

        def observe_direct(service, world, attacker, declared):
            value = original_direct(service, world, attacker, declared)
            if attacker.unit_id == enemy.unit_id:
                direct_scores.append(dict(hot=world.has_weather('烈日'), target=declared.target_unit_ids, score=value))
            return value

        action = next(item for item in board.action_snapshot_for(caster)['actions']
                      if item.get('code') == self.sky_code)
        with ExitStack() as patches:
            patches.enter_context(patch.object(AIWeatherAndThreatScoring, 'sky_fire_reaction_windows', observe_windows))
            patches.enter_context(patch.object(core.Battle, 'create_reaction_window', observe_open))
            patches.enter_context(patch.object(ai, 'score_reaction_payload', observe_price))
            if original_direct is not None:
                patches.enter_context(patch.object(AIWeatherAndThreatScoring, 'sky_fire_direct_attack_value', observe_direct))
            candidates = ai.build_skill_candidates(board, caster, action, ai.difficulty_profile('standard'),
                                                  instant_only=False)
        atomic_json(Path('outcome.json'), dict(formal=controls, rescued=rescued, windows=windows,
                    opened=opened, paid_scores=paid_scores, direct_scores=direct_scores,
                    candidates=[dict(payload=item.payload, score=item.score) for item in candidates]))
        self.assertTrue(candidates)
        expected = {False: [fragile.unit_id], True: [caster.unit_id]}
        self.assertEqual(opened, [dict(hot=hot, targets=target) for hot, target in expected.items()])
        self.assertEqual({row['hot']: row['targets'] for row in windows}, {hot: [item] for hot, item in expected.items()})
        self.assertTrue(paid_scores)
        self.assertTrue(all(not row['hot'] and row['target'] == [fragile.unit_id] and row['score'] > 0
                            for row in paid_scores))
        scored = {(row['hot'], tuple(row['target'])): row['score'] for row in direct_scores}
        self.assertEqual(scored, {(False, (caster.unit_id,)): 50, (True, (caster.unit_id,)): 100,
                                  (False, (fragile.unit_id,)): 91.5, (True, (fragile.unit_id,)): 91.5})
