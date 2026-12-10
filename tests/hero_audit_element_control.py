"""Element Hunter's formal area control rules and full standard-AI choices."""

import random
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class EnterAfterElementEvasion(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('同一选区连锁换位对照')
        self.evader_id = evader.unit_id
        self.entrant_id = entrant.unit_id
        self.original_cell = evader.position

    def on_chain_reaction_resolved(self, battle, action, reaction):
        if (action.action_type != 'skill'
                or action.payload.get('skill_code') not in ('complete_burn', 'blizzard')
                or reaction.actor_id != self.evader_id
                or reaction.payload.get('action_code') != 'evasion'):
            return
        entrant = battle.get_unit(self.entrant_id)
        battle.move_unit(entrant, self.original_cell, via_skill=True, forced=True,
                         triggered_by_reaction=True, straight_only=True, max_distance=1)


class ElementControlAudit(MirrorCommonAudit):
    controls = (('complete_burn', '完全燃烧', 4), ('blizzard', '暴风雪', 3))

    @staticmethod
    def area(x, y, length):
        return [core.Position(i, j) for i in range(x, x + length) for j in range(y, y + length)]

    def cast(self, actor, code, cells):
        return self.skill(actor, code, cells=[cell.to_dict() for cell in cells])

    def small_board(self, pieces, turn_order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=13, height=13)
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, core.Position(x, y))
        board.configure_turn_order([unit.unit_id for unit in turn_order])
        board.start_battle()
        return board

    @staticmethod
    def living_ids(board, units):
        return [unit.unit_id for unit in units if unit.unit_id in board.units]

    def standard_burn_reaches_two_enemies_when_blizzard_reaches_one(self):
        actor = create_hero('element_hunter', 1)
        enemies = [create_hero('elite_soldier', 2) for _ in range(2)]
        guarded = create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (enemies[0], 9, 5), (enemies[1], 9, 8),
                                 (guarded, 9, 6)], (actor, *enemies))
        guarded.current_mana, guarded.shields = 0, 2
        for enemy in enemies:
            enemy.current_hp, enemy.current_mana = 0.25, 0
        burn = self.cast(actor, 'complete_burn', self.area(7, 5, 4))
        blizzard = self.cast(actor, 'blizzard', self.area(7, 5, 3))
        self.assertTrue({enemy.unit_id for enemy in enemies}.isdisjoint(board.basic_attack_target_ids_for_payload(actor)))
        self.save_board(board, actor, '远端两敌间隔三格。4×4完全燃烧可以击破两敌，3×3暴风雪只能击破一人')

        smaller = self.restore()
        self.play(smaller, blizzard)
        smaller_survivors = self.living_ids(smaller, enemies)
        self.assertEqual(smaller_survivors, [enemies[1].unit_id])
        self.play(board, burn)
        self.assertEqual(self.living_ids(board, enemies), [])

        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(manual=burn, smaller=blizzard, smaller_survivors=smaller_survivors, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), 'complete_burn')
        present = len(standard.all_units())
        started_wall, started_cpu = perf_counter(), process_time()
        self.play(standard, chosen)
        elapsed = [(perf_counter() - started_wall) * 1000, (process_time() - started_cpu) * 1000]
        self.assertEqual(self.living_ids(standard, enemies), [])
        guard = standard.get_unit(guarded.unit_id)
        self.assertEqual((guard.current_hp, guard.total_shields()), (guarded.max_health, 1))
        self.assertTrue(guard.has_status('完全燃烧'))
        self.assertEqual(standard.get_unit(actor.unit_id).get_skill('complete_burn').uses_this_battle, 1)
        record['standard_result'] = dict(survivors=self.living_ids(standard, enemies),
                                         shielded_target_hp=guard.current_hp, shields=guard.total_shields(),
                                         burning=bool(guard.has_status('完全燃烧')))
        atomic_json(Path('outcome.json'), record)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=present, action=chosen,
                    seed=self.audit_spec['seed'], verified_components=['ElementalEffectTrait'],
                    selection='30单位正式燃烧扣一层普通盾并施加非伤害扣魔状态',
                    samples_wall_cpu_ms=[elapsed]))

    def standard_blizzard_hits_two_enemies_without_burning_an_ally(self):
        actor = create_hero('element_hunter', 1)
        enemies = [create_hero('elite_soldier', 2) for _ in range(2)]
        allies = [create_hero('elite_soldier', 1) for _ in range(2)]
        board = self.make_board([(actor, 5, 5), (enemies[0], 7, 4), (enemies[1], 9, 6),
                                 (allies[0], 6, 5), (allies[1], 10, 5)], (actor, *enemies))
        for unit in [*enemies, *allies]:
            unit.current_hp, unit.current_mana = 0.25, 0
        blizzard = self.cast(actor, 'blizzard', self.area(7, 4, 3))
        burn = self.cast(actor, 'complete_burn', self.area(6, 4, 4))
        self.save_board(board, actor, '两敌均在唯一无友伤的3×3。4×4同时击破两敌时必包括左或右的友军')

        surrounded = self.restore()
        self.play(surrounded, burn)
        self.assertEqual(self.living_ids(surrounded, enemies), [])
        self.assertEqual(self.living_ids(surrounded, allies), [allies[1].unit_id])
        self.play(board, blizzard)
        self.assertEqual(self.living_ids(board, enemies), [])
        self.assertEqual(self.living_ids(board, allies), [unit.unit_id for unit in allies])

        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(manual=blizzard, larger=burn, larger_ally_survivors=self.living_ids(surrounded, allies),
                      standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), 'blizzard')
        self.play(standard, chosen)
        self.assertEqual(self.living_ids(standard, enemies), [])
        self.assertEqual([standard.get_unit(unit.unit_id).current_hp for unit in allies], [0.25, 0.25])

    def combines_shield_piercing_control_with_frozen_recipients(self):
        observed = []
        for code, name, size in self.controls:
            with self.subTest(skill=code):
                actor, evader, entrant, guarded, immune, ally = (create_hero(hero, side) for hero, side in (
                    ('element_hunter', 1), ('excel_r168', 2), ('elite_soldier', 2),
                    ('elite_soldier', 2), ('excel_r168', 2), ('elite_soldier', 1),
                ))
                board = self.small_board([(actor, 5, 5), (evader, 8, 5), (entrant, 7, 4),
                                          (guarded, 9, 6), (immune, 9, 7), (ally, 7, 7)],
                                         (actor, evader))
                actor.traits.append(EnterAfterElementEvasion(evader, entrant).bind(actor))
                for unit in (evader, entrant, guarded, immune, ally):
                    unit.max_health = unit.current_hp = 2
                    unit.current_mana = 0
                evader.current_mana = immune.current_mana = 0.5
                guarded.shields = immune.shields = 2
                immune.magic_immunity = True
                action = self.cast(actor, code, self.area(7, 5, size))
                board.perform_action(action)
                window = board.pending_chain
                self.assertIsNotNone(window)
                original_ids = [unit.unit_id for unit in (evader, guarded, immune, ally)]
                self.assertCountEqual(window.queued_action.target_unit_ids, original_ids)
                self.assertIn('evasion', {item.action_code for item in window.options_by_unit[evader.unit_id]})
                self.assertNotIn(immune.unit_id, window.options_by_unit)
                self.assertEqual(window.current_unit_id(), evader.unit_id)
                self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=8, y=4))
                record = dict(skill=code, action=action, original=original_ids,
                              received={key: dict(hp=unit.current_hp, shields=unit.total_shields(),
                                                  condition=bool(unit.has_status(name)), position=unit.position.to_dict())
                                        for key, unit in [('evader', evader), ('late_entrant', entrant), ('ordinary_shield', guarded),
                                                          ('immune', immune), ('friendly', ally)]})
                observed.append(record)
                atomic_json(Path('outcome.json'), dict(replays=observed))
                self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (core.Position(8, 4), 2, 0))
                self.assertFalse(evader.has_status(name))
                self.assertEqual((entrant.position, entrant.current_hp), (core.Position(8, 5), 2))
                self.assertFalse(entrant.has_status(name))
                self.assertEqual((guarded.current_hp, guarded.total_shields()), (2, 1))
                self.assertTrue(guarded.has_status(name))
                self.assertEqual((immune.current_hp, immune.total_shields(), immune.current_mana), (2, 2, 0.5))
                self.assertFalse(immune.has_status(name))
                self.assertLess(ally.current_hp, 2)
                self.assertTrue(ally.has_status(name))

    def resolves_damage_and_control_once_for_a_mounted_recipient(self):
        observed = []
        for code, name, size in self.controls:
            with self.subTest(skill=code):
                actor, rider = create_hero('element_hunter', 1), create_hero('excel_r177', 2)
                board = self.small_board([(actor, 5, 5), (rider, 8, 6)], (actor, rider))
                mount = board.mounted_unit_for(rider)
                self.assertIsNotNone(mount)
                mount.shields = rider.shields = 2
                mount_hp, rider_hp = mount.current_hp, rider.current_hp
                action = self.cast(actor, code, self.area(7, 5, size))
                declared = board.build_queued_action(action).target_unit_ids
                self.play(board, action)
                observed.append(dict(skill=code, targets=declared, rider_hp=rider.current_hp, mount_hp=mount.current_hp,
                                     rider_shields=rider.total_shields(), mount_shields=mount.total_shields(),
                                     rider_status=bool(rider.has_status(name)), mount_status=bool(mount.has_status(name))))
                atomic_json(Path('outcome.json'), dict(replays=observed))
                self.assertEqual(declared, [mount.unit_id])
                self.assertEqual((mount.current_hp, mount.total_shields()), (mount_hp, 1))
                self.assertTrue(mount.has_status(name))
                self.assertEqual((rider.current_hp, rider.total_shields()), (rider_hp, 2))
                self.assertFalse(rider.has_status(name))

    def refreshed_controls_do_not_stack_and_expire_on_their_own_turns(self):
        actor, fuel, walker = (create_hero(hero, side) for hero, side in (
            ('element_hunter', 1), ('elite_soldier', 2), ('excel_r054', 2),
        ))
        board = self.small_board([(actor, 5, 5), (fuel, 7, 4), (walker, 7, 7)], (actor, fuel, walker))
        fuel.base_stats.mana = fuel.current_mana = 8
        for unit in (fuel, walker):
            unit.max_health = unit.current_hp = 4
        burn = self.cast(actor, 'complete_burn', self.area(7, 1, 4))
        blizzard = self.cast(actor, 'blizzard', self.area(7, 7, 3))
        for action in (burn, blizzard):
            self.play(board, action)
            with self.assertRaises(core.ActionError):
                board.perform_action(action)
        self.assertEqual(fuel.get_status('完全燃烧').triggers_remaining, 5)
        self.assertEqual(walker.get_status('暴风雪').duration, 3)

        self.advance(board, fuel)
        self.assertEqual(fuel.current_mana, 7)
        self.advance(board, walker)
        move = dict(type='move', unit_id=walker.unit_id, x=8, y=7)
        self.assertTrue(walker.cannot_normal_move)
        with self.assertRaises(core.ActionError):
            board.perform_action(move)
        self.play(board, self.skill(walker, 'magus_blink', x=8, y=7))
        self.assertEqual(walker.position, core.Position(8, 7))
        self.advance(board, actor)
        self.assertEqual((fuel.get_status('完全燃烧').triggers_remaining, walker.get_status('暴风雪').duration), (4, 2))

        self.play(board, burn)
        self.play(board, blizzard)
        self.assertEqual(sum(status.name == '完全燃烧' for status in fuel.statuses), 1)
        self.assertEqual(sum(status.name == '暴风雪' for status in walker.statuses), 1)
        self.assertEqual((fuel.get_status('完全燃烧').triggers_remaining, walker.get_status('暴风雪').duration), (5, 3))
        timeline = []
        for turn in range(1, 7):
            self.advance(board, fuel)
            mana = 7 - min(turn, 5)
            self.assertEqual(fuel.current_mana, mana)
            self.assertEqual(bool(fuel.has_status('完全燃烧')), turn < 5)
            self.advance(board, walker)
            self.assertEqual(fuel.current_mana, mana)
            self.assertEqual(walker.cannot_normal_move, turn <= 3)
            if turn == 4:
                self.play(board, dict(type='move', unit_id=walker.unit_id, x=8, y=8))
                self.assertEqual(walker.position, core.Position(8, 8))
            self.advance(board, actor)
            self.assertEqual(fuel.current_mana, mana)
            timeline.append(dict(turn=turn, mana=mana, locked_next_turn=walker.cannot_normal_move,
                                 walker=walker.position.to_dict()))
        atomic_json(Path('outcome.json'), dict(recasts=[burn, blizzard], timeline=timeline))

    def identical_effects_from_two_casters_do_not_stack(self):
        records = []
        for code, length, condition in (('complete_burn', 4, '完全燃烧'), ('blizzard', 3, '暴风雪'),
                                        ('plant_growth', 5, '植物生长')):
            first, second, target = (create_hero(kind, side) for kind, side in
                                     (('element_hunter', 1), ('element_hunter', 1), ('elite_soldier', 2)))
            board = self.small_board([(first, 5, 5), (second, 5, 6), (target, 7, 5)], (first, second, target))
            target.max_health = target.current_hp = 8
            target.base_stats.mana, target.current_mana, target.base_stats.speed = 5, 4, 2
            area = self.area(7, 5, length)
            casts = [self.cast(caster, code, area) for caster in (first, second)]
            self.play(board, casts[0])
            self.advance(board, second)
            self.play(board, casts[1])
            self.assertEqual([caster.get_skill(code).uses_this_battle for caster in (first, second)], [1, 1])
            before = target.current_mana
            self.advance(board, target)
            if code == 'plant_growth':
                fields = [effect for effect in board.field_effects if effect.name == condition]
                self.assertEqual({effect.owner_unit_id for effect in fields}, {first.unit_id, second.unit_id})
                self.play(board, dict(type='move', unit_id=target.unit_id, x=8, y=5))
                self.assertEqual((target.position, target.normal_move_actions_used), (core.Position(8, 5), 1))
                observed = dict(fields=len(fields), movement=target.position.to_dict())
            else:
                active = [status for status in target.statuses if status.name == condition]
                self.assertEqual(len(active), 1)
                if code == 'complete_burn':
                    self.assertEqual(target.current_mana, before - 1)
                else:
                    self.assertTrue(target.cannot_normal_move)
                observed = dict(statuses=len(active), mana_lost=before - target.current_mana)
            records.append(dict(casts=casts, **observed))
        atomic_json(Path('outcome.json'), dict(replays=records))

    controls = (('complete_burn', '完全燃烧', 4), ('blizzard', '暴风雪', 3))
