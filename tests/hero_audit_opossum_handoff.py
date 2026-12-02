"""R186 real handoff timing, occupancy, and signed follow-up."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_spear_left_traits import SpearLeftTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class OpossumHandoffAudit(SpearLeftTraitsAudit):
    smile = 'opossum_smile'
    boost = '负鼠接力'

    def open_smile_prompt(self, board):
        while board.pending_damage_choice is None and board.pending_chain is not None:
            board.perform_action(dict(type='chain_skip'))
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        return prompt

    def smile_now(self, board, owner, *, explode):
        board.perform_action(self.skill(owner, self.smile))
        prompt = self.open_smile_prompt(board)
        self.assertEqual(prompt['choice_context']['opossum_smile_step'], 'explode')
        board.perform_action(self.choice(owner, 'use' if explode else 'decline'))

    def arrive(self, board, actor):
        for _ in range(12):
            if board.current_turn_unit() is actor:
                return
            self.play(board, dict(type='end_turn'))
        self.fail('实际行动顺位没有回到接位者')

    def handoff_selects_only_survivors_after_the_real_blast(self):
        actor, doomed, survivor, ship, enemy = (create_hero(code, side) for code, side in (
            ('excel_r186', 1), ('bard', 1), ('bard', 1), ('excel_r185', 1), ('bard', 2)))
        origin = core.Position(5, 5)
        board = self.make_board([(actor, 5, 5), (doomed, 6, 4), (survivor, 11, 5), (ship, 11, 8), (enemy, 5, 6)],
                                (actor, enemy, survivor, ship))
        doomed.current_hp, doomed.current_mana, doomed.base_stats.defense = 0.25, 0, 2
        enemy.current_hp = enemy.max_health = 4
        enemy.current_mana, enemy.base_stats.defense = 1, 2
        self.assertTrue(board.can_place_unit(survivor, origin, ignore=actor, mover=survivor))
        self.assertFalse(board.can_place_unit(ship, origin, ignore=actor, mover=ship))
        self.smile_now(board, actor, explode=True)
        opened_early = board.pending_damage_choice is not None
        if opened_early:
            prompt = board.pending_damage_choice
        else:
            self.assertIsNotNone(board.pending_chain)
            self.assertEqual(board.pending_chain.queued_action.payload.get('effect_code'), 'opossum_smile_effect')
            prompt = self.open_smile_prompt(board)
        self.assertEqual(prompt['choice_context']['opossum_smile_step'], 'handoff')
        available = set(prompt['options'])
        self.assertIn(survivor.unit_id, available)
        for illegal in (enemy, ship):
            self.assertNotIn(illegal.unit_id, available)
            with self.assertRaises(core.ActionError):
                board.perform_action(self.choice(actor, illegal.unit_id))
        self.play(board, self.choice(actor, survivor.unit_id))
        record = dict(handoff_opened_before_blast=opened_early, offered=sorted(available),
                      doomed=doomed.unit_id, doomed_destroyed=doomed.unit_id not in board.units,
                      blocked_ship=ship.unit_id, surviving_enemy_hp=enemy.current_hp,
                      receiver=survivor.unit_id, landing=survivor.position.to_dict(),
                      resource_granted=survivor.has_status(self.boost))
        atomic_json(Path('outcome.json'), record)
        self.assertNotIn(doomed.unit_id, board.units)
        self.assertEqual((survivor.position, survivor.has_status(self.boost), enemy.current_hp), (origin, True, 3))
        self.assertFalse(opened_early)
        self.assertNotIn(doomed.unit_id, available)

    def readied_ally_uses_one_free_attack_skill_then_keeps_both_paid_uses(self):
        actor, receiver, fallback = (create_hero(code, 1) for code in ('excel_r186', 'excel_r178', 'bard'))
        near, far, south, farther = (create_hero('bard', 2) for _ in range(4))
        pieces = [(actor, 5, 5), (receiver, 12, 5), (fallback, 12, 8), (near, 6, 5), (far, 7, 5),
                  (south, 5, 6), (farther, 5, 7)]
        pieces += [(create_hero('elite_soldier', 2), 1 + i % 13, 13 + i // 13)
                   for i in range(30 - len(pieces))]
        board = self.make_board(pieces, (actor, near, receiver, fallback, far))
        actual_units = len(board.all_units())
        self.assertEqual(actual_units, 30)
        origin = actor.position
        receiver.current_mana, receiver.cannot_move = 0, True
        receiver.get_skill('zanci_ambush').cooldown_remaining = 2
        receiver.get_skill('zanci_time_stop').uses_this_battle = 1
        for target in (near, far, south, farther):
            target.current_mana, target.base_stats.defense = 0, 3
            target.current_hp = 0.75 if target in (near, far) else 4
            target.max_health = 4
        east = self.skill(receiver, 'pierce', cells=[dict(x=x, y=5) for x in (6, 7)])
        south_line = self.skill(receiver, 'pierce', cells=[dict(x=5, y=y) for y in (6, 7)])
        self.smile_now(board, actor, explode=False)
        prompt = self.open_smile_prompt(board)
        self.assertEqual(prompt['choice_context']['opossum_smile_step'], 'handoff')
        self.assertCountEqual(prompt['options'], [receiver.unit_id, fallback.unit_id])
        self.save_board(board, actor, '30单位，已决定不引爆。可真接位的两名友军中，斩次到位后才有穿刺双杀和另两次正常额度')

        free_trigger_samples = []

        def deliver(world, choice, *, free_ai=False):
            self.play(world, choice)
            pilot, next_enemy, spare, first, second = (world.get_unit(unit.unit_id)
                                                       for unit in (receiver, near, fallback, south, farther))
            self.assertNotIn(actor.unit_id, world.units)
            self.assertEqual((pilot.position, pilot.current_mana, pilot.has_status(self.boost), spare.has_status(self.boost)),
                             (origin, 0, True, False))
            self.assertIs(world.current_turn_unit(), next_enemy)
            with self.assertRaises(core.ActionError):
                world.perform_action(east)
            self.assertTrue(pilot.has_status(self.boost))
            self.arrive(world, pilot)
            skill = pilot.get_skill('pierce')
            selected = self.standard_turn(world, pilot)[0] if free_ai else east
            self.assertEqual((selected.get('unit_id'), selected.get('skill_code')), (pilot.unit_id, 'pierce'))
            self.assertCountEqual(world.build_queued_action(selected).target_unit_ids, [near.unit_id, far.unit_id])
            if free_ai:
                wall, cpu = perf_counter(), process_time()
                self.play(world, selected)
                free_trigger_samples.append([(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000])
            else:
                self.play(world, selected)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (near, far)))
            self.assertEqual((pilot.current_mana, skill.uses_this_turn, pilot.has_status(self.boost)), (0, 0, False))
            pilot.current_mana = 3
            self.play(world, south_line)
            self.assertEqual((pilot.current_mana, skill.uses_this_turn, first.current_hp, second.current_hp),
                             (1.5, 1, 3, 3))
            self.play(world, south_line)
            self.assertEqual((pilot.current_mana, skill.uses_this_turn, first.current_hp, second.current_hp),
                             (0, 2, 2, 2))
            pilot.current_mana = 1.5
            with self.assertRaises(core.ActionError):
                world.perform_action(south_line)
            self.assertEqual(pilot.current_mana, 1.5)
            return dict(skill=selected, casualties=[near.unit_id, far.unit_id], normal_uses=skill.uses_this_turn,
                        last_hp=[first.current_hp, second.current_hp])

        control = self.choice(actor, receiver.unit_id)
        expected = deliver(board, control)
        standard_board = self.restore()
        chosen = ai.choose_damage_choice_action(standard_board)
        atomic_json(Path('outcome.json'), dict(manual=control, manual_result=expected, standard_handoff=chosen))
        self.assertEqual(chosen.get('target_unit_id'), receiver.unit_id)
        actual = deliver(standard_board, chosen, free_ai=True)
        self.assertEqual((actual['casualties'], actual['normal_uses'], actual['last_hp']),
                         (expected['casualties'], expected['normal_uses'], expected['last_hp']))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=1, choice=actual['skill'],
                    verified_components=['OpossumFreeSkill'], samples_wall_cpu_ms=free_trigger_samples,
                    selection='完整标准的真实零魔穿刺触发接力，只消耗一次额外免费机会'))
        atomic_json(Path('outcome.json'), dict(manual=control, manual_result=expected, standard_handoff=chosen,
                                               standard_result=actual))
