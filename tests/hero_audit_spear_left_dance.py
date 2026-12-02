"""R179 formal active and reactive Dance declarations on signed thirty-unit boards."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SpearDanceAudit(MirrorCommonAudit):
    code = 'spear_dance'
    buff = '收枪舞步加攻'

    @staticmethod
    def attack(actor, dx, dy):
        cell = actor.position.offset(dx, dy)
        return dict(type='attack', unit_id=actor.unit_id, cells=[cell.to_dict()])

    def response(self, actor, x, y):
        return dict(type='chain_react', unit_id=actor.unit_id, action_code=self.code, x=x, y=y)

    def active_dance_reopens_a_spent_attack_and_last_through_next_owner_turn(self):
        actor, ally, dummy, weak, far = (create_hero(code, side) for code, side in (
            ('excel_r179', 1), ('bard', 1), ('bard', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 5, 6), (ally, 4, 7), (dummy, 3, 5), (weak, 10, 5),
                                  (far, 11, 5)], (actor, ally, dummy))
        for unit in (actor, ally, dummy, weak, far):
            unit.current_mana = 0
        dummy.current_hp = dummy.max_health = 12
        far.current_hp = far.max_health = 12
        weak.current_hp = 0.25
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=4, y=5))
        self.play(battle, self.skill(actor, 'spear_rush', x=5, y=5, direction=dict(dx=0, dy=1)))
        self.play(battle, self.attack(actor, -1, 0))
        self.assertEqual((actor.position, actor.normal_move_actions_used, actor.attacks_used,
                          actor.attack_actions_per_turn(), actor.get_skill('spear_rush').uses_this_turn),
                         (core.Position(5, 5), 1, 1, 1, 1))
        battle.blocked_cells.update((x, y) for x in range(4, 12) for y in (4, 6))
        battle.blocked_cells.add((4, 5))
        manual = self.skill(actor, self.code, x=8, y=5)
        for invalid in (self.skill(actor, self.code, x=9, y=5), self.skill(actor, self.code, x=5, y=5),
                        self.attack(actor, 1, 0)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(invalid)
        self.assertEqual((actor.current_mana, actor.get_skill(self.code).uses_this_turn, actor.attacks_used), (0, 0, 1))
        self.save_board(battle, actor, '已真实用尽普攻、普通移动和速攻。免费舞步走三格才能为本轮增加一次击破机会')

        def apply(world, action):
            owner, friend, next_enemy = (world.get_unit(u.unit_id) for u in (actor, ally, dummy))
            rear = world.get_unit(far.unit_id)
            self.assertEqual((action.get('skill_code'), action.get('x'), action.get('y')), (self.code, 8, 5))
            speed = world.build_queued_action(action).speed
            self.play(world, action)
            self.assertEqual((owner.position, owner.normal_move_actions_used, owner.current_mana, speed), (core.Position(8, 5), 1, 0, 1))
            self.assertEqual((owner.get_skill(self.code).uses_this_turn, owner.get_status(self.buff).duration,
                              owner.attack_actions_per_turn(), owner.attacks_used), (1, 2, 2, 1))
            back = self.skill(owner, self.code, x=7, y=5)
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            forward = self.attack(owner, 1, 0)
            self.play(world, forward)
            self.assertNotIn(weak.unit_id, world.units)
            self.assertEqual(owner.attacks_used, 2)
            with self.assertRaises(core.ActionError):
                world.perform_action(forward)
            self.advance(world, friend)
            self.assertEqual(owner.get_status(self.buff).duration, 1)
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.advance(world, next_enemy)
            self.assertEqual(owner.get_status(self.buff).duration, 1)
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.advance(world, owner)
            self.assertEqual((owner.get_status(self.buff).duration, owner.attacks_used, owner.attack_actions_per_turn()), (1, 0, 2))
            self.play(world, dict(type='move', unit_id=owner.unit_id, x=9, y=5))
            attack = self.attack(owner, 1, 0)
            hp = rear.current_hp
            for _ in range(2):
                self.play(world, attack)
            self.assertEqual((owner.attacks_used, rear.current_hp), (2, hp - 2))
            self.advance(world, friend)
            self.assertFalse(owner.has_status(self.buff))
            self.assertEqual(owner.attack_actions_per_turn(), 1)
            return dict(cast=action, speed=speed, killed=weak.unit_id, next_turn_attacks=owner.attacks_used, expired=True)

        control = apply(battle, manual)
        restored = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(restored, restored.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=control, standard_choice=chosen))
        standard = apply(restored, chosen)
        self.assertEqual({k: v for k, v in standard.items() if k != 'cast'}, {k: v for k, v in control.items() if k != 'cast'})
        atomic_json(Path('outcome.json'), dict(manual=control, standard=standard))

    def reaction_dance_saves_the_target_and_spends_one_window(self):
        actor, enemy = create_hero('excel_r179', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 4, 5)], (enemy, actor))
        actor.current_mana = enemy.current_mana = 0
        enemy.base_stats.attack = 9
        enemy.current_hp = enemy.max_health = 12
        direct = self.skill(actor, self.code, x=5, y=6)
        with self.assertRaises(core.ActionError):
            battle.perform_action(direct)
        gun = self.skill(enemy, 'machine_gun', cells=[dict(x=x, y=5) for x in (5, 6, 7)])
        battle.perform_action(gun)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        declaration = battle.pending_chain.queued_action
        self.assertEqual(declaration.target_unit_ids, [actor.unit_id])
        self.save_board(battle, actor, '致命机枪三格区域。零魔无费魔回避，舞步实际移出区域且能留住额外普攻')
        passed = self.restore()
        self.settle(passed)
        self.assertNotIn(actor.unit_id, passed.units)
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.response(actor, 5, 9))

        def apply(world, *, standard=False):
            owner, shooter = (world.get_unit(u.unit_id) for u in (actor, enemy))
            pending = world.pending_chain.queued_action
            options = world.reaction_snapshot_for(owner)['actions']
            offered = next(option for option in options if option['action_code'] == self.code)
            hp = owner.current_hp
            wall, cpu = perf_counter(), process_time()
            choice = (ai.choose_chain_reaction(world, owner, options, 'standard') or {'type': 'chain_skip'}
                      if standard else self.response(owner, 5, 6))
            selection_ms = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            atomic_json(Path('outcome.json'), dict(standard=standard, reaction_speed=offered.get('chain_speed'), chosen=choice))
            self.assertEqual((choice.get('action_code'), choice.get('unit_id'), offered.get('chain_speed')), (self.code, owner.unit_id, 2))
            landing = core.Position(choice['x'], choice['y'])
            self.assertNotIn(landing, pending.target_cells)
            wall, cpu = perf_counter(), process_time()
            self.play(world, choice)
            applied_ms = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((owner.position, owner.current_hp, owner.current_mana, owner.normal_move_actions_used), (landing, hp, 0, 0))
            self.assertEqual((owner.get_skill(self.code).uses_this_turn, owner.attack_actions_per_turn(),
                              owner.get_status(self.buff).duration), (1, 2, 1))
            self.assertFalse(owner.get_skill(self.code).can_react_to(world, owner, pending)[0])
            if standard:
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                            selection=choice, candidates=len(options), samples_wall_cpu_ms=[selection_ms],
                            resolution_wall_cpu_ms=applied_ms, verified_components=[self.code], before=hp, after=owner.current_hp))
            self.advance(world, owner)
            self.assertEqual((owner.attack_actions_per_turn(), owner.get_status(self.buff).duration), (2, 1))
            if owner.position != core.Position(5, 5):
                self.play(world, dict(type='move', unit_id=owner.unit_id, x=5, y=5))
            for _ in range(2):
                self.play(world, self.attack(owner, -1, 0))
            self.assertEqual((owner.attacks_used, shooter.current_hp), (2, 10))
            self.advance(world, shooter)
            self.assertFalse(owner.has_status(self.buff))
            self.assertEqual(owner.attack_actions_per_turn(), 1)
            return dict(choice=choice, reaction_speed=offered.get('chain_speed'), protected_hp=hp, retained_attacks=2)

        manual = apply(battle)
        automatic = apply(self.restore(), standard=True)
        self.assertEqual({k: v for k, v in automatic.items() if k != 'choice'},
                         {k: v for k, v in manual.items() if k != 'choice'})
        atomic_json(Path('outcome.json'), dict(skipped_destroyed=True, manual=manual, standard=automatic))

    def dance_cannot_react_to_an_attack_only_hitting_an_ally(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r179', 1), ('bard', 1), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (ally, 9, 5), (enemy, 8, 5)], (enemy, actor))
        actor.current_mana = ally.current_mana = enemy.current_mana = 0
        ally.current_hp = ally.max_health = 12
        start = actor.position
        incoming = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id, x=9, y=5)
        self.assertEqual(battle.build_queued_action(incoming).target_unit_ids, [ally.unit_id])
        battle.perform_action(incoming)
        pending = battle.pending_chain
        found = [option.action_code for option in pending.options_by_unit.get(actor.unit_id, [])] if pending else []
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != actor.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        response = self.response(actor, 5, 6)
        try:
            self.play(battle, response)
        except core.ActionError as error:
            rejection = str(error)
            self.settle(battle)
        else:
            rejection = None
        atomic_json(Path('outcome.json'), dict(declaration=incoming, offered=found, attempted=response,
                    rejection=rejection, actor_position=actor.position.to_dict(), gained_attack=actor.has_status(self.buff),
                    ally_hp_after=ally.current_hp))
        self.assertNotIn(self.code, found)
        self.assertIsNotNone(rejection)
        self.assertEqual((actor.position, actor.has_status(self.buff)), (start, False))
        self.assertLess(ally.current_hp, 12)
