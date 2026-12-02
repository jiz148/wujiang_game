"""R176 bounded legality checking matches exhaustive filtering and ranking."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_sea_common import SeaCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.ai_candidate_plan import DEFAULT_CANDIDATES
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


def area_key(payload):
    return tuple(sorted((cell['x'], cell['y']) for cell in (payload or {}).get('cells', ())))


class BlockHighestSeaArea(core.BattleFieldEffect):
    def __init__(self, owner_id, skill_code, forbidden):
        super().__init__('审计禁止区', '仅拒绝一组精确格子。')
        self.owner_id = owner_id
        self.skill_code = skill_code
        self.forbidden = forbidden

    def ai_requires_skill_candidate_legality(self, battle, actor, skill):
        return (actor.unit_id, skill.code) == (self.owner_id, self.skill_code)

    def blocks_skill_payload(self, battle, actor, skill, payload):
        blocked = self.ai_requires_skill_candidate_legality(battle, actor, skill) and area_key(payload) == self.forbidden
        return blocked, '审计禁止区拒绝该区域。' if blocked else ''


class SeaShortlistLegalityAudit(SeaCommonAudit):
    def dragon_shortlist_replaces_a_formally_illegal_top_area_in_the_original_order(self):
        actor = create_hero('excel_r176', 1)
        a, b, shield = (create_hero('bard', 2) for _ in range(3))
        friend = create_hero('bard', 1)
        pieces = [(actor, 5, 5), (a, 7, 5), (b, 8, 6), (shield, 8, 5), (friend, 6, 5)]
        pieces += [(create_hero('elite_soldier', 1 + i % 2), 1 + i % 13, 13 + i // 13)
                   for i in range(30 - len(pieces))]
        board = self.make_board(pieces, (actor, shield))
        actor.current_mana = 2
        for unit in (a, b, shield, friend):
            unit.current_mana, unit.base_stats.defense = 0, 3
            unit.max_health, unit.current_hp = 3, 3 if unit is friend else 0.75
        shield.shields = 1
        self.play(board, self.skill(actor, 'atlantis'))
        skill = actor.get_skill(self.bomb)
        shared = ai._CANDIDATE_PLAN_SERVICES
        action = next(entry for entry in board.action_snapshot_for(actor)['actions'] if entry.get('code') == self.bomb)
        generated = ai.skill_payloads_for_action(board, actor, action)
        generated = getattr(skill, 'ai_candidate_plan', DEFAULT_CANDIDATES).dedupe_payloads(
            board, actor, skill, generated, shared)
        indices = sorted(range(len(generated)), key=lambda index: (
            -skill.ai_coarse_area_score(board, actor, generated[index], shared), index))
        first = generated[indices[0]]
        self.assertTrue(ai.payload_is_legal(board, first))
        self.assertEqual(len({area_key(payload) for payload in generated}), len(generated))
        self.assertGreater(len(indices), 9)
        board.add_field_effect(BlockHighestSeaArea(actor.unit_id, self.bomb, area_key(first)), source=actor)
        with self.assertRaisesRegex(core.ActionError, '审计禁止区'):
            board.perform_action(first)
        self.assertEqual((skill.uses_this_battle, actor.current_mana, a.current_hp, b.current_hp), (0, 2, 0.75, 0.75))
        self.save_board(board, actor, '同一海皇30单位正例，原本合法的最高粗分水龙弹区域现在被真实场地规则拒绝')

        is_legal = ai.payload_is_legal
        admitted = [index for index, payload in enumerate(generated) if is_legal(board, payload)]
        allowed = set(admitted)
        self.assertEqual(allowed, set(range(len(generated))) - {indices[0]})
        legal_ranked = sorted(admitted, key=lambda index: (
            -skill.ai_coarse_area_score(board, actor, generated[index], shared), index))
        expected = sorted(legal_ranked[:8])
        fallback = legal_ranked[7]
        self.assertNotIn(fallback, indices[:8])
        checked = []

        def observe(world, payload):
            if (payload.get('unit_id'), payload.get('skill_code')) == (actor.unit_id, self.bomb):
                checked.append(area_key(payload))
            return is_legal(world, payload)

        with patch.object(ai, 'payload_is_legal', observe):
            actual = ai.build_skill_candidates(board, actor, action, ai.difficulty_profile('standard'),
                                              instant_only=False)
        observed = [area_key(item.payload) for item in actual]
        expected_areas = [area_key(generated[index]) for index in expected]
        best = max(actual, key=lambda item: item.score)
        self.play(board, best.payload)
        atomic_json(Path('outcome.json'), dict(raw=len(generated), exhaustive_legality_checks=len(generated),
                    measured_legality_checks=len(checked), forbidden=area_key(first), expected=expected_areas,
                    observed=observed, check_order=checked, fallback=area_key(generated[fallback]),
                    selected=best.payload, remaining_hp=[a.current_hp, b.current_hp, shield.current_hp, friend.current_hp],
                    shield_layers=shield.total_shields()))
        self.assertEqual(observed, expected_areas)
        self.assertIn(area_key(generated[fallback]), observed)
        self.assertNotIn(area_key(first), observed)
        self.assertEqual((a.current_hp, b.current_hp, shield.current_hp, shield.total_shields(), friend.current_hp),
                         (0, 0, 0.75, 0, 3))
        self.assertEqual(checked, [area_key(first), *(area_key(generated[index]) for index in legal_ranked[:8])])
