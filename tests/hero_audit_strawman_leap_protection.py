"""R189 Leap and Protection from signed full-standard positions."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_strawman_receipts import StrawmanReceiptsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class StrawmanLeapProtectionAudit(StrawmanReceiptsAudit):
    walk = staticmethod(JeraTravelAudit.walk)
    choose = staticmethod(JeraTravelAudit.standard_choice)

    def standard_leaps_through_the_only_attack_lane_after_walking(self):
        actor, front, rear, target = (create_hero(code, side) for code, side in (
            ('excel_r189', 1), ('bard', 1), ('bard', 1), ('bard', 2)))
        board = self.make_board([(actor, 4, 5), (front, 6, 5), (rear, 7, 5), (target, 11, 5)],
                                (actor, target))
        board.blocked_cells.update((x, y) for x in range(3, 13) for y in (4, 6))
        board.blocked_cells.add((3, 5))
        for unit in board.all_units():
            unit.current_mana = 0
        target.current_hp, target.base_stats.defense = 0.25, 1
        origin, landing = core.Position(5, 5), core.Position(8, 5)
        self.play(board, self.walk(actor, origin))
        attack = self.attack(actor, target)
        control = self.skill(actor, 'fly_leap', **landing.to_dict())
        actor.current_mana = 0.75
        with self.assertRaises(core.ActionError):
            board.perform_action(control)
        self.assertEqual((actor.current_mana, actor.position), (0.75, origin))
        actor.current_mana = 1
        for denied in (control | {'x': 7}, control | {'y': 6}, self.walk(actor, landing), attack):
            with self.assertRaises(core.ActionError):
                board.perform_action(denied)
        self.assertEqual((actor.current_mana, actor.normal_move_actions_used, actor.position), (1, 1, origin))
        self.save_board(board, actor, '已普通移动。前方连续两个友军占位，唯一能进入残血敌人范3的动作是向东飞跃三格。')

        def settle(world, selected, *, standard):
            source = world.get_unit(actor.unit_id)
            leap = source.get_skill('fly_leap')
            self.assertIsNotNone(selected)
            self.assertEqual((selected['skill_code'], selected['x'], selected['y']),
                             (leap.code, landing.x, landing.y))
            self.play(world, selected)
            self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used,
                              source.normal_move_steps_used, leap.uses_this_turn), (landing, 0, 1, 1, 1))
            self.assertEqual([world.get_unit(u.unit_id).position for u in (front, rear)],
                             [core.Position(6, 5), core.Position(7, 5)])
            follow = self.choose(world, source)[0] if standard else attack
            self.assertEqual((follow.get('type'), follow.get('target_unit_id')), ('attack', target.unit_id))
            self.play(world, follow)
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual(source.current_mana, 1)
            back = self.skill(source, leap.code, **origin.to_dict())
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.assertEqual((source.current_mana, leap.uses_this_turn), (1, 1))
            self.advance(world, source)
            self.assertEqual((source.normal_move_actions_used, leap.uses_this_turn), (0, 0))
            self.play(world, back)
            self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used),
                             (origin, 0, 0))
            return dict(landing=landing.to_dict(), attack=follow, returned=source.position.to_dict(),
                        mana_from_damage=1, target_defeated=True)

        manual = settle(board, control, standard=False)
        restored = self.restore()
        selected, sample, count = self.choose(restored, restored.get_unit(actor.unit_id))
        atomic_json(Path('outcome.json'), dict(manual=control, manual_result=manual, standard_choice=selected))
        actual = settle(restored, selected, standard=True)
        self.assertEqual(actual | {'attack': attack}, manual)
        self.assertGreater(count, 0)
        atomic_json(Path('outcome.json'), dict(manual=control, manual_result=manual,
                    standard_choice=selected, standard_result=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=count, choice=selected, samples_wall_cpu_ms=[sample], verified_components=['fly_leap'],
                    selection='标准飞跃越过友军，实际接普攻击破并使稻草人回魔'))

    def standard_protects_only_the_strawman_across_real_hostile_turns(self):
        actor, ally, first, second = (create_hero(code, side) for code, side in (
            ('excel_r189', 1), ('elite_soldier', 1), ('excel_r102', 2), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (ally, 5, 4), (first, 5, 3), (second, 6, 5)],
                                (first, second, actor))
        actor.current_hp, actor.current_mana = 0.25, 2
        ally.current_hp = ally.max_health = 4
        ally.current_mana = second.current_mana = 0
        first.current_mana, first.base_stats.attack, second.base_stats.attack = 1.5, 9, 9
        second.base_attack_actions_per_turn = 2
        incoming = self.skill(first, 'pierce', cells=[dict(x=5, y=y) for y in (4, 5)])
        control = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [actor.unit_id, ally.unit_id])
        self.assertEqual(actor.get_skill('protection').chain_speed, 2)
        with self.assertRaises(core.ActionError):
            board.perform_action(control | {'target_unit_ids': [ally.unit_id]})
        self.assertEqual(actor.current_mana, 2)
        self.save_board(board, actor, '首个敌方合法双目标穿刺对稻草人致死。只有本人保护可保命，下一敌方独立回合再次检验。')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)

        def settle(world, selected):
            owner, friend, next_enemy = (world.get_unit(u.unit_id) for u in (actor, ally, second))
            skill = owner.get_skill('protection')
            first_slot = world.current_turn_unit().unit_id
            self.assertIsNotNone(selected)
            self.assertEqual(selected['action_code'], 'protection')
            queued = world.pending_chain.queued_action
            self.play(world, selected)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(),
                              friend.current_hp, friend.total_shields(), skill.uses_this_turn),
                             (0.25, 1, 1, 3, 0, 1))
            self.assertEqual(world.current_turn_unit().unit_id, first_slot)
            self.assertFalse(skill.can_react_to(world, owner, queued)[0])
            self.advance(world, next_enemy)
            self.assertEqual(owner.total_shields(), 0)
            attack = self.attack(next_enemy, owner)
            world.perform_action(attack)
            self.assertIn('protection', {option['action_code'] for option in world.reaction_snapshot_for(owner)['actions']})
            self.play(world, control)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), skill.uses_this_battle),
                             (0.25, 0, 1, 2))
            self.play(world, attack)
            self.assertEqual((owner.current_hp, owner.total_shields(), skill.uses_this_turn), (0.25, 0, 1))
            self.assertIs(world.current_turn_unit(), next_enemy)
            return dict(owner_hp=owner.current_hp, friend_hp=friend.current_hp, mana=owner.current_mana,
                        uses=skill.uses_this_battle, second_owner_preserved=True)

        manual = settle(board, control)
        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        choices = restored.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(restored, owner, choices, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=manual, standard_choice=selected))
        actual = settle(restored, selected)
        self.assertEqual(actual, manual)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=manual, standard_choice=selected,
                    standard=actual, skip_defeats_actor=True))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(choices), choice=selected, samples_wall_cpu_ms=[sample],
                    verified_components=['protection'], selection='标准在真实致命穿刺中只保护稻草人本人'))
