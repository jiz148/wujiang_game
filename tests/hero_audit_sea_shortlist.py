"""R176 approved coarse shortlist still settles its selected areas through R18."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_sea_common import SeaCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SeaShortlistAudit(SeaCommonAudit):
    limit = 8

    def wave_shortlist_retains_sea_kills_and_avoids_the_friendly_area(self):
        self.compare_shortlist(self.wave, (7, 5, 2, 2), (6, 5, 2, 2))

    def dragon_shortlist_retains_sea_kills_and_avoids_the_friendly_area(self):
        self.compare_shortlist(self.bomb, (7, 5, 5, 3), (6, 3, 3, 5))

    def compare_shortlist(self, code, safe, collateral):
        caster = create_hero('excel_r176', 1)
        a, b, guard = (create_hero('bard', 2) for _ in range(3))
        friend = create_hero('bard', 1)
        pieces = [(caster, 5, 5), (a, 7, 5), (b, 8, 6), (guard, 8, 5), (friend, 6, 5)]
        pieces += [(create_hero('elite_soldier', 1 + i % 2), 1 + i % 13, 13 + i // 13)
                   for i in range(30 - len(pieces))]
        board = self.make_board(pieces, (caster, guard))
        caster.current_mana = 2
        caster.cannot_move = caster.cannot_attack = True
        for target in (a, b, guard, friend):
            target.base_stats.defense, target.current_mana = 3, 0
            target.current_hp = 3 if target is friend else 0.75
            target.max_health = max(3, target.current_hp)
        guard.shields = 1
        safe_shot = self.skill(caster, code, cells=self.rectangle(*safe))
        unsafe_shot = self.skill(caster, code, cells=self.rectangle(*collateral))
        affected = (a, b, guard, friend)

        def settle(world, payload):
            targets = [world.get_unit(unit.unit_id) for unit in affected]
            named = world.build_queued_action(payload).target_unit_ids
            self.play(world, payload)
            owner = world.get_unit(caster.unit_id)
            return dict(declared=sorted(named), hp=[unit.current_hp for unit in targets],
                        alive=[unit.unit_id in world.units for unit in targets],
                        guard_shields=targets[2].total_shields(), mana=owner.current_mana,
                        once=owner.get_skill(code).uses_this_battle)

        self.assertFalse(board.unit_in_weather('大海', caster))
        self.save_board(board, caster, '同盘冷对照，原攻3对守3；正确选区包含被盾保护者且排除友军', area=code)
        no_sea = settle(self.restore(), safe_shot)
        self.assertEqual((no_sea['hp'], no_sea['guard_shields'], no_sea['mana']),
                         ([0.25, 0.25, 0.75, 3], 0, 0 if code == self.wave else 2))
        self.play(board, self.skill(caster, 'atlantis'))
        self.assertEqual((board.unit_in_weather('大海', caster), caster.get_skill('atlantis').uses_this_battle),
                         (True, 1))
        self.save_board(board, caster, '真实亚特兰蒂斯后的30单位。两敌需海加威才会同击破，一敌有盾，偏区实际伤友军', area=code)
        manual = settle(self.restore(), safe_shot)
        friendly_control = settle(self.restore(), unsafe_shot)
        self.assertEqual((manual['declared'], manual['hp'], manual['alive'], manual['guard_shields'], manual['mana']),
                         (sorted(unit.unit_id for unit in (a, b, guard)),
                          [0, 0, 0.75, 3], [False, False, True, True], 0, 2))
        self.assertIn(friend.unit_id, friendly_control['declared'])
        self.assertEqual(friendly_control['hp'][3], 2)
        report = dict(area=code, manual_payload=safe_shot, collateral_payload=unsafe_shot,
                      cold=no_sea, manual=manual, friendly_control=friendly_control)
        atomic_json(Path('outcome.json'), report)

        world = self.restore()
        actor = world.get_unit(caster.unit_id)
        entry = next(action for action in world.action_snapshot_for(actor)['actions'] if action.get('code') == code)
        raw_patterns = len(actor.get_skill(code).patterns(world, actor))
        detailed = []
        original_score = ai.reviewed_r18_effect_score

        def observe(battle, owner, skill, payload, profile):
            if owner.unit_id == actor.unit_id and skill.code == code:
                detailed.append(payload)
            return original_score(battle, owner, skill, payload, profile)

        with patch.object(ai, 'reviewed_r18_effect_score', observe):
            candidates = ai.build_skill_candidates(world, actor, entry, ai.difficulty_profile('standard'),
                                                  instant_only=False)
        self.assertTrue(candidates)
        self.assertTrue(all(ai.payload_is_legal(world, item.payload) for item in candidates))
        chosen = max(candidates, key=lambda item: item.score)
        selected = settle(world, chosen.payload)
        report.update(geometry_count=raw_patterns, detailed_count=len(detailed),
                      candidate_count=len(candidates), full_score_areas=[payload['cells'] for payload in detailed],
                      selected_payload=chosen.payload, selected_score=chosen.score, selected=selected)
        atomic_json(Path('outcome.json'), report)
        self.assertEqual(selected, manual)
        self.assertGreater(raw_patterns, self.limit)
        self.assertIn(chosen.payload, detailed)
        self.assertEqual(len(detailed), len(candidates))
        self.assertLessEqual(len(detailed), self.limit)
