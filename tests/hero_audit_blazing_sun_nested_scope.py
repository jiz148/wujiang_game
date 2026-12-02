"""R173 native line forecast keeps casualties outside its detailed position horizon."""

from pathlib import Path
import sys

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_mobility_effect_scoring import AIMobilityEffectScoring
from wujiang.tools.ai_stress import atomic_json


class BlazingSunNestedScopeAudit(MirrorCommonAudit):
    def scheduled_machine_gun_scores_offslot_casualties_without_their_position(self):
        caster, dragon, foil, outside, friend, witness = (create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('excel_r224', 1), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 1), ('bard', 2)))
        board = self.make_board([(caster, 1, 1), (dragon, 5, 5), (foil, 7, 5), (outside, 6, 5),
                                 (friend, 8, 5), (witness, 11, 10)], (caster, dragon, foil, outside))
        for unit in board.all_units():
            unit.cannot_move = unit.cannot_attack = True
            if unit not in (caster, dragon):
                unit.current_mana = 0
                unit.cannot_use_skills = True
        for code in ('blaze_breath', 'blazing_charge', 'fire_vortex'):
            caster.get_skill(code).cooldown_remaining = 3
        dragon.get_skill('electronic_laser').cooldown_remaining = 3
        for recipient in (foil, outside, friend):
            recipient.base_stats.defense = 3
        foil.current_hp = outside.current_hp = 0.125
        friend.current_hp = friend.max_health = 4
        self.save_board(board, caster, '天火首三槽含镭射龙及机枪一名受体，第四槽敌人和己方也在同一原声明线。')
        cells = [dict(x=x, y=5) for x in (6, 7, 8)]
        hit_ids = {foil.unit_id, outside.unit_id, friend.unit_id}
        formal = {}
        for hot in (False, True):
            world = self.restore()
            owner, gunner, ally, protected_outside = (world.get_unit(unit.unit_id) for unit in
                                                      (caster, dragon, friend, witness))
            if hot:
                self.play(world, self.skill(owner, 'sky_fire'))
            self.advance(world, gunner)
            shot = self.skill(gunner, 'machine_gun', cells=cells)
            declared = world.build_queued_action(shot)
            self.play(world, shot)
            formal[hot] = dict(targets=declared.target_unit_ids, foil_removed=foil.unit_id not in world.units,
                               outside_removed=outside.unit_id not in world.units, ally_hp=ally.current_hp,
                               witness_hp=protected_outside.current_hp, sun=world.has_weather('烈日'))
        evidence = dict(formal_cold=formal[False], formal_hot=formal[True])
        atomic_json(Path('outcome.json'), evidence)

        baseline_rows, effects = [], []
        baseline_code = AIMobilityEffectScoring.reviewed_effect_baseline.__code__
        effect_code = AIMobilityEffectScoring._r18_damage_unit_value.__code__

        def observe(frame, event, output):
            if event != 'return' or frame.f_code not in (baseline_code, effect_code):
                return
            local = frame.f_locals
            if local['actor'].unit_id != dragon.unit_id:
                return
            hot = board.has_weather('烈日')
            if frame.f_code is baseline_code and isinstance(output, dict):
                baseline_rows.append(dict(hot=hot, units=list(output)))
            elif frame.f_code is effect_code and isinstance(output, tuple):
                action = board.resolving_action
                if (action is None or action.payload.get('skill_code') != 'machine_gun'
                        or set(action.target_unit_ids) != hit_ids or local['unit'].unit_id not in hit_ids):
                    return
                unit = local['unit']
                effects.append(dict(hot=hot, unit=unit.unit_id, hp=unit.current_hp, alive=unit.alive,
                                    loss=local['hp_loss'], contribution=output[0], hostile=output[1]))

        sky = next(action for action in board.action_snapshot_for(caster)['actions'] if action.get('code') == 'sky_fire')
        previous = sys.getprofile()
        sys.setprofile(observe)
        try:
            with ai.ai_enemy_view(board, caster.player_id):
                candidates = ai.build_skill_candidates(board, caster, sky, ai.difficulty_profile('standard'), instant_only=False)
        finally:
            sys.setprofile(previous)
        evidence.update(baselines=baseline_rows, effects=effects,
                        candidates=[dict(payload=candidate.payload, score=candidate.score) for candidate in candidates])
        atomic_json(Path('outcome.json'), evidence)

        for hot, receipt in formal.items():
            self.assertCountEqual(receipt['targets'], hit_ids)
            self.assertEqual((receipt['sun'], receipt['foil_removed'], receipt['outside_removed']), (hot, True, True))
            self.assertLess(receipt['ally_hp'], 4)
            self.assertEqual(receipt['witness_hp'], witness.current_hp)
        self.assertEqual(formal[False]['ally_hp'], formal[True]['ally_hp'])
        self.assertTrue(candidates)
        self.assertFalse(board.has_weather('烈日'))
        self.assertEqual(caster.get_skill('sky_fire').uses_this_battle, 0)
        self.assertEqual({row['hot'] for row in baseline_rows}, {False, True})
        for row in baseline_rows:
            self.assertIn(foil.unit_id, row['units'])
            self.assertNotIn(outside.unit_id, row['units'])
            self.assertNotIn(friend.unit_id, row['units'])
        for hot in (False, True):
            by_unit = {row['unit']: row for row in effects if row['hot'] == hot}
            self.assertEqual(set(by_unit), hit_ids)
            for casualty in (foil, outside):
                row = by_unit[casualty.unit_id]
                self.assertEqual((row['hp'], row['alive'], row['loss'], row['hostile']), (0, False, 0.125, True))
                self.assertGreater(row['contribution'], 90)
            row = by_unit[friend.unit_id]
            self.assertEqual((row['hp'], row['alive'], row['hostile']), (formal[hot]['ally_hp'], True, False))
            self.assertLess(row['contribution'], 0)
