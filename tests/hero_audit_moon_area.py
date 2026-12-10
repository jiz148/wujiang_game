"""R069 pulse and flash declarations, standard AI and live affected turns."""

from pathlib import Path
from traceback import extract_stack
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import reaction_probe_active
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MoonAreaAudit(MirrorCommonAudit):
    @staticmethod
    def rectangle(x, y, width=3, height=3):
        return [dict(x=i, y=j) for i in range(x, x + width) for j in range(y, y + height)]

    def pulse_prefers_one_real_kill_to_two_magic_immune_targets(self):
        moon = create_hero('excel_r069', 1)
        victim, first_immune, second_immune = (create_hero('bard', 2) for _ in range(3))
        board = self.make_board([(moon, 5, 4), (victim, 10, 5), (first_immune, 5, 7),
                                 (second_immune, 5, 8)], (moon, victim, first_immune, second_immune))
        self.assertEqual((moon.level, moon.attribute, moon.race, moon.role), (6, '钢', '机甲', '勇者'))
        self.assertEqual([moon.stat(stat) for stat in ('attack', 'defense', 'speed', 'attack_range', 'mana')],
                         [3, 4, 4, 4, 0])
        self.assertEqual(set(moon.skill_map()), {'machine_gun', 'ion_shield', 'moon_pulse', 'moon_flash'})
        self.assertEqual([type(trait).__name__ for trait in moon.traits], ['MoonBeastTrait'])
        victim.current_hp, victim.base_stats.defense = 0.25, 1
        for enemy in (victim, first_immune, second_immune):
            enemy.current_mana = 0
        first_immune.magic_immunity = second_immune.magic_immunity = True
        self.play(board, dict(type='move', unit_id=moon.unit_id, x=5, y=5))
        self.assertFalse(board.action_snapshot_for(moon)['can_move'])
        self.assertNotIn(victim.unit_id, board.basic_attack_target_ids_for_payload(moon))
        manual = self.skill(moon, 'moon_pulse', direction=dict(dx=1, dy=0))
        losing = self.skill(moon, 'moon_pulse', direction=dict(dx=0, dy=1))
        east = board.build_queued_action(manual)
        self.assertCountEqual(east.target_cells, [core.Position(x, 5) for x in range(6, 11)])
        self.assertEqual(east.target_unit_ids, [victim.unit_id])
        self.save_board(board, moon, '东向脉冲击破五格外残血敌人。南线有两名实际魔免，正常普攻和移动已不能兑现')

        east_combat = self.restore()
        self.play(east_combat, manual)
        self.assertNotIn(victim.unit_id, east_combat.units)
        src = east_combat.get_unit(moon.unit_id)
        self.assertEqual((src.get_skill('moon_pulse').uses_this_turn, src.current_mana), (1, 0))
        with self.assertRaises(core.ActionError):
            east_combat.perform_action(manual)
        self.advance(east_combat, src)
        self.play(east_combat, losing)
        self.assertEqual(src.get_skill('moon_pulse').uses_this_battle, 2)

        wrong = self.restore()
        self.play(wrong, losing)
        self.assertEqual(wrong.get_unit(victim.unit_id).current_hp, 0.25)
        for enemy in (first_immune, second_immune):
            self.assertEqual(wrong.get_unit(enemy.unit_id).current_hp, enemy.max_health)

        chosen, _ = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
        self.play(board, chosen)
        actual = None if victim.unit_id not in board.units else board.get_unit(victim.unit_id).current_hp
        atomic_json(Path('outcome.json'), dict(manual=manual, ineffective=losing, standard=chosen,
                    manual_target_defeated=True, ineffective_target_hp=0.25, actual_target_hp=actual))
        self.assertEqual(chosen.get('skill_code'), 'moon_pulse')
        self.assertEqual(chosen.get('direction'), manual['direction'])
        self.assertIsNone(actual)

    def flash_debuffs_two_foes_and_the_coin_is_per_real_attack(self):
        moon = create_hero('excel_r069', 1)
        first, second, ally, witness = (create_hero(code, side) for code, side in (
            ('bard', 2), ('bard', 2), ('bard', 1), ('bard', 1)))
        board = self.make_board([(moon, 5, 5), (first, 8, 9), (second, 9, 8), (ally, 8, 7), (witness, 8, 11)],
                                (moon, first, second, ally))
        first.base_stats.attack = 8
        second.base_stats.attack = second.base_stats.speed = 1
        first.current_mana = second.current_mana = ally.current_mana = witness.current_mana = 0
        for unit in (first, second, ally, witness):
            unit.max_health = unit.current_hp = 8
        witness.base_stats.defense = 1
        moon.cannot_move = True
        control = self.skill(moon, 'moon_flash', x=7, y=8)
        wrong = self.skill(moon, 'moon_flash', x=7, y=7)
        self.save_board(board, moon, '两敌不在同一脉冲方向，存在干净3×3可减益双敌，另一合法范围会连同友军一起减益')
        mistargeted = self.restore()
        self.play(mistargeted, wrong)
        self.assertTrue(mistargeted.get_unit(ally.unit_id).has_status('闪光弹'))

        def flash(world, selected):
            caster, one, two, friend = (world.get_unit(unit.unit_id) for unit in (moon, first, second, ally))
            self.play(world, selected)
            self.assertEqual((one.current_hp, two.current_hp, friend.current_hp), (8, 8, 8))
            self.assertEqual((one.stat('attack'), two.stat('attack'), two.stat('speed')), (7, 1, 1))
            self.assertEqual(one.get_status('闪光弹').duration, 3)
            self.assertEqual(two.get_status('闪光弹').duration, 3)
            self.assertFalse(friend.has_status('闪光弹'))
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.assertEqual((caster.current_mana, caster.get_skill('moon_flash').uses_this_turn), (0, 1))

        flash(board, control)
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=control, standard=chosen, friend_affected_on_wrong=True))
        self.assertEqual(chosen.get('skill_code'), 'moon_flash')
        flash(standard, chosen)

        one, exposed = (standard.get_unit(unit.unit_id) for unit in (first, witness))
        attack = dict(type='attack', unit_id=one.unit_id, target_unit_id=exposed.unit_id)
        hp, durations, coin_proofs = [], [], []
        for index, coin_result in enumerate((False, True, False)):
            self.advance(standard, one)
            before = exposed.current_hp
            probes = []

            def fixed_coin(*args, **kwargs):
                probes.append(dict(reaction_probe=reaction_probe_active(),
                                   ai_probe=bool(getattr(standard, '_ai_probe_active', False)),
                                   recent_calls=[row.name for row in extract_stack(limit=16)[:-1]]))
                return coin_result

            with patch.object(standard, 'roll_chance', side_effect=fixed_coin) as coin:
                self.play(standard, attack)
            atomic_json(Path('coin-trace.json'), probes)
            coin.assert_called_once_with(0.5, action_name='闪光弹普攻有效判定', beneficiary_player_id=one.player_id)
            self.assertEqual([(row['reaction_probe'], row['ai_probe']) for row in probes], [(False, False)])
            coin_proofs.append(probes[0])
            self.assertEqual(exposed.current_hp < before, coin_result)
            self.assertEqual(one.attacks_used, 1)
            self.assertTrue(any(('有效' if coin_result else '失效') in str(line) and '闪光弹普攻判定' in str(line)
                                for line in standard.logs))
            hp.append(exposed.current_hp)
            standard.perform_action(dict(type='end_turn', unit_id=one.unit_id))
            status = one.get_status('闪光弹')
            durations.append(status.duration if status else 0)
            self.assertEqual(durations[-1], 2 - index)
        self.assertEqual(one.stat('attack'), 8)
        atomic_json(Path('outcome.json'), dict(manual=control, standard=chosen, friend_affected_on_wrong=True,
                    hp_after_three_real_attacks=hp, debuff_remaining_after_own_round=durations,
                    coin_probes=coin_proofs))

    def flash_accepts_a_complete_clipped_remote_area_and_rejects_holes_and_far_areas(self):
        moon = create_hero('excel_r069', 1)
        enemy, outside = (create_hero('bard', 2) for _ in range(2))
        board = self.make_board([(moon, 5, 1), (enemy, 0, 0), (outside, 12, 3)], (moon, enemy, outside))
        enemy.current_mana = outside.current_mana = 0
        enemy_before, outside_before = enemy.current_hp, outside.current_hp
        clip = self.rectangle(0, 0, width=2, height=2)
        far = self.rectangle(10, 3)
        action = self.skill(moon, 'moon_flash', cells=clip)
        skill = moon.get_skill('moon_flash')
        notes = dict(clipped=clip, far=far, reach=moon.targeting_range(), retained_health=enemy_before,
                     preview=skill.preview(board, moon)['selection']['mode'])
        atomic_json(Path('outcome.json'), notes)
        for invalid in (far, clip[1:], [clip[0], clip[-1]]):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(moon, 'moon_flash', cells=invalid))
            self.assertEqual(skill.uses_this_turn, 0)
        self.assertEqual(notes['preview'], 'pattern_cells')
        self.assertEqual(sum(board.unit_distance_to_cell(moon, core.Position(**cell)) <= moon.targeting_range()
                             for cell in clip), 2)
        self.play(board, action)
        self.assertEqual((enemy.current_hp, outside.current_hp, skill.uses_this_turn), (enemy_before, outside_before, 1))
        self.assertTrue(enemy.has_status('闪光弹'))
        self.assertFalse(outside.has_status('闪光弹'))
        atomic_json(Path('outcome.json'), notes | dict(confirmed_enemy_effect=True, outside_effect=False))

    def flash_spends_a_hostile_shield_and_does_not_bypass_magic_immunity(self):
        moon = create_hero('excel_r069', 1)
        shielded, immune, exposed = (create_hero('bard', 2) for _ in range(3))
        board = self.make_board([(moon, 5, 5), (shielded, 7, 7), (immune, 8, 7), (exposed, 9, 7)],
                                (moon, shielded, immune, exposed))
        shielded.shields, immune.shields, immune.magic_immunity = 1, 1, True
        targets = shielded, immune, exposed
        health = tuple(unit.current_hp for unit in targets)
        for unit in targets:
            unit.current_mana = 0
        flash = self.skill(moon, 'moon_flash', cells=self.rectangle(7, 6))
        self.play(board, flash)
        self.assertEqual(tuple(unit.current_hp for unit in targets), health)
        self.assertEqual([unit.total_shields() for unit in targets], [0, 1, 0])
        self.assertEqual([unit.has_status('闪光弹') for unit in targets], [False, False, True])
        self.advance(board, moon)
        self.assertTrue(moon.get_skill('moon_flash').can_use(board, moon, flash)[0])
        self.play(board, flash)
        self.assertEqual(moon.get_skill('moon_flash').uses_this_battle, 2)
        self.assertEqual([unit.has_status('闪光弹') for unit in targets], [True, False, True])
        self.assertEqual(exposed.get_status('闪光弹').duration, 3)
