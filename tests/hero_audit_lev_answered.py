"""R157 四项已答规则的独立正式实战用例。"""

import gzip
import time
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_lev_special import LevSpecialAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.battle_dance_lev import BattleDanceField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LevAnsweredAudit(LevSpecialAudit):
    def dance_disappears_at_its_owners_real_destruction(self):
        owner, donor, witness = (create_hero('excel_r157', 1) for _ in range(3))
        killer = create_hero('bard', 2)
        battle = self.make_board([(owner, 5, 5), (donor, 9, 5), (witness, 5, 4), (killer, 5, 6)],
                                 (owner, donor, killer, witness))
        owner.current_hp = 0.25
        killer.base_stats.attack = 10
        base_attack = witness.stat('attack')
        vanishing = self.use_dance(battle, owner, 4, 3)
        self.advance(battle, donor)
        staying = self.use_dance(battle, donor, 7, 4)
        self.advance(battle, killer)
        self.assertTrue(vanishing.contains(battle, witness))
        self.assertFalse(staying.contains(battle, witness))
        self.assertEqual(witness.stat('attack'), base_attack + 3)
        self.assertGreater(vanishing.owner_turns_left, 0)
        other_before = (staying.cells, staying.owner_turns_left)

        attack = dict(type='attack', unit_id=killer.unit_id, target_unit_id=owner.unit_id)
        units_at_start = len(battle.all_units())
        wall_start, cpu_start = time.perf_counter(), time.process_time()
        self.apply(battle, attack)
        sample = [(time.perf_counter() - wall_start) * 1000, (time.process_time() - cpu_start) * 1000]
        self.assertFalse(owner.alive)
        self.assertNotIn(owner.unit_id, battle.units)
        self.assertIsNone(battle.winner)
        self.assertIs(battle.current_turn_unit(), killer)
        self.assertEqual([field for field in battle.field_effects if isinstance(field, BattleDanceField)], [staying])
        self.assertEqual((staying.cells, staying.owner_turns_left), other_before)
        self.assertEqual(witness.stat('attack'), base_attack)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units_at_start,
                    selection='正式普攻击破列夫并立即撤掉其舞曲', samples_wall_cpu_ms=[sample],
                    seed=self.audit_spec['seed'], action=attack,
                    verified_components=['BattleDanceField', 'LevDanceTrait'],
                    before=dict(field_count=2, witness_attack=base_attack + 3),
                    after=dict(field_count=1, witness_attack=witness.stat('attack'),
                               actual_units=len(battle.all_units()))))
        atomic_json(Path('outcome.json'), dict(decision='SEM-R157-01', attack=attack,
                    removed=vanishing.component_id, retained=staying.component_id,
                    retained_turns=staying.owner_turns_left, observer_attack=witness.stat('attack')))

    def prelude_can_select_the_occupied_allied_or_enemy_dance(self):
        evidence = {}
        for side in ('ally', 'enemy'):
            with self.subTest(side=side):
                ally = create_hero('excel_r157', 1)
                enemy = create_hero('excel_r157', 2)
                actor = create_hero('excel_r157', 1)
                battle = self.make_board([(ally, 6, 5), (enemy, 8, 8), (actor, 7, 6)], (ally, enemy, actor))
                self.use_dance(battle, ally, 4, 4)
                self.advance(battle, enemy)
                self.use_dance(battle, enemy, 6, 5)
                self.advance(battle, actor)
                fields = {key: next(field for field in battle.field_effects
                                    if isinstance(field, BattleDanceField) and field.source_id == owner.unit_id)
                          for key, owner in (('ally', ally), ('enemy', enemy))}
                skill = actor.get_skill('prelude')
                self.assertTrue(all(field.contains(battle, actor) for field in fields.values()))
                options = {option['code'] for option in skill.preview(battle, actor)['selection']['options']}
                self.assertEqual(options, {field.component_id for field in fields.values()})
                selected = fields[side]
                other = fields['enemy' if side == 'ally' else 'ally']
                other_before = (other.cells, other.owner_turns_left)
                selected_turns = selected.owner_turns_left
                self.assertEqual(actor.attack_actions_per_turn(), 1)

                action = dict(type='skill', unit_id=actor.unit_id, skill_code=skill.code,
                              option_code=selected.component_id)
                self.apply(battle, action)
                expanded = self.rectangle(2, 2, 10) if side == 'ally' else self.rectangle(4, 3, 10)
                self.assertEqual((selected.cells, selected.owner_turns_left), (expanded, selected_turns + 2))
                self.assertEqual((other.cells, other.owner_turns_left), other_before)
                self.assertEqual((actor.attacks_used, actor.attack_actions_per_turn(), skill.uses_this_battle), (0, 3, 1))
                evidence[side] = dict(action=action, expanded_cells=len(selected.cells),
                                      original_turns=selected_turns, new_turns=selected.owner_turns_left,
                                      other_turns=other.owner_turns_left)
        atomic_json(Path('outcome.json'), dict(decision='SEM-R157-02', selections=evidence))

    def jupiter_binds_to_any_live_dance_until_recipients_turn_ends(self):
        lev = create_hero('excel_r157', 1)
        other = create_hero('excel_r157', 2)
        observer = create_hero('elite_soldier', 1)
        target = create_hero('elite_soldier', 2)
        battle = self.make_board([(lev, 5, 6), (other, 12, 8), (observer, 2, 2), (target, 9, 7)],
                                 (other, lev, observer, target))
        target.max_health = target.current_hp = 20
        target.base_stats.speed = 4
        foreign = self.use_dance(battle, other, 8, 5)
        self.advance(battle, lev)
        shared = self.use_dance(battle, lev, 4, 5)
        self.assertTrue(shared.contains(battle, lev))
        self.assertFalse(foreign.contains(battle, lev))
        self.assertFalse(shared.contains(battle, other))
        self.assertTrue(all(field.contains(battle, target) for field in (shared, foreign)))

        start = target.position
        other_only = core.Position(11, 7)
        outside = core.Position(11, 4)
        self.assertNotIn(other_only, shared.cells)
        self.assertIn(other_only, foreign.cells)
        self.assertTrue(all(outside not in field.cells for field in (shared, foreign)))
        self.assertIn(outside, battle.reachable_positions(target, max_distance=4))
        jupiter = dict(type='skill', unit_id=lev.unit_id, skill_code='jupiter')
        declared = battle.build_queued_action(jupiter)
        self.assertIn(target.unit_id, declared.target_unit_ids)
        self.assertNotIn(other.unit_id, declared.target_unit_ids)
        other_hp = other.current_hp
        self.apply(battle, jupiter)
        self.assertTrue(target.has_status('木星禁离'))
        self.assertEqual((other.current_hp, other.has_status('木星禁离')), (other_hp, False))

        self.advance(battle, observer)
        self.assertTrue(target.has_status('木星禁离'))
        self.advance(battle, target)
        self.assertTrue(target.has_status('木星禁离'))
        self.assertIn(other_only, battle.reachable_positions(target, max_distance=4))
        self.assertNotIn(outside, battle.reachable_positions(target, max_distance=4))
        invalid_path = [core.Position(10, 6), core.Position(11, 5), outside]
        illegal = dict(type='move', unit_id=target.unit_id, path=[cell.to_dict() for cell in invalid_path])
        with self.assertRaises(core.ActionError):
            battle.perform_action(illegal)
        self.assertEqual(target.position, start)
        cross = dict(type='move', unit_id=target.unit_id,
                     path=[core.Position(10, 7).to_dict(), other_only.to_dict()])
        self.apply(battle, cross)
        self.assertEqual(target.position, other_only)
        self.assertTrue(target.has_status('木星禁离'))
        self.assertFalse(battle.can_place_unit(target, outside, ignore=target, mover=target))

        self.advance(battle, other)
        self.assertFalse(target.has_status('木星禁离'))
        self.assertTrue(all(field in battle.field_effects for field in (shared, foreign)))
        self.advance(battle, target)
        self.assertTrue(all(field in battle.field_effects for field in (shared, foreign)))
        leave = dict(type='move', unit_id=target.unit_id,
                     path=[core.Position(11, y).to_dict() for y in (6, 5, 4)])
        self.apply(battle, leave)
        self.assertEqual(target.position, outside)
        atomic_json(Path('outcome.json'), dict(decision='SEM-R157-03', declared=declared.target_unit_ids,
                    foreign_only=dict(unit=other.unit_id, hp_before=other_hp, hp_after=other.current_hp,
                                      bound=other.has_status('木星禁离')),
                    prevented=illegal, crossed=cross, left_after_recipient_turn=leave,
                    actual_position=target.position.to_dict()))

    def jupiter_damage_board(self):
        lev = create_hero('excel_r157', 1)
        weak, strong, toughest, shielded, finish = (create_hero('elite_soldier', 2) for _ in range(5))
        enemies = weak, strong, toughest, shielded, finish
        battle = self.make_board([(lev, 3, 5), (weak, 9, 5), (strong, 9, 8), (toughest, 8, 10),
                                  (shielded, 6, 10), (finish, 9, 7)], (lev, *enemies))
        for enemy, defense in zip(enemies, (5, 8, 12, 5, 4)):
            enemy.max_health = enemy.current_hp = 20
            enemy.base_stats.defense = defense
        shielded.shields = 1
        finish.current_hp = 0.25
        lev.current_mana = 1
        self.apply(battle, self.move(lev, core.Position(4, 5)))
        self.use_dance(battle, lev, 4, 5)
        self.assertEqual((lev.stat('attack'), lev.current_mana), (5, 0))
        self.assertEqual([enemy.stat('defense') for enemy in enemies], [5, 8, 12, 5, 4])
        return battle, lev, tuple(enemy.unit_id for enemy in enemies)

    def check_jupiter_damage(self, battle, action, enemy_ids):
        declared = battle.build_queued_action(action)
        self.assertEqual(set(declared.target_unit_ids), set(enemy_ids))
        self.apply(battle, action)
        weak, strong, toughest, shielded = (battle.get_unit(unit_id) for unit_id in enemy_ids[:-1])
        self.assertEqual((weak.current_hp, strong.current_hp, toughest.current_hp), (19, 19.875, 19.9922))
        self.assertTrue(all(enemy.has_status('木星禁离') for enemy in (weak, strong, toughest)))
        self.assertEqual((shielded.current_hp, shielded.total_shields()), (20, 0))
        self.assertFalse(shielded.has_status('木星禁离'))
        self.assertNotIn(enemy_ids[-1], battle.units)
        survivors = (weak, strong, toughest, shielded)
        return dict(declared=list(declared.target_unit_ids), defeated=enemy_ids[-1],
                    defenses=[enemy.stat('defense') for enemy in survivors],
                    health=[enemy.current_hp for enemy in survivors],
                    bound=[enemy.has_status('木星禁离') for enemy in survivors],
                    shields=shielded.total_shields())

    def jupiter_uses_attack_six_against_defense_and_shield_blocks(self):
        battle, lev, enemy_ids = self.jupiter_damage_board()
        action = dict(type='skill', unit_id=lev.unit_id, skill_code='jupiter')
        result = self.check_jupiter_damage(battle, action, enemy_ids)
        atomic_json(Path('outcome.json'), dict(decision='SEM-R157-04', action=action, result=result))

    def standard_chooses_jupiter_to_hit_multiple_enemies(self):
        battle, lev, enemy_ids = self.jupiter_damage_board()
        action = dict(type='skill', unit_id=lev.unit_id, skill_code='jupiter')
        opponents = [battle.get_unit(unit_id) for unit_id in enemy_ids]
        self.assertTrue(all(not battle.unit_target_in_range_and_line(lev, enemy, lev.targeting_range())
                            for enemy in opponents))

        def play(board, choice):
            return self.check_jupiter_damage(board, choice, enemy_ids)

        self.compare(battle, lev, '30单位；走入舞曲后魔为0，普攻范外有5敌，木星能击破低血者并限制其他受体',
                     action, play)

    def jupiter_shared_area_choice(self):
        lev = create_hero('excel_r157', 1)
        ally = create_hero('elite_soldier', 1)
        survivor, defeated, shielded, outsider = (create_hero('elite_soldier', 2) for _ in range(4))
        board_pieces = [(lev, 5, 6), (ally, 5, 5), (survivor, 4, 7), (defeated, 7, 6),
                        (shielded, 8, 7), (outsider, 3, 7)]
        battle = self.make_board(board_pieces, (lev, survivor))
        for unit in (ally, survivor, defeated, shielded, outsider):
            unit.max_health = unit.current_hp = 20
        survivor.max_health = survivor.current_hp = 1
        survivor.base_stats.defense = 12
        defeated.current_hp = 0.75
        shielded.shields = 1
        lev.current_mana = 1
        self.use_dance(battle, lev, 4, 5)
        control = dict(type='skill', unit_id=lev.unit_id, skill_code='jupiter')

        def play(board, action):
            actor = board.get_unit(lev.unit_id)
            walker = board.get_unit(survivor.unit_id)
            shield = board.get_unit(shielded.unit_id)
            skill = actor.get_skill('jupiter')
            self.apply(board, action)
            self.assertNotIn(defeated.unit_id, board.units)
            self.assertEqual((walker.current_hp, walker.stat('defense')), (0.9922, 12))
            self.assertTrue(walker.has_status('木星禁离'))
            self.assertEqual((shield.current_hp, shield.total_shields()), (20, 0))
            for unit_id in (ally.unit_id, outsider.unit_id, shielded.unit_id):
                untouched = board.get_unit(unit_id)
                self.assertEqual(untouched.current_hp, 20)
                self.assertFalse(untouched.has_status('木星禁离'))
            self.assertEqual((actor.current_mana, skill.cooldown_remaining, skill.uses_this_battle), (0, 2, 1))
            with self.assertRaisesRegex(core.ActionError, '冷却'):
                board.perform_action(control)

            self.advance(board, walker)
            interior, exterior = core.Position(4, 8), core.Position(3, 8)
            reachable = board.reachable_positions(walker, max_distance=2)
            self.assertIn(interior, reachable)
            self.assertNotIn(exterior, reachable)
            with self.assertRaises(core.ActionError):
                board.perform_action(self.move(walker, exterior))
            self.assertEqual(walker.position, core.Position(4, 7))
            self.apply(board, self.move(walker, interior))
            self.assertTrue(walker.has_status('木星禁离'))
            self.advance(board, actor)
            self.assertFalse(walker.has_status('木星禁离'))
            self.assertEqual(skill.cooldown_remaining, 1)
            with self.assertRaisesRegex(core.ActionError, '冷却'):
                board.perform_action(control)
            self.advance(board, walker)
            self.apply(board, self.move(walker, exterior))
            self.assertEqual(walker.position, exterior)
            self.advance(board, actor)
            self.assertEqual(skill.cooldown_remaining, 0)
            mana_before = actor.current_mana
            self.apply(board, control)
            self.assertEqual((actor.current_mana, skill.uses_this_battle, shield.current_hp), (mana_before, 2, 19))
            return dict(walker_hp=walker.current_hp, eliminated=defeated.unit_id, shield_remaining=0,
                        outside_hp=20, ally_hp=20, freed_at=walker.position.to_dict(),
                        next_own_cooldowns=[1, 0], recast_shield_target_hp=shield.current_hp)

        self.save_board(battle, lev, '两名无盾敌军与列夫同场，一名可击破；同场另有盾敌和友军，场外有敌军')
        manual = play(battle, control)
        packed = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        standard = CatChoiceAudit.restore(packed)
        observations = []
        with prediction_observer(observations.append):
            chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        candidates = [row for event in observations for row in event['candidates'] if row['actor'] == lev.unit_id]
        record = dict(manual=control, manual_result=manual, standard_choice=chosen,
                      scores=[item for row in candidates for item in row['actions']])
        if chosen.get('skill_code') != 'jupiter':
            self.apply(standard, chosen)
            record['alternative_result'] = dict(target_defeated=defeated.unit_id not in standard.units,
                walker_hp=standard.get_unit(survivor.unit_id).current_hp,
                shield_remaining=standard.get_unit(shielded.unit_id).total_shields())
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), 'jupiter')
        result = play(standard, chosen)
        self.assertEqual(result, manual)
        atomic_json(Path('outcome.json'), record | dict(standard_result=result))

    def jupiter_chain_entrant_is_not_a_recipient(self):
        lev = create_hero('excel_r157', 1)
        defender = create_hero('elite_soldier', 2)
        hisoka = create_hero('excel_r156', 2)
        battle = self.make_board([(lev, 7, 6), (defender, 8, 7), (hisoka, 10, 7)], (lev, hisoka, defender))
        for enemy in (defender, hisoka):
            enemy.max_health = enemy.current_hp = 20
        field = self.use_dance(battle, lev, 4, 5)
        destination = core.Position(9, 7)
        self.assertFalse(field.contains(battle, hisoka))
        self.assertIn(destination, field.cells)
        battle.perform_action(dict(type='skill', unit_id=lev.unit_id, skill_code='jupiter'))
        pending = battle.pending_chain
        self.assertIsNotNone(pending)
        declared = list(pending.queued_action.target_unit_ids)
        self.assertIn(defender.unit_id, declared)
        self.assertNotIn(hisoka.unit_id, declared)
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != hisoka.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.apply(battle, dict(type='chain_react', unit_id=hisoka.unit_id,
                                action_code='hisoka_reactive_move', **destination.to_dict()))
        record = dict(declared=declared, entrant=hisoka.unit_id, entrant_position=hisoka.position.to_dict(),
                      entrant_hp=hisoka.current_hp, entrant_bound=hisoka.has_status('木星禁离'),
                      declared_hp=defender.current_hp, declared_bound=defender.has_status('木星禁离'))
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(hisoka.position, destination)
        self.assertEqual(defender.current_hp, 19)
        self.assertTrue(record['declared_bound'])
        self.assertEqual(hisoka.current_hp, 20)
        self.assertFalse(record['entrant_bound'])

    def prelude_clips_one_selected_field_and_recasts(self):
        lev, enemy = create_hero('excel_r157', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(lev, 4, 6), (enemy, 12, 6)], (lev, enemy))
        lev.current_mana = 2
        first = self.use_dance(battle, lev, 1, 4)
        second = self.use_dance(battle, lev, 4, 5)
        prelude = lev.get_skill('prelude')
        options = prelude.preview(battle, lev)['selection']['options']
        self.assertEqual({option['code'] for option in options}, {first.component_id, second.component_id})
        cast = dict(type='skill', unit_id=lev.unit_id, skill_code=prelude.code, option_code=first.component_id)
        self.apply(battle, cast)
        clipped = {cell for cell in self.rectangle(-1, 2, 10) if battle.in_bounds(cell)}
        self.assertEqual((len(clipped), first.cells, first.owner_turns_left), (90, clipped, 5))
        self.assertEqual((second.cells, second.owner_turns_left), (self.rectangle(4, 5, 6), 3))
        self.advance(battle, lev)
        with self.assertRaisesRegex(core.ActionError, '冷却'):
            battle.perform_action(cast)
        self.advance(battle, lev)
        self.assertEqual((first.owner_turns_left, second.owner_turns_left), (3, 1))
        self.apply(battle, cast)
        self.assertEqual((first.owner_turns_left, second.owner_turns_left, prelude.uses_this_battle), (5, 1, 2))
