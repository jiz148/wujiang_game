"""R209 Blade targets the player's authorized hidden cell without reading private stats."""

from hero_audit_kotaro_choices import KotaroChoices, core, create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer
from wujiang.tools.ai_stress_worker import execute_request


class KotaroBladeApparent(KotaroChoices):
    def hidden_blade_only_opportunity_has_identical_scores_across_private_states(self):
        owner, near, out_of_range, visible = [create_hero(code, side) for code, side in
                                               (('excel_r209', 1), ('bard', 2), ('bard', 2), ('bard', 2))]
        board = self.board([(owner, 5, 5), (near, 6, 5), (out_of_range, 8, 5), (visible, 12, 8)],
                           (owner, near, out_of_range, visible))
        owner.current_mana, owner.cannot_move = 0, True
        near.current_hp, near.max_health, near.base_stats.defense, near.current_mana = 0.5, 8, 3, 0
        for actor in (near, out_of_range):
            actor.add_status(core.StatusEffect('隐身'), source=actor)
        code = 'kotaro_one_heart_blade'
        hand = self.skill(owner, code, target_unit_id=near.unit_id)
        self.save_board(board, owner, '唯一范内敌方隐身。一心一刀客户端只给合法编号和格子。改变后台不可见攻防血盾不应改标准候选。')

        def public_contract(world, source):
            view = battle_state_for_viewer(world, source.player_id)
            listed = {unit['id'] for unit in view['units']}
            self.assertNotIn(near.unit_id, listed)
            self.assertNotIn(out_of_range.unit_id, listed)
            active = next(row for row in view['active_units'] if row['unit_id'] == source.unit_id)
            actions = active['actions']['actions']
            blade = next(action for action in actions if action['code'] == code)
            self.assertTrue(blade['available'])
            self.assertCountEqual(blade['preview']['target_unit_ids'], [source.unit_id, near.unit_id])
            self.assertCountEqual(blade['preview']['cells'], [source.position.to_dict(), near.position.to_dict()])
            for action in actions:
                if action['code'] != code:
                    self.assertNotIn(near.unit_id, action.get('preview', {}).get('target_unit_ids', []))

        def choices(world):
            source = world.get_unit(owner.unit_id)
            public_contract(world, source)
            selected, full = self.standard(world, source)
            result, count = execute_request(world, source, dict(kind='skill', skill=code, scenario='mixed-contact'),
                                            lambda *_args, **_kwargs: None)
            single = ([dict(payload=candidate.payload, score=candidate.score, summary=candidate.summary)
                       for candidate in result] if isinstance(result, list) else result)
            return dict(standard=selected, full_candidates=full, isolated_skill_candidates=single, count=count)

        first = choices(board)
        replay = self.restore()
        hidden = replay.get_unit(near.unit_id)
        hidden.current_hp, hidden.base_stats.defense, hidden.shields = 8, 9, 3
        hidden.physical_immunity = hidden.magic_immunity = True
        second = choices(replay)
        self.evidence(first=first, second=second, player_authorized_target=near.unit_id,
                      invisible_out_of_range_excluded=out_of_range.unit_id)
        self.assertEqual(first, second)
        self.assertEqual(first['standard'], hand)
        self.assertEqual((first['count'], [candidate['payload'] for candidate in first['isolated_skill_candidates']]),
                         (1, [hand]))
        self.assertEqual([candidate['payload'] for candidate in first['full_candidates']
                          if candidate['payload'].get('skill_code') == code], [hand])
        self.play(board, first['standard'])
        self.assertNotIn(near.unit_id, board.units)
