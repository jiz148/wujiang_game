"""R168's common abilities on formal 30-unit action boards."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_moon_spirit_shots import MoonSpiritShotAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MoonSpiritCommonAudit(MoonSpiritShotAudit):
    def standard_evades_a_real_fatal_attack_for_half_a_mana(self):
        actor, attacker = (create_hero(code, side) for code, side in (('excel_r168', 1), ('bard', 2)))
        battle = self.make_board([(attacker, 3, 5), (actor, 0, 5)], (attacker, actor))
        attacker.base_stats.attack = 10
        actor.current_hp, actor.current_mana = 0.25, 1
        attack = self.attack(attacker, actor)
        battle.perform_action(attack)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(actor.get_skill('evasion').chain_speed, 2)
        self.assertEqual(battle.pending_chain.queued_action.target_cells, [core.Position(0, 5)])
        self.save_board(battle, actor, '真实边缘致命普攻，跳过会阵亡；一格合法回避避免原格伤害')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)

        manual = dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion', x=0, y=4)
        for x, y in ((0, 5), (0, 3), (-1, 5)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(manual | dict(x=x, y=y))
        self.assertEqual((actor.current_mana, actor.get_skill('evasion').uses_this_battle), (1, 0))
        self.play(battle, manual)
        self.assertEqual((actor.current_hp, actor.current_mana, actor.position), (0.25, 0.5, core.Position(0, 4)))

        standard = self.restore()
        source = standard.get_unit(actor.unit_id)
        options = standard.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(standard, source, options, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(attack=attack, manual=manual, standard=chosen, skipped_defeated=True))
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.get('action_code'), 'evasion')
        self.play(standard, chosen)
        self.assertEqual((source.current_hp, source.current_mana, self.arcana(source).arcana_points), (0.25, 0.5, 0))
        self.assertEqual(core.Position(0, 5).distance_to(source.position), 1)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
                    verified_components=['evasion'], samples_wall_cpu_ms=[sample], candidates=len(options),
                    selection='真实来袭的标准回避', choice=chosen, seed=self.audit_spec['seed']))

    def standard_pierces_two_targets_with_one_legal_ranged_line(self):
        actor, near, far, outside = (create_hero(code, side) for code, side in (
            ('excel_r168', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 5, 5), (near, 9, 5), (far, 10, 5), (outside, 10, 7)], (actor, near))
        actor.cannot_move = True
        near.current_hp = far.current_hp = 0.25
        outside.current_hp = 4
        manual = self.skill(actor, 'remote_pierce', cells=[dict(x=9, y=5), dict(x=10, y=5)])
        self.assertIn(near.unit_id, battle.basic_attack_preview_for_payload(actor)['target_unit_ids'])
        self.assertNotIn(far.unit_id, battle.basic_attack_preview_for_payload(actor)['target_unit_ids'])
        with self.assertRaises(core.ActionError):
            battle.perform_action(manual | {'cells': [dict(x=10, y=6), dict(x=10, y=7)]})
        self.assertEqual(actor.current_mana, 4)
        self.save_board(battle, actor, '一格在范4边缘，下一格超出普攻；远程穿刺能一招击破两敌')

        def settle(board, payload):
            source = board.get_unit(actor.unit_id)
            self.assertCountEqual(board.build_queued_action(payload).target_unit_ids, [near.unit_id, far.unit_id])
            self.play(board, payload)
            self.assertNotIn(near.unit_id, board.units)
            self.assertNotIn(far.unit_id, board.units)
            self.assertEqual((source.current_mana, source.attacks_used, self.arcana(source).arcana_points), (2.5, 0, 0))
            self.assertEqual(board.get_unit(outside.unit_id).current_hp, 4)

        settle(battle, manual)
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=chosen))
        self.assertEqual(chosen.get('skill_code'), 'remote_pierce')
        settle(standard, chosen)

    def piercing_respects_defenses_and_the_owner_turn_usage_limit(self):
        actor, shielded, immune = (create_hero(code, side) for code, side in (
            ('excel_r168', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 5, 5), (shielded, 9, 5), (immune, 10, 5)], (actor, shielded))
        for unit in (shielded, immune):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense = 4
            unit.shields = 1
        immune.magic_immunity = True
        cast = self.skill(actor, 'remote_pierce', cells=[dict(x=9, y=5), dict(x=10, y=5)])
        actor.current_mana = 1
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        actor.base_stats.mana = actor.current_mana = 6
        skill = actor.get_skill('remote_pierce')
        self.play(battle, cast)
        self.assertEqual((actor.current_mana, skill.uses_this_turn, shielded.current_hp,
                          shielded.total_shields(), immune.current_hp, immune.total_shields()), (4.5, 1, 8, 0, 8, 1))
        self.play(battle, cast)
        self.assertEqual((actor.current_mana, skill.uses_this_turn, shielded.current_hp, immune.current_hp), (3, 2, 7.75, 8))
        with self.assertRaisesRegex(core.ActionError, '次数'):
            battle.perform_action(cast)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (3, 2))
        self.advance(battle, actor)
        self.play(battle, cast)
        self.assertEqual((skill.uses_this_turn, skill.uses_this_battle, shielded.current_hp, immune.current_hp), (1, 3, 7.5, 8))
