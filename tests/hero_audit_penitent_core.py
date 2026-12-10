"""R380 formal grant, thorn settlement, basic attack and full-turn input."""

import gzip
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class PenitentCoreAudit(GreatGodChoices):
    @staticmethod
    def skill(unit, code, **targets):
        return dict(type='skill', unit_id=unit.unit_id, skill_code=code, **targets)

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    @staticmethod
    def limit_opportunity(actor, keep):
        actor.cannot_normal_move = True
        actor.attacks_used = actor.attack_actions_per_turn()
        for skill in actor.action_skills():
            if skill.code != keep:
                if skill.max_uses_per_turn is not None:
                    skill.uses_this_turn = skill.max_uses_per_turn
                if skill.max_uses_per_battle is not None:
                    skill.uses_this_battle = skill.max_uses_per_battle

    def full_opportunity(self):
        actor, ally, front, flank = (create_hero(code, side) for code, side in (
            ('excel_r380', 1), ('excel_r222', 1), ('elite_soldier', 2), ('excel_r043', 2)))
        board = self.make_board([(actor, 5, 5), (ally, 6, 6), (front, 8, 5), (flank, 5, 8)],
                                (actor, front, ally, flank))
        actor.current_mana, front.current_mana = 1, 2
        self.assertIs(board.current_turn_unit(), actor)
        self.assertEqual(set(actor.skill_map()), {'light_wall', 'drain_mana', 'god_declaration',
                                                  'moon_dark_side', 'penitent_shackle'})
        self.assertEqual((actor.attacks_used, actor.normal_move_actions_used), (0, 0))
        self.assertIn(front.unit_id, board.basic_attack_target_ids_for_payload(actor))
        self.save_board(board, actor, '本人轮有敌友三族，范端有真可攻击敌人，完整标准自由选招')

    def shackle_grants_and_standard_prefers_the_front_ally(self):
        actor, ally = create_hero('excel_r380', 1), create_hero('elite_soldier', 1)
        enemies = [create_hero('elite_soldier', 2) for _ in range(4)]
        locations = ((8, 4), (8, 5), (8, 6), (7, 6))
        board = self.make_board([(actor, 5, 5), (ally, 7, 5),
                                 *((enemy, *cell) for enemy, cell in zip(enemies, locations))],
                                (actor, enemies[0], ally))
        self.limit_opportunity(actor, 'penitent_shackle')
        ally.base_stats.speed = 4
        enemies[1].base_stats.speed = 1
        actor.current_mana = 0
        action = self.skill(actor, 'penitent_shackle', target_unit_id=ally.unit_id)

        def settle(trial, chosen):
            caster, recipient = (trial.get_unit(unit.unit_id) for unit in (actor, ally))
            actual_target = trial.get_unit(chosen['target_unit_id'])
            self.play(trial, chosen)
            if actual_target is not recipient:
                atomic_json(Path('shackle-actual.json'), dict(
                    action=chosen, enemy_speed=actual_target.stat('speed'),
                    enemy_can_use_thorns='thorn_curse' in actual_target.skill_map(),
                    intended_ally_has_thorns='thorn_curse' in recipient.skill_map()))
            self.assertIs(actual_target, recipient)
            grant = recipient.get_skill('thorn_curse')
            self.assertEqual((recipient.stat('speed'), grant.owner, caster.current_mana), (2, recipient, 0))
            with self.assertRaises(core.ActionError):
                trial.perform_action(action)
            self.advance(trial, caster)
            self.play(trial, action)
            self.assertEqual((recipient.stat('speed'), sum(status.name == '枷锁荆棘' for status in recipient.statuses)),
                             (2, 1))
            self.assertIs(recipient.get_skill('thorn_curse'), grant)
            return dict(target=recipient.unit_id, speed=recipient.stat('speed'), permanent=True)

        self.compare(board, actor, '周围四名敌人，友军先持有枷锁以在下一本人轮获得荆棘', action, settle)

    def thorn_standard_counts_actual_cells_and_half_pierce(self):
        actor, donor, ally, large, shielded, immune, outside = (create_hero(code, side) for code, side in (
            ('excel_r380', 1), ('excel_r380', 1), ('elite_soldier', 1), ('excel_r222', 2),
            ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (donor, 2, 5), (ally, 5, 4), (large, 6, 5),
                                 (shielded, 4, 5), (immune, 4, 4), (outside, 7, 8)],
                                (donor, actor, outside))
        self.play(board, self.skill(donor, 'penitent_shackle', target_unit_id=actor.unit_id))
        self.advance(board, actor)
        self.limit_opportunity(actor, 'thorn_curse')
        actor.max_health, actor.current_hp, actor.current_mana = 5, 1, 0
        actor.base_stats.mana = 5
        for unit in (ally, large, shielded, immune, outside):
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 1
        shielded.shields = 1
        shielded.base_stats.defense = 2
        immune.magic_immunity = True
        command = self.skill(actor, 'thorn_curse')

        def settle(trial, chosen):
            source, friend, broad, guarded, immune_target, beyond = (
                trial.get_unit(unit.unit_id) for unit in (actor, ally, large, shielded, immune, outside))
            self.play(trial, chosen)
            self.assertEqual([unit.current_hp for unit in (friend, broad, guarded)],
                             [7, 7, 7.5])
            self.assertEqual((immune_target.current_hp, beyond.current_hp, guarded.total_shields()), (8, 8, 0))
            self.assertEqual((source.current_hp, source.current_mana, source.get_skill('thorn_curse').uses_this_turn),
                             (2, 4, 1))
            with self.assertRaises(core.ActionError):
                trial.perform_action(command)
            return dict(hp=[unit.current_hp for unit in (friend, broad, guarded, immune_target, beyond)],
                        reward_hp=source.current_hp, mana=source.current_mana, hit_cells=4)

        self.compare(board, actor, '真实枷锁授技。荆棘含双格敌人、单格盾敌、友军和魔免，核实际格数', command, settle)

    def thorn_preview_excludes_the_granted_large_casters_body(self):
        actor, caster, enemy = create_hero('excel_r380', 1), create_hero('excel_r222', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 2, 5), (caster, 5, 5), (enemy, 7, 5)], (actor, caster, enemy))
        self.play(board, self.skill(actor, 'penitent_shackle', target_unit_id=caster.unit_id))
        self.advance(board, caster)
        skill = caster.get_skill('thorn_curse')
        preview = skill.preview(board, caster)
        footprint = {p for p in board.unit_cells(caster)}
        chosen = {core.Position(**p) for p in preview['cells']}
        expected = {core.Position(x, y) for x in range(4, 8) for y in range(4, 8)} - footprint
        old_hp, enemy_hp = caster.current_hp, enemy.current_hp
        self.play(board, self.skill(caster, skill.code))
        ordered = sorted(footprint, key=lambda p: (p.y, p.x))
        atomic_json(Path('outcome.json'), dict(body=[p.to_dict() for p in ordered], preview=preview,
                    caster=caster.unit_id, old_hp=old_hp, hp=caster.current_hp,
                    before_enemy_hp=enemy_hp, enemy_hp=enemy.current_hp))
        self.assertEqual(chosen, expected)
        self.assertNotIn(caster.unit_id, preview['target_unit_ids'])
        self.assertLess(enemy.current_hp, enemy_hp)
        self.assertEqual(caster.current_hp, old_hp)

    def unit_skills_settle_on_the_declared_cell_after_evasion(self):
        records = []
        for code in ('moon_dark_side', 'penitent_shackle'):
            actor, evader, entrant, mecha = (create_hero(unit_code, side) for unit_code, side in (
                ('excel_r380', 1), ('dark_human', 2), ('bard', 2), ('excel_r222', 1)))
            original, destination = core.Position(8, 5), core.Position(7, 5)
            board = self.make_board([(actor, 5, 5), (evader, 8, 5), (entrant, 8, 6), (mecha, 11, 2)],
                                    (actor, evader, entrant, mecha))
            evader.current_mana = 3
            targets = {'target_unit_id': evader.unit_id}
            if code == 'moon_dark_side':
                targets['option_code'] = '机甲'
            action = self.skill(actor, code, **targets)
            board.perform_action(action)
            if board.pending_chain is None:
                atomic_json(Path('outcome.json'), dict(code=code, action=action, no_reaction_window=True,
                            actual_race=evader.race, skills=list(evader.skill_map()), logs=board.logs))
            self.assertIsNotNone(board.pending_chain)
            for _ in range(30):
                if board.pending_chain is None or board.pending_chain.current_unit_id() == evader.unit_id:
                    break
                board.perform_action({'type': 'chain_skip'})
            self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
            response = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', **destination.to_dict())
            move = board.move_unit
            entered = []

            def fill_vacated_cell(unit, end, **kwargs):
                result = move(unit, end, **kwargs)
                if unit is evader and end == destination and not result.cancelled:
                    outcome = move(entrant, original, via_skill=True, forced=True, triggered_by_reaction=True)
                    entered.append(not outcome.cancelled)
                return result

            with patch.object(board, 'move_unit', side_effect=fill_vacated_cell):
                self.play(board, response)
            self.assertEqual((evader.position, entrant.position, entered), (destination, original, [True]))
            records.append(dict(code=code, action=action, response=response, enter_position=original.to_dict(),
                                leave_position=evader.position.to_dict(), races=[evader.race, entrant.race],
                                shackle=[evader.has_status('枷锁荆棘'), entrant.has_status('枷锁荆棘')]))
        atomic_json(Path('outcome.json'), dict(cases=records))
        self.assertEqual(records[0]['races'], ['人类', '机甲'])
        self.assertEqual(records[1]['shackle'], [False, True])

    def declaration_treats_same_race_mount_and_rider_as_one_recipient(self):
        actor, rider = create_hero('excel_r380', 1), create_hero('dragon_rider', 2)
        board = core.Battle(width=12, height=12)
        board.add_unit(actor, core.Position(4, 7))
        board.add_unit(rider, core.Position(6, 7))
        board.configure_turn_order([actor.unit_id, rider.unit_id])
        board.start_battle()
        mount = board.mounted_unit_for(rider)
        self.assertIsNotNone(mount)
        mount.race = rider.race
        mount.base_stats.speed = 4
        mount.shields = 1
        cast = self.skill(actor, 'god_declaration', option_code=f'{rider.race}|speed|minus')
        declared = board.build_queued_action(cast)
        self.assertIn(mount.unit_id, declared.target_unit_ids)
        self.assertNotIn(rider.unit_id, declared.target_unit_ids)
        self.play(board, cast)
        first = (mount.total_shields(), mount.stat('speed'), bool(mount.get_status('神的宣言·速-2')))
        self.advance(board, actor)
        self.play(board, cast)
        second = (mount.total_shields(), mount.stat('speed'), bool(mount.get_status('神的宣言·速-2')))
        atomic_json(Path('outcome.json'), dict(queued=declared.target_unit_ids, mount=mount.unit_id, rider=rider.unit_id,
                    shielded=first, unshielded=second))
        self.assertEqual(first, (0, 4, False))
        self.assertEqual(second, (0, 2, True))
        self.assertIsNone(rider.get_status('神的宣言·速-2'))

    def penance_triggers_on_actual_basic_and_checks_source_team_damage(self):
        actor, enemy, ward = create_hero('excel_r380', 1), create_hero('elite_soldier', 2), create_hero('elite_soldier', 1)
        board = self.make_board([(actor, 5, 5), (enemy, 7, 5), (ward, 8, 5)], (actor, ward, enemy))
        self.limit_opportunity(actor, 'none')
        actor.attacks_used = 0
        for unit in (enemy, ward):
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 1
        enemy.shields = 1
        attack = dict(type='attack', unit_id=actor.unit_id, target_unit_id=enemy.unit_id)
        self.save_board(board, actor, '实际普攻穿盾带出忏悔，下个敌方本人轮对照真实伤害和护盾零伤')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())

        def exercise(world, chosen, response):
            owner, victim, ally = (world.get_unit(unit.unit_id) for unit in (actor, enemy, ward))
            self.assertEqual((chosen['type'], chosen['target_unit_id']), ('attack', victim.unit_id))
            wall, cpu = perf_counter(), process_time()
            self.play(world, chosen)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            due = victim.get_status('忏悔待决')
            self.assertIsNotNone(due)
            self.assertEqual((victim.total_shields(), victim.current_hp, due.armed), (0, 7, False))
            self.advance(world, ally)
            self.assertFalse(due.armed)
            self.advance(world, victim)
            self.assertTrue(due.armed)
            if response:
                if response == 'shielded':
                    ally.shields = 1
                self.play(world, dict(type='attack', unit_id=victim.unit_id, target_unit_id=ally.unit_id))
            self.assertEqual(due.dealt_damage, response == 'hit')
            self.play(world, {'type': 'end_turn'})
            self.assertEqual(victim.current_hp, 7 if response == 'hit' else 6.5)
            self.assertIsNone(victim.get_status('忏悔待决'))
            self.assertEqual(ally.current_hp < 8, response == 'hit')
            return dict(victim_hp=victim.current_hp, ally_hp=ally.current_hp), elapsed

        manual, elapsed = exercise(board, attack, None)
        standard = CatChoiceAudit.restore(raw)
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        actual, _ = exercise(standard, chosen, None)
        successful, _ = exercise(CatChoiceAudit.restore(raw), attack, 'hit')
        shielded, _ = exercise(CatChoiceAudit.restore(raw), attack, 'shielded')
        self.assertEqual(actual, manual)
        self.assertEqual(len(standard.all_units()), 30)
        atomic_json(Path('outcome.json'), dict(manual=attack, standard=chosen, skipped=manual,
                    strikes_ally=successful, shielded_hit=shielded))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    selection='正式普通攻击破盾并触发忏悔待决', action=attack, samples_wall_cpu_ms=[elapsed],
                    verified_components=['PenanceAttackTrait']))
