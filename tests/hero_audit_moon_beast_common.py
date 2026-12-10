"""R069 own Machine Gun and Ion Shield formal declarations."""

from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import reaction_probe_active
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MoonBeastCommonAudit(MirrorCommonAudit):
    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def cells(*positions):
        return [dict(x=x, y=y) for x, y in positions]

    def standard_machine_gun_uses_three_real_targets_after_the_legal_top_four(self):
        owner = create_hero('excel_r069', 1)
        foes = [create_hero('elite_soldier', 2) for _ in range(7)]
        friend = create_hero('elite_soldier', 1)
        positions = [(7, 6), (8, 6), (9, 6), (6, 7), (10, 7), (8, 9), (6, 9)]
        board = self.make_board([(owner, 8, 7), (friend, 7, 8),
                                 *((unit, x, y) for unit, (x, y) in zip(foes, positions))],
                                (owner, *foes))
        for unit in (*foes, friend):
            unit.max_health = unit.current_hp = 12
            unit.base_stats.defense = 3
        for unit in foes[:3]:
            unit.current_hp = 0.25
        foes[3].shields = friend.shields = 1
        foes[4].base_stats.defense = 8
        safe = self.skill(owner, 'machine_gun', cells=self.cells(*positions[:3]))
        intended = {unit.unit_id for unit in foes[:3]}
        self.assertEqual(owner.current_mana, 0)
        self.assertTrue(owner.get_skill('moon_pulse').can_use(board, owner)[0])
        self.assertTrue(owner.get_skill('moon_flash').can_use(board, owner)[0])
        self.save_board(board, owner, '30单位、零魔，近身横线真实击破三敌并避友；脉冲和闪光弹也仍可用。')

        self.play(board, safe)
        self.assertTrue(intended.isdisjoint(board.units))
        self.assertEqual((owner.current_mana, owner.get_skill('machine_gun').uses_this_turn, friend.current_hp,
                          friend.total_shields()), (0, 1, 12, 1))
        with self.assertRaises(core.ActionError):
            board.perform_action(safe)

        check = self.restore()
        source = check.get_unit(owner.unit_id)
        action = next(entry for entry in check.action_snapshot_for(source)['actions']
                      if entry.get('code') == 'machine_gun')
        generated = ai.skill_payloads_for_action(check, source, action)
        legal = [payload for payload in generated if ai.payload_is_legal(check, payload)]
        self.assertGreater(len(legal), 4)
        canon = lambda payload: frozenset((point['x'], point['y']) for point in payload['cells'])
        legal_checks, scores = [], []
        actual_legal, actual_score = ai.payload_is_legal, ai.score_skill_payload

        def observe_legal(world, payload):
            if payload.get('skill_code') == 'machine_gun':
                legal_checks.append(canon(payload))
            return actual_legal(world, payload)

        def observe_score(world, actor, item, payload, profile, *, instant_only):
            value = actual_score(world, actor, item, payload, profile, instant_only=instant_only)
            if payload.get('skill_code') == 'machine_gun':
                scores.append(dict(payload=payload, score=value))
            return value

        with patch.object(ai, 'payload_is_legal', side_effect=observe_legal), \
                patch.object(ai, 'score_skill_payload', side_effect=observe_score):
            choices = ai.build_skill_candidates(check, source, action, ai.difficulty_profile('standard'), instant_only=False)

        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        result = dict(manual=safe, manual_defeated=sorted(intended), generated=len(generated), legal=len(legal),
                      verified_legal_checks=len(legal_checks), exact_scores=scores, standard=chosen)
        atomic_json(Path('outcome.json'), result)
        self.assertCountEqual(legal_checks, [canon(payload) for payload in generated])
        self.assertEqual(len(scores), 4)
        self.assertTrue({canon(item['payload']) for item in scores} <= {canon(payload) for payload in legal})
        self.assertEqual(canon(scores[0]['payload']), canon(safe))
        self.assertEqual(canon(max(choices, key=lambda entry: entry.score).payload), canon(safe))
        self.assertEqual(chosen.get('skill_code'), 'machine_gun')
        self.assertCountEqual(standard.build_queued_action(chosen).target_unit_ids, intended)
        self.play(standard, chosen)
        self.assertTrue(intended.isdisjoint(standard.units))
        self.assertEqual((standard.get_unit(owner.unit_id).current_mana, standard.get_unit(friend.unit_id).current_hp,
                          standard.get_unit(friend.unit_id).total_shields()), (0, 12, 1))
        atomic_json(Path('outcome.json'), result | {'standard_defeated': sorted(intended), 'friend_hp': 12})

    def machine_gun_clips_its_line_and_resolves_friends_hidden_and_mounted_targets(self):
        owner, hidden, mount, rider, friend, edge = (create_hero(code, side) for code, side in (
            ('excel_r069', 1), ('dark_human', 2), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 1), ('elite_soldier', 2)))
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        mount.is_mount = True
        mount.mount_owner_id = rider.unit_id
        board = self.make_board([(owner, 1, 5), (hidden, 1, 6), (mount, 2, 5),
                                 (rider, 3, 5), (friend, 4, 5), (edge, 0, 5)], (hidden, owner, edge))
        board.set_mounted_state(rider, mount)
        self.assertIs(board.effect_recipient(rider), mount)
        for unit in (hidden, mount, rider, friend, edge):
            unit.max_health = unit.current_hp = 12
            unit.base_stats.defense = 4
        self.play(board, self.skill(hidden, 'stealth'))
        self.advance(board, owner)
        self.assertTrue(hidden.is_stealthed())
        self.assertEqual(owner.stat('attack'), 4)
        skill = owner.get_skill('machine_gun')
        preview = skill.preview(board, owner)
        shown = preview['target_unit_ids']
        self.assertEqual(shown.count(mount.unit_id), 1)
        self.assertNotIn(rider.unit_id, shown)
        self.assertNotIn(hidden.unit_id, shown)
        gun = self.skill(owner, skill.code)
        for bad in (self.cells((1, 6)), self.cells((2, 5), (4, 5), (5, 5)), self.cells((4, 5), (5, 5), (6, 5))):
            with self.assertRaises(core.ActionError):
                board.perform_action(gun | {'cells': bad})
            self.assertEqual((owner.current_mana, skill.uses_this_turn, mount.current_hp), (0, 0, 12))

        line = gun | {'cells': self.cells((2, 5), (3, 5), (4, 5))}
        self.assertCountEqual(board.build_queued_action(line).target_unit_ids, [mount.unit_id, friend.unit_id])
        receipts = []
        resolve = board.resolve_damage

        def capture(ctx):
            actual = resolve(ctx)
            if not reaction_probe_active() and actual.target in (mount, friend):
                receipts.append(actual)
            return actual

        with patch.object(board, 'resolve_damage', side_effect=capture):
            self.play(board, line)
        impacts = receipts
        self.assertCountEqual([receipt.target.unit_id for receipt in impacts], [mount.unit_id, friend.unit_id])
        mounted_hit = next(receipt for receipt in impacts if receipt.target is mount)
        friendly_hit = next(receipt for receipt in impacts if receipt.target is friend)
        self.assertEqual((mounted_hit.attack_power, mounted_hit.area_cell_hits, mounted_hit.is_skill), (5, 2, True))
        self.assertEqual((friendly_hit.attack_power, friendly_hit.area_cell_hits), (4, 1))
        self.assertNotIn('attack', mounted_hit.tags)
        self.assertEqual((mount.current_hp, rider.current_hp, friend.current_hp), (11, 12, 11.5))
        with self.assertRaises(core.ActionError):
            board.perform_action(gun | {'cells': self.cells((0, 5))})
        self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 1))
        self.advance(board, owner)

        edge_hp = edge.current_hp
        self.play(board, gun | {'cells': self.cells((0, 5))})
        self.assertLess(edge.current_hp, edge_hp)
        self.assertEqual((owner.current_mana, skill.uses_this_turn, skill.uses_this_battle), (0, 1, 2))
        self.advance(board, owner)
        hidden_hp = hidden.current_hp
        self.play(board, gun | {'cells': self.cells((1, 6), (1, 7), (1, 8))})
        self.assertLess(hidden.current_hp, hidden_hp)
        self.assertTrue(hidden.is_stealthed())
        atomic_json(Path('outcome.json'), dict(mount_hits=mounted_hit.area_cell_hits, mount_hp=mount.current_hp,
                    rider_hp=rider.current_hp, friend_hp=friend.current_hp, hidden_hp=hidden.current_hp,
                    edge_hp=edge.current_hp, mana=owner.current_mana, shots=skill.uses_this_battle))

    def standard_ion_shield_saves_two_targets_at_zero_mana_and_reopens_next_hostile_turn(self):
        owner, friend, extra, first, second = (create_hero(code, side) for code, side in (
            ('excel_r069', 1), ('elite_soldier', 1), ('excel_r165', 1), ('excel_r043', 2), ('bard', 2)))
        board = self.make_board([(owner, 5, 5), (friend, 6, 5), (extra, 5, 8),
                                 (first, 4, 5), (second, 5, 4)], (first, second, owner, extra, friend))
        owner.current_hp = friend.current_hp = 0.25
        first.current_mana, extra.current_mana, second.current_mana = 1.5, 0, 0
        first.base_stats.attack = second.base_stats.attack = 10
        incoming = self.skill(first, 'pierce', cells=self.cells((5, 5), (6, 5)))
        response = dict(type='chain_react', unit_id=owner.unit_id, action_code='ion_shield',
                        target_unit_ids=[owner.unit_id, friend.unit_id])
        self.assertEqual(owner.current_mana, 0)
        board.perform_action(incoming)
        window = board.pending_chain
        self.assertEqual(window.current_unit_id(), owner.unit_id)
        self.assertCountEqual(window.queued_action.target_unit_ids, [owner.unit_id, friend.unit_id])
        self.assertEqual(owner.get_skill('ion_shield').chain_speed, 2)
        with self.assertRaises(core.ActionError):
            board.perform_action(response | {'target_unit_ids': [owner.unit_id, extra.unit_id]})
        self.assertIs(board.pending_chain, window)
        self.assertEqual(owner.get_skill('ion_shield').uses_this_battle, 0)
        self.save_board(board, owner, '30单位零魔真实敌方穿刺，攻击范围内两名残血友军必须同时被保护。')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(owner.unit_id, skipped.units)
        self.assertNotIn(friend.unit_id, skipped.units)

        def resolve(world, chosen):
            rat, ally, support, enemy, following = (world.get_unit(unit.unit_id)
                for unit in (owner, friend, extra, first, second))
            shield = rat.get_skill('ion_shield')
            self.assertIsNotNone(chosen)
            self.assertEqual(chosen['action_code'], 'ion_shield')
            self.assertCountEqual(chosen['target_unit_ids'], [rat.unit_id, ally.unit_id])
            self.play(world, chosen)
            self.assertEqual((rat.current_hp, ally.current_hp, rat.current_mana, rat.total_shields(),
                              ally.total_shields(), shield.uses_this_turn), (0.25, 0.25, 0, 0, 0, 1))
            follow = self.attack(enemy, rat)
            world.perform_action(follow)
            queued = world.pending_chain.queued_action
            single = response | {'target_unit_ids': [rat.unit_id]}
            self.play(world, single)
            self.assertEqual((rat.current_hp, rat.current_mana, shield.uses_this_turn), (0.25, 0, 2))
            self.assertFalse(shield.can_react_to(world, rat, queued)[0])

            self.advance(world, following)
            support.current_mana = 1
            world.perform_action(self.attack(following, rat))
            self.assertTrue(shield.can_react_to(world, rat, world.pending_chain.queued_action)[0])
            before_absorption = []
            original = core.Unit.consume_one_shield

            def observe(unit):
                if unit is rat:
                    before_absorption.append(unit.temporary_shields)
                return original(unit)

            during = world.turn_number
            with patch.object(core.Unit, 'consume_one_shield', observe):
                for _ in range(8):
                    if world.pending_chain is None:
                        break
                    reactor = world.pending_chain.current_unit_id()
                    if reactor == rat.unit_id:
                        world.perform_action(single)
                    elif reactor == support.unit_id:
                        world.perform_action(dict(type='chain_react', unit_id=support.unit_id,
                                                  action_code='light_wall', target_unit_ids=[rat.unit_id]))
                    else:
                        world.perform_action({'type': 'chain_skip'})
                self.settle(world)
            self.assertEqual(before_absorption, [2])
            self.assertEqual(world.turn_number, during)
            self.assertEqual((rat.current_hp, rat.current_mana, rat.total_shields(), shield.uses_this_turn,
                              shield.uses_this_battle, support.current_mana), (0.25, 0, 0, 1, 3, 0))
            return dict(owner_hp=rat.current_hp, friend_hp=ally.current_hp, mana=rat.current_mana,
                        uses=shield.uses_this_battle, shields_before=before_absorption, shields_after=rat.total_shields())

        manual = resolve(board, response)
        standard = self.restore()
        source = standard.get_unit(owner.unit_id)
        options = standard.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(standard, source, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=response, standard=chosen, manual_result=manual))
        self.assertEqual(resolve(standard, chosen), manual)
        self.assertEqual(len(standard.all_units()), 30)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=response, standard=chosen, result=manual,
                                              skip_loses_both=True))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(options), choice=chosen,
                    samples_wall_cpu_ms=[elapsed], verified_components=['ion_shield'],
                    selection='真实双目标致命穿刺的标准离子盾选择'))
