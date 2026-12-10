"""Formal R069 evidence for action reset, nearby rally, and the death attack."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MoonTraitAudit(MirrorCommonAudit):
    def board(self, pieces, order, *, thirty=False):
        seed = self.audit_spec['seed']
        random.seed(seed)
        world = core.Battle(width=16, height=16)
        world.chess_rng = random.Random(seed)
        world.record_live_visual_events = False
        for unit, x, y in pieces:
            world.add_unit(unit, core.Position(x, y))
        if thirty:
            for index in range(30 - len(pieces)):
                observer = create_hero('bard', 1 + index % 2)
                world.add_unit(observer, core.Position(1 + index % 13, 12 + index // 13))
            self.assertEqual(len(world.all_units()), 30)
        world.configure_turn_order([actor.unit_id for actor in order])
        world.start_battle()
        return world

    @staticmethod
    def attack(unit, target):
        return dict(type='attack', unit_id=unit.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def movement(unit, x, y):
        return dict(type='move', unit_id=unit.unit_id, x=x, y=y)

    @staticmethod
    def use_counts(unit):
        return dict(move_used=unit.move_used, normal_moves=unit.normal_move_actions_used,
                    movement_steps=unit.normal_move_steps_used, basic_attacks=unit.attacks_used,
                    active_skill_marker=unit.performed_active_skill,
                    skill_uses={key: unit.get_skill(key).uses_this_turn for key in ('machine_gun', 'moon_pulse')})

    def active_declaration_restores_spent_normal_actions_and_preserves_skill_use(self):
        actor, target = create_hero('excel_r069', 1), create_hero('dark_human', 2)
        world = self.board([(actor, 2, 3), (target, 6, 3)], (actor, target))
        target.max_health = target.current_hp = 8
        first_move = self.movement(actor, 3, 3)
        first_attack = self.attack(actor, target)
        gun = self.skill(actor, 'machine_gun', cells=[dict(x=3, y=y) for y in (0, 1, 2)])
        pulse = self.skill(actor, 'moon_pulse', direction=dict(dx=1, dy=0))

        self.play(world, first_move)
        self.play(world, first_attack)
        self.play(world, gun)
        self.assertTrue(actor.performed_active_skill)
        self.play(world, self.movement(actor, 4, 3))
        self.play(world, self.attack(actor, target))
        before = self.use_counts(actor)
        self.assertEqual(before, dict(move_used=True, normal_moves=1, movement_steps=1, basic_attacks=1,
                                      active_skill_marker=True, skill_uses=dict(machine_gun=1, moon_pulse=0)))
        with self.assertRaises(core.ActionError):
            world.perform_action(self.movement(actor, 5, 3))
        with self.assertRaises(core.ActionError):
            world.perform_action(self.attack(actor, target))

        before_hp = target.current_hp
        world.perform_action(pulse)
        chain = world.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.queued_action.payload['skill_code'], 'moon_pulse')
        self.assertEqual(chain.current_unit_id(), target.unit_id)
        self.assertEqual(target.current_hp, before_hp)
        at_declaration = self.use_counts(actor)
        self.settle(world)
        after = self.use_counts(actor)
        atomic_json(Path('outcome.json'), dict(before=before, at_declaration=at_declaration, after=after,
                    target_hp_before=before_hp, target_hp_after=target.current_hp, source_mana=actor.current_mana))
        expected = dict(move_used=False, normal_moves=0, movement_steps=0, basic_attacks=0,
                        active_skill_marker=True, skill_uses=dict(machine_gun=1, moon_pulse=1))
        self.assertEqual(at_declaration, expected)
        self.assertEqual(after, expected)
        self.assertLess(target.current_hp, before_hp)
        self.assertEqual(actor.current_mana, 0)
        for action in (gun, pulse):
            with self.assertRaises(core.ActionError):
                world.perform_action(action)
        moved = self.movement(actor, 5, 3)
        self.play(world, moved)
        post_pulse_hp = target.current_hp
        self.play(world, self.attack(actor, target))
        self.assertEqual(actor.position, core.Position(5, 3))
        self.assertEqual((actor.normal_move_actions_used, actor.attacks_used), (1, 1))
        self.assertLess(target.current_hp, post_pulse_hp)
        atomic_json(Path('outcome.json'), dict(before=before, at_declaration=at_declaration, after=after,
                    target_hp_before=before_hp, target_hp_after_pulse=post_pulse_hp, target_hp_after=target.current_hp,
                    source_mana=actor.current_mana, second_move=moved, after_restored_actions=self.use_counts(actor)))

    def only_adjacent_enemy_skills_stack_and_expire_after_next_owner_turn(self):
        actor = create_hero('excel_r069', 1)
        near, far, ally = (create_hero('elite_soldier', side) for side in (2, 2, 1))
        pieces = [(actor, 4, 4), (near, 5, 5), (ally, 4, 5), (far, 6, 4)]
        world = self.board(pieces, (actor, near, ally, far))
        near.max_health = near.current_hp = 4
        near.base_stats.defense = 4
        base = actor.stat('attack')
        frames = []

        def record(label, expected):
            actual = actor.stat('attack')
            frames.append(dict(label=label, attack=actual, turn=world.turn_number,
                               owner=world.current_turn_unit().unit_id))
            atomic_json(Path('outcome.json'), dict(actor=actor.unit_id, near=near.unit_id, ally=ally.unit_id, far=far.unit_id,
                        base_attack=base, frames=frames))
            self.assertEqual(actual, expected)

        world.perform_action(dict(type='end_turn'))
        self.assertIs(world.current_turn_unit(), near)
        self.assertEqual(world.distance_between_units(actor, near), 1)
        self.play(world, self.attack(near, actor))
        record('相邻敌将实际普攻后不触发', base)
        self.play(world, self.skill(near, 'shensu'))
        record('相邻敌将第一次正式施技', base + 1)
        self.play(world, self.skill(near, 'machine_gun', cells=[dict(x=x, y=5) for x in (6, 7, 8)]))
        record('相邻敌将第二次正式施技叠加', base + 2)

        world.perform_action(dict(type='end_turn'))
        self.assertIs(world.current_turn_unit(), ally)
        self.assertEqual(world.distance_between_units(actor, ally), 1)
        self.play(world, self.skill(ally, 'shensu'))
        record('同阵营邻将正式施技不新增', base + 2)
        world.perform_action(dict(type='end_turn'))
        self.assertIs(world.current_turn_unit(), far)
        self.assertEqual(world.distance_between_units(actor, far), 2)
        self.play(world, self.skill(far, 'shensu'))
        record('距离二的敌将正式施技不新增', base + 2)

        world.perform_action(dict(type='end_turn'))
        self.assertIs(world.current_turn_unit(), actor)
        record('下次本人轮开始仍保留', base + 2)
        hp_before = near.current_hp
        self.play(world, self.attack(actor, near))
        self.assertEqual(hp_before - near.current_hp, world.damage_rule.calculate_damage(base + 2, 4))
        self.assertGreater(hp_before - near.current_hp, world.damage_rule.calculate_damage(base, 4))
        world.perform_action(dict(type='end_turn'))
        self.assertIs(world.current_turn_unit(), near)
        record('下次本人轮结束后消失', base)

    def death_attack_hits_declared_adjacent_friends_and_enemies_collected_in_place(self):
        actor = create_hero('excel_r069', 1)
        killer = create_hero('elite_soldier', 2)
        dodger = create_hero('dark_human', 2)
        shielded = create_hero('bard', 2)
        immune = create_hero('elite_soldier', 2)
        friend, far_friend = (create_hero('elite_soldier', 1) for _ in range(2))
        pieces = [(actor, 4, 4), (killer, 8, 4), (dodger, 5, 4), (shielded, 4, 5),
                  (immune, 5, 5), (friend, 3, 5), (far_friend, 2, 4)]
        world = self.board(pieces, (killer, actor), thirty=True)
        killer.base_stats.attack = 5
        actor.max_health = actor.current_hp = 2
        for recipient in (friend, far_friend, dodger, shielded, immune, killer):
            recipient.max_health = recipient.current_hp = 4
            recipient.base_stats.defense = 1
        immune.current_mana = friend.current_mana = 0
        immune.magic_immunity = True
        labels = dict(adjacent_friend=friend, far_friend=far_friend, evader=dodger,
                      shielded=shielded, magic_immune=immune, far_killer=killer)
        basic = self.attack(killer, actor)
        self.save_board(world, actor, '正式普攻先不致死、下次真毁，原位一周的敌友与回避离圈对照',
                        seed=self.audit_spec['seed'], original_actor_position=actor.position.to_dict(),
                        **{label: unit.unit_id for label, unit in labels.items()})
        first = {label: unit.current_hp for label, unit in labels.items()}
        self.play(world, basic)
        self.assertEqual(actor.current_hp, 1)
        self.assertEqual({label: unit.current_hp for label, unit in labels.items()}, first)
        self.assertFalse(any('月面兽最后一击' in str(log) for log in world.logs))
        self.advance(world, killer)
        dodge = dict(type='chain_react', unit_id=dodger.unit_id, action_code='evasion', x=6, y=4)
        protect = dict(type='chain_react', unit_id=shielded.unit_id, action_code='protection')
        replies = {dodger.unit_id: dodge, shielded.unit_id: protect}
        initial_mana = {key: world.get_unit(key).current_mana for key in replies}
        response_actions, declared_grids, declared_targets = [], [], []
        wall, cpu = perf_counter(), process_time()
        world.perform_action(basic)
        for _ in range(34):
            window = world.pending_chain
            if window is None:
                break
            queued = window.queued_action
            response = None
            if queued.payload.get('effect_code') == 'moon_last_stand':
                if not declared_grids:
                    declared_grids = [cell.to_dict() for cell in queued.target_cells]
                    declared_targets = list(queued.target_unit_ids)
                current = window.current_unit_id()
                current_response = replies.get(current)
                if current_response and current_response not in response_actions:
                    available = {entry.action_code for entry in window.options_by_unit[current]}
                    self.assertIn(current_response['action_code'], available)
                    response = current_response
                    response_actions.append(response)
            world.perform_action(response or dict(type='chain_skip'))
        else:
            self.fail('月面兽最后一击未在34次响应内结束。')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        after = {label: unit.current_hp for label, unit in labels.items()}
        result = dict(action=basic, nonlethal_source_hp=1, dying_source_alive=actor.alive,
                      declared_grids=declared_grids, declared_targets=declared_targets,
                      targets={label: unit.unit_id for label, unit in labels.items()},
                      before=first, after=after, response_actions=response_actions,
                      evader_position=dodger.position.to_dict(), shield_after=shielded.total_shields(),
                      ally_survives=friend.alive)
        atomic_json(Path('outcome.json'), result)
        atomic_json(Path('trigger.json'), result | dict(requested_units=30, actual_units=30,
                    selection='正式致命普攻触发月面兽最后一击，手动回避及保护后结算',
                    verified_components=['MoonBeastTrait'], samples_wall_cpu_ms=[elapsed]))

        self.assertFalse(actor.alive)
        self.assertCountEqual(response_actions, [dodge, protect])
        self.assertEqual((dodger.position, dodger.current_mana),
                         (core.Position(6, 4), initial_mana[dodger.unit_id] - 0.5))
        self.assertEqual((shielded.current_mana, shielded.total_shields()),
                         (initial_mana[shielded.unit_id] - 1, 1))
        self.assertCountEqual(declared_targets, [friend.unit_id, dodger.unit_id, shielded.unit_id, immune.unit_id])
        self.assertEqual({(cell['x'], cell['y']) for cell in declared_grids},
                         {(x, y) for x in range(3, 6) for y in range(3, 6) if (x, y) != (4, 4)})
        self.assertEqual(after, first | dict(adjacent_friend=3, magic_immune=3))