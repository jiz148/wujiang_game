"""R214 formal area declarations, damage, fees and shared skills."""

import random
from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_ed_choices import EdChoices, Position, create_hero
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.yasha_ship import YashaFourLegShip
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class YuanosukeRules(EdChoices):
    def actor_and_targets(self, proper_ally=(6, 6), *, at=(5, 5), enemy_cell=(6, 5)):
        actor = create_hero('excel_r214', 1)
        ally = create_hero('bard', 1)
        enemy, distant = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(actor, *at), (ally, *proper_ally), (enemy, *enemy_cell), (distant, 14, 8)],
                           (actor, enemy, ally, distant))
        for unit in (ally, enemy, distant):
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 4
            unit.current_mana = 0
        return board, actor, ally, enemy, distant

    def named_area_hits_both_factions_and_arc_uses_the_right_three_cells(self):
        observations = {}
        for code in ('rose_cut', 'thorn_cut', 'lily_cut', 'bellflower_cut', 'arc_basic'):
            ally_cell = (7, 5) if code == 'thorn_cut' else (6, 6)
            board, actor, ally, enemy, distant = self.actor_and_targets(ally_cell)
            enemy.magic_immunity = True
            if code == 'arc_basic':
                action = dict(type='attack', unit_id=actor.unit_id, target_unit_id=enemy.unit_id, choice_code='right')
            elif code == 'rose_cut':
                action = self.skill(actor, code)
            else:
                coords = {
                    'thorn_cut': [(6, 5), (7, 5), (8, 5), (9, 5)],
                    'lily_cut': [(6, 5), (6, 6), (7, 5), (7, 6)],
                    'bellflower_cut': [(6, 5), (6, 6), (5, 6)],
                }[code]
                action = self.skill(actor, code, cells=[dict(x=x, y=y) for x, y in coords])
            queued = board.build_queued_action(action)
            wall, cpu = perf_counter(), process_time()
            self.play(board, action)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            if code == 'arc_basic':
                atomic_json(Path('trigger.json'), dict(
                    requested_units=30, actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
                    verified_components=['ArcAttackTrait'], choice=action, samples_wall_cpu_ms=[elapsed],
                    selection='正式弧形普攻向右三格，敌方和友方实际受伤。',
                ))
            observations[code] = dict(ally_lost=8 - ally.current_hp, enemy_lost=8 - enemy.current_hp,
                                      outside_lost=8 - distant.current_hp, targets=queued.target_unit_ids,
                                      actual_caster=actor.unit_id, expected_targets=[ally.unit_id, enemy.unit_id],
                                      declared_cells=[cell.to_dict() for cell in queued.target_cells],
                                      ally_statuses=[status.name for status in ally.statuses])
        self.evidence(areas=observations)
        for code, row in observations.items():
            with self.subTest(code=code):
                amount = 0.5 if code == 'arc_basic' else 0.25
                self.assertEqual((row['ally_lost'], row['enemy_lost'], row['outside_lost']), (amount, amount, 0))
                self.assertCountEqual(row['targets'], row['expected_targets'])
        self.assertIn('玫瑰封技', observations['rose_cut']['ally_statuses'])
        self.assertIn('蔷薇禁回', observations['thorn_cut']['ally_statuses'])

    def thorn_uses_current_attack_and_adds_one_for_the_second_covered_body_cell(self):
        actor = create_hero('excel_r214', 1)
        foe = YashaFourLegShip(2)
        reactor = create_hero('bard', 2)
        board = self.board([(actor, 5, 5), (foe, 6, 5), (reactor, 8, 5)], (actor, reactor))
        foe.current_hp = foe.max_health = 10
        foe.base_stats.defense = 6
        reactor.current_hp = reactor.max_health = 8
        reactor.current_mana = 2
        action = self.skill(actor, 'thorn_cut', cells=[dict(x=x, y=5) for x in (6, 7, 8, 9)])
        self.save_board(board, actor, '蔷薇真实连锁期间改变施放者当前攻。二格目标的覆盖修正和当时攻分别影响实际伤害。')

        def settle(world, *, strengthen):
            source, protected, body = (world.get_unit(unit.unit_id) for unit in (actor, reactor, foe))
            world.perform_action(action)
            self.assertEqual(world.pending_chain.current_unit_id(), protected.unit_id)
            if strengthen:
                source.add_status(StatModifierStatus('受控连锁攻增益', attack_delta=2), source=source)
            self.play(world, dict(type='chain_react', unit_id=protected.unit_id, action_code='protection',
                                 target_unit_ids=[protected.unit_id]))
            self.assertEqual((protected.current_hp, protected.current_mana), (8, 1))
            return dict(body_lost=10 - body.current_hp, source_current_attack=source.stat('attack'),
                        two_covered_cells=world.unit_hit_count_for_cells(body, [Position(x, 5) for x in (6, 7, 8, 9)]),
                        enemy_commitment_reacted=True, source_paid=5 - source.current_mana)

        unchanged = settle(self.restore(), strengthen=False)
        strengthened = settle(board, strengthen=True)
        self.evidence(unchanged=unchanged, attack_changed_during_chain=strengthened)
        self.assertEqual((unchanged['two_covered_cells'], strengthened['two_covered_cells']), (2, 2))
        self.assertEqual((unchanged['body_lost'], strengthened['body_lost']), (0.125, 0.5))

    def real_clipped_lily_uses_public_random_and_gives_each_capped_reward(self):
        results = []
        for seed, paid_reward in ((1, 'mana'), (2, 'hp')):
            board, actor, ally, foe, _ = self.actor_and_targets((4, 1), at=(1, 0), enemy_cell=(0, 0))
            actor.max_health, actor.current_hp, actor.current_mana = 8, 7.875, 4.5
            trimmed = self.skill(actor, 'lily_cut', cells=[dict(x=0, y=0)])
            random.seed(seed)
            option = board.skill_action_entry(actor, actor.get_skill('lily_cut'))
            result = dict(public_clipped_offered=[dict(x=0, y=0)] in option['preview']['selection']['patterns'],
                          initial_seed=seed)
            results.append(result)
            self.evidence(clip=results)
            self.play(board, trimmed)
            result.update(mana=actor.current_mana, hp=actor.current_hp, foe_hp=foe.current_hp, ally_hp=ally.current_hp,
                          public=[line for line in board.logs if '百合' in line])
            self.evidence(clip=results)
            self.assertTrue(result['public_clipped_offered'])
            self.assertEqual((foe.current_hp, ally.current_hp), (7.75, 8))
            self.assertEqual((actor.current_mana, actor.current_hp), (5, 7.875) if paid_reward == 'mana' else (4.5, 8))

    def native_all_skills_ignore_magic_immunity_in_actual_granted_sword_pierce(self):
        actor, first_sword, second_sword = [create_hero(code, 1) for code in ('excel_r214', 'excel_r041', 'excel_r047')]
        enemy, shielded = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(actor, 5, 5), (first_sword, 11, 3), (second_sword, 12, 3),
                            (enemy, 6, 5), (shielded, 7, 5)], (actor, enemy))
        for victim in (enemy, shielded):
            victim.current_hp = victim.max_health = 8
            victim.base_stats.defense = 4
            victim.magic_immunity = True
            victim.current_mana = 0
        shielded.shields = 1
        code = 'chess_synergy_pierce'
        heroes = (actor, first_sword, second_sword)
        self.assertNotIn(code, actor.skill_map())
        catalog = {unit.hero_code: dict(role=unit.role, race=unit.race, attribute=unit.attribute) for unit in heroes}
        matches = synergy_counts([SimpleNamespace(code=unit.hero_code) for unit in heroes], catalog)
        sword = next(row for row in matches if row['name'] == '剑士')
        self.assertEqual((sword['count'], sword['tier']), (3, 1))
        field = SynergyField({1: [sword]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(code, actor.skill_map())
        action = self.skill(actor, code, cells=[dict(x=x, y=5) for x in (6, 7)])
        self.save_board(board, actor, '实授三剑羁绊免费穿刺，两位魔免敌军中一位有普通盾。')
        wall, cpu = perf_counter(), process_time()
        self.play(board, action)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(actual_hp=[enemy.current_hp, shielded.current_hp], shield_remaining=shielded.total_shields(),
                      paid=5 - actor.current_mana, used=actor.get_skill(code).uses_this_turn)
        self.assertEqual((enemy.current_hp, shielded.current_hp, shielded.total_shields(), actor.current_mana),
                         (7.5, 8, 0, 5))
        with self.assertRaises(ActionError):
            board.perform_action(action)
        self.advance(board, actor)
        hp_before_protection = enemy.current_hp
        self.assertEqual(hp_before_protection, 7.75)
        enemy.current_mana = 1
        board.perform_action(action)
        self.assertEqual(board.pending_chain.current_unit_id(), enemy.unit_id)
        self.play(board, dict(type='chain_react', unit_id=enemy.unit_id, action_code='protection',
                             target_unit_ids=[enemy.unit_id]))
        cadence = next(trait for trait in actor.traits if type(trait).__name__ == 'BladeCadence')
        self.assertEqual((cadence.pending_evades, cadence.evades_this_turn, enemy.current_hp, enemy.current_mana,
                          enemy.total_shields()), (1, 0, hp_before_protection, 0, 1))
        self.evidence(actual_hp=[enemy.current_hp, shielded.current_hp], shield_remaining=shielded.total_shields(),
                      paid=5 - actor.current_mana, used=actor.get_skill(code).uses_this_turn,
                      accepted_sword_reaction_pending=cadence.pending_evades)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
            verified_components=['BladeMagicPierceTrait'], choice=action, samples_wall_cpu_ms=[elapsed],
            selection='实际授予的非五斩术技能伤穿过魔免，普通盾仍挡伤。',
        ))

    def red_finger_pauses_magic_bypass_and_free_power_penalty_until_owner_turn_ends(self):
        source, finger = create_hero('excel_r214', 1), create_hero('excel_r231', 2)
        immune, normal = create_hero('bard', 2), create_hero('bard', 2)
        board = self.board([(source, 5, 5), (finger, 2, 5), (immune, 6, 5), (normal, 6, 6)],
                           (finger, source, immune, normal))
        for target in (immune, normal):
            target.current_hp = target.max_health = 8
            target.base_stats.defense = 4
            target.current_mana = 0
        immune.magic_immunity = True
        red_finger = self.skill(finger, 'crimson_red_finger', cells=[dict(x=x, y=5) for x in (3, 4, 5)])
        self.play(board, red_finger)
        self.assertTrue(source.innate_traits_suppressed())
        self.advance(board, source)
        rose = self.skill(source, 'rose_cut')
        mana = source.current_mana
        self.play(board, rose)
        sealed = (immune.current_hp, normal.current_hp, mana - source.current_mana)
        self.evidence(sealed=list(sealed), actual_red_finger=[line for line in board.logs if '暗红一指' in line])
        self.assertEqual(sealed, (8, 7.5, 1))
        self.play(board, dict(type='end_turn', unit_id=source.unit_id))
        self.assertFalse(source.innate_traits_suppressed())
        self.advance(board, source)
        before_hp, mana = immune.current_hp, source.current_mana
        self.play(board, rose)
        restored = (before_hp - immune.current_hp, mana - source.current_mana)
        self.evidence(sealed=list(sealed), restored=list(restored),
                      actual_red_finger=[line for line in board.logs if '暗红一指' in line])
        self.assertEqual(restored, (0.25, 0))
