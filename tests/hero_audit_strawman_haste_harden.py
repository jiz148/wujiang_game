"""R189 Haste and Harden from real tactical contrasts on signed boards."""

from pathlib import Path

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_strawman_receipts import StrawmanReceiptsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class StrawmanHasteHardenAudit(StrawmanReceiptsAudit):
    walk = staticmethod(JeraTravelAudit.walk)
    choose = staticmethod(JeraTravelAudit.standard_choice)

    def compare_buff(self, board, actor, label, command, settle, dry_control):
        self.save_board(board, actor, label)
        dry = dry_control(self.restore())
        manual = settle(board, command, automatic=False)
        restored = self.restore()
        selected, sample, count = self.choose(restored, restored.get_unit(actor.unit_id))
        outcome = dict(manual=command, manual_result=manual, standard_choice=selected, control=dry)
        atomic_json(Path('outcome.json'), outcome)
        self.assertIsNotNone(selected)
        actual = settle(restored, selected, automatic=True)
        self.assertEqual(actual, manual)
        self.assertGreater(count, 0)
        atomic_json(Path('outcome.json'), outcome | dict(standard_result=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=count, choice=selected, samples_wall_cpu_ms=[sample],
                    verified_components=[command['skill_code']], selection=label))

    def standard_haste_walks_around_blocked_leap_landings_and_finishes(self):
        actor, target = create_hero('excel_r189', 1), create_hero('bard', 2)
        origin, landing = core.Position(4, 5), core.Position(10, 5)
        board = self.make_board([(actor, origin.x, origin.y), (target, 13, 5)], (actor, target))
        for unit in board.all_units():
            unit.current_mana = 0
            if unit not in (actor, target):
                unit.cannot_attack = True
                if unit.player_id != actor.player_id:
                    unit.add_status(InvincibleUntilActionStatus(), source=unit)
        actor.current_mana = 1
        target.current_hp, target.base_stats.defense = 0.25, 1
        board.blocked_cells.update((origin.x + 3 * dx, origin.y + 3 * dy)
                                   for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)
        path = [core.Position(x, 6 if x == 7 else 5) for x in range(5, 11)]
        manual_move = self.walk(actor, landing, path=path)
        hit = self.attack(actor, target)
        haste = self.skill(actor, 'shensu')
        self.assertEqual((actor.normal_move_distance(), actor.targeting_range()), (4, 3))
        self.assertEqual(actor.get_skill('fly_leap').preview(board, actor)['cells'], [])
        for denied in (manual_move, hit, self.skill(actor, 'fly_leap', x=7, y=5)):
            with self.assertRaises(core.ActionError):
                board.perform_action(denied)
        self.assertEqual((actor.position, actor.current_mana, actor.normal_move_actions_used), (origin, 1, 0))

        def unused(world):
            source = world.get_unit(actor.unit_id)
            self.play(world, haste)
            self.assertEqual((source.position, source.current_mana, source.normal_move_distance()), (origin, 0, 7))
            self.advance(world, source)
            self.assertEqual((source.position, source.normal_move_distance(), source.get_skill('shensu').uses_this_turn),
                             (origin, 4, 0))
            self.assertIsNone(source.get_status('神速'))
            with self.assertRaises(core.ActionError):
                world.perform_action(haste)
            return dict(unused_expired=True, next_turn_insufficient_rejected=True)

        def settle(world, selected, *, automatic):
            source = world.get_unit(actor.unit_id)
            buff = source.get_skill('shensu')
            self.assertEqual(selected.get('skill_code'), buff.code)
            self.play(world, selected)
            self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used,
                              source.normal_move_distance(), buff.uses_this_turn), (origin, 0, 0, 7, 1))
            move = self.choose(world, source)[0] if automatic else manual_move
            self.assertEqual(move.get('type'), 'move')
            self.play(world, move)
            if automatic:
                atomic_json(Path('settlement.json'), dict(action=move,
                            effects=dict(steps=source.normal_move_steps_used,
                                         targets=world.basic_attack_target_ids_for_payload(source))))
            self.assertEqual((source.normal_move_actions_used, source.normal_move_distance()), (1, 4))
            self.assertGreater(source.normal_move_steps_used, 4)
            self.assertLessEqual(source.normal_move_steps_used, 7)
            self.assertIsNone(source.get_status('神速'))
            self.assertIn(target.unit_id, world.basic_attack_target_ids_for_payload(source))
            attack = self.choose(world, source)[0] if automatic else hit
            self.assertEqual((attack.get('type'), attack.get('target_unit_id')), ('attack', target.unit_id))
            self.play(world, attack)
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual(source.current_mana, 1)
            with self.assertRaises(core.ActionError):
                world.perform_action(haste)
            self.assertEqual((source.current_mana, buff.uses_this_turn), (1, 1))
            return dict(target_defeated=True, haste_consumed=True, mana_after_actual_hit=1,
                        accepted_move_cost=[5, 7])

        self.compare_buff(board, actor, '全部三格飞跃落点封死。神速可实走超过原速4的绕行路线，随后用范3击破。', haste,
                          settle, unused)

    def standard_harden_survives_three_attacker_slots_when_one_protection_cannot(self):
        actor = create_hero('excel_r189', 1)
        enemies = [create_hero('bard', 2) for _ in range(3)]
        positions = [(actor, 5, 5), (enemies[0], 5, 0), (enemies[1], 10, 5), (enemies[2], 5, 10)]
        board = self.make_board(positions, (actor, *enemies))
        actor.current_hp, actor.current_mana, actor.cannot_move = 0.5, 1, True
        for enemy in enemies:
            enemy.current_mana, enemy.base_stats.attack, enemy.base_stats.attack_range = 0, 3, 5
        harden = self.skill(actor, 'harden')
        protect = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')

        def incoming(world, index, respond=False):
            source = world.get_unit(actor.unit_id)
            attacker = world.get_unit(enemies[index].unit_id)
            if world.current_turn_unit() is not attacker:
                self.advance(world, attacker)
            world.perform_action(self.attack(attacker, source))
            if respond:
                self.assertIn('protection', {item['action_code']
                                             for item in world.reaction_snapshot_for(source)['actions']})
                self.play(world, protect)
            else:
                self.settle(world)
            return source.current_hp

        def without_buff(world):
            source = world.get_unit(actor.unit_id)
            hp = [incoming(world, index, respond=index == 0) for index in range(3)]
            self.assertEqual((hp, source.current_mana, source.get_skill('protection').uses_this_battle),
                             ([0.5, 0.25, 0], 0, 1))
            self.assertNotIn(actor.unit_id, world.units)
            return dict(remaining_hp=hp, used_one_protection=True, actor_defeated=True)

        def settle(world, selected, *, automatic):
            source = world.get_unit(actor.unit_id)
            self.assertEqual(selected.get('skill_code'), 'harden')
            self.play(world, selected)
            status = source.get_status('变硬')
            self.assertEqual((source.current_mana, source.stat('defense'), status.duration), (0, 5, 2))
            hp = [incoming(world, index) for index in range(3)]
            self.assertEqual(hp, [0.375, 0.25, 0.125])
            if world.current_turn_unit() is not source:
                self.advance(world, source)
            self.assertEqual((source.stat('defense'), status.duration), (5, 1))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(harden)
            self.assertEqual((source.stat('defense'), source.current_mana), (5, 1))
            self.advance(world, source)
            self.assertEqual((source.stat('defense'), source.has_status('变硬')), (4, False))
            self.play(world, harden)
            self.assertEqual((source.current_mana, source.stat('defense')), (0, 5))
            return dict(remaining_hp=hp, reissued_after_second_owner_start=True)

        self.compare_buff(board, actor, '三个相继敌方回合实际来袭。一魔保护只能挡一轮，先变硬则可撑过全部三次。', harden,
                          settle, without_buff)
