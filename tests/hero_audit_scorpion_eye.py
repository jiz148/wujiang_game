"""R174 formal eye declaration, independent victim choice and settlement."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ScorpionEyeAudit(MirrorCommonAudit):
    eye_code = 'scorpion_eye'
    slow_name = '千年眼降速'

    def eye(self, caster, victim, dx=1, dy=0):
        return self.skill(caster, self.eye_code, target_unit_id=victim.unit_id,
                          direction=dict(dx=dx, dy=dy))

    @staticmethod
    def choice(owner, result):
        return dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=result)

    def await_victim_choice(self, battle, victim):
        while battle.pending_damage_choice is None and battle.pending_chain is not None:
            battle.perform_action({'type': 'chain_skip'})
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['unit_id'], prompt['player_id'], prompt['damage']),
                         (victim.unit_id, victim.player_id, 0))
        self.assertEqual(prompt['kind'], 'required_option_selection')
        self.assertEqual(prompt['options'], ['move', 'slow'])
        return prompt

    def standard_eye_forces_the_victim_to_take_the_cheaper_slow(self):
        actor, victim, foe, ally, outside = (create_hero(code, side) for code, side in (
            ('excel_r174', 1), ('excel_r168', 2), ('bard', 2), ('bard', 1), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (victim, 6, 5), (foe, 4, 5), (ally, 4, 6),
                                  (outside, 12, 2)], (actor, victim))
        actor.current_mana, actor.cannot_attack, actor.cannot_move = 0, True, True
        foe.base_stats.speed, victim.base_stats.speed = 1, 3
        victim.dodge_charges = 1
        eye = actor.get_skill(self.eye_code)
        preview = eye.preview(battle, actor)
        self.assertEqual(preview['selection']['mode'], 'unit_direction')
        self.assertCountEqual([(row['dx'], row['dy']) for row in preview['selection']['directions']],
                              [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y])
        self.assertCountEqual(preview['target_unit_ids'], (victim.unit_id, foe.unit_id))
        for malformed in (self.eye(actor, ally), self.eye(actor, outside), self.eye(actor, victim, dx=2),
                          self.eye(actor, victim, dx=0, dy=0)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(malformed)
        self.assertEqual((actor.current_mana, eye.uses_this_battle, eye.cooldown_remaining), (0, 0, 0))

        original = victim.current_hp
        control = self.eye(actor, victim)
        self.save_board(battle, actor, '千年眼同时可以指定速1的敌人或速3且有回避与闪避的敌人。五格可通行。')

        def apply_eye(world, selected, *, standard):
            caster, target = (world.get_unit(unit.unit_id) for unit in (actor, victim))
            skill = caster.get_skill(self.eye_code)
            self.assertEqual(selected.get('skill_code'), self.eye_code)
            self.assertEqual(selected.get('target_unit_id'), target.unit_id)
            receipt = world.build_queued_action(selected)
            self.assertEqual(receipt.target_unit_ids, [target.unit_id])
            self.assertTrue(receipt.payload['ignore_shield'])
            self.assertTrue(receipt.payload['cannot_evade'])
            self.assertNotIn('evasion', {option.action_code for option in world.available_reaction_options(target, receipt)})
            world.perform_action(selected)
            prompt = self.await_victim_choice(world, target)
            direction = selected['direction']
            self.assertEqual((prompt['choice_context']['source_unit_id'], prompt['choice_context']['dx'],
                              prompt['choice_context']['dy']), (caster.unit_id, direction['dx'], direction['dy']))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.choice(caster, 'move'))
            response = ai.choose_damage_choice_action(world) if standard else self.choice(target, 'slow')
            atomic_json(Path('outcome.json'), dict(standard=standard, cast=selected, response=response,
                        actual_victim=prompt['unit_id'], victim_player=prompt['player_id']))
            self.assertEqual(response, self.choice(target, 'slow'))
            self.play(world, response)
            self.assertEqual((target.position, target.current_hp, target.dodge_charges),
                             (core.Position(6, 5), original, 1))
            self.assertEqual((target.stat('speed'), target.get_status(self.slow_name).duration), (1, 3))
            self.assertEqual((caster.current_mana, skill.uses_this_battle, skill.cooldown_remaining), (0, 1, 3))
            with self.assertRaises(core.ActionError):
                world.perform_action(selected)
            for remaining in (2, 1, 0):
                self.advance(world, target)
                self.assertEqual(skill.cooldown_remaining, remaining)
                self.assertEqual(target.get_status(self.slow_name).duration, remaining + 1)
                self.assertEqual(target.stat('speed'), 1)
                self.advance(world, caster)
                if remaining:
                    self.assertEqual(target.get_status(self.slow_name).duration, remaining)
                    with self.assertRaises(core.ActionError):
                        world.perform_action(selected)
            self.assertFalse(target.has_status(self.slow_name))
            self.assertEqual(target.stat('speed'), 3)
            world.perform_action(selected)
            self.await_victim_choice(world, target)
            self.play(world, self.choice(target, 'slow'))
            self.assertEqual((caster.current_mana, skill.uses_this_battle, skill.cooldown_remaining), (0, 2, 3))
            return dict(cast=selected, response=response, victim_hp=target.current_hp, victim_speed=1,
                        resumes_after=3, mana=caster.current_mana)

        manual = apply_eye(battle, control, standard=False)
        restored = self.restore()
        selected, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_cast=selected))
        actual = apply_eye(restored, selected, standard=True)
        self.assertEqual({k: v for k, v in actual.items() if k != 'cast'},
                         {k: v for k, v in manual.items() if k != 'cast'})
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=actual))

    def eye_move_stops_before_a_blocker_or_after_five_cells(self):
        seen = []
        for obstacle, expected, with_standard in ((13, 11, False), (9, 8, True), (7, 6, True)):
            with self.subTest(blocker_x=obstacle):
                actor, victim, blocker = (create_hero(code, side) for code, side in (
                    ('excel_r174', 1), ('excel_r168', 2), ('bard', 2)))
                battle = self.make_board([(actor, 5, 5), (victim, 6, 5), (blocker, obstacle, 5)],
                                         (actor, victim))
                actor.current_mana, victim.current_mana = 0, 0
                initial = victim.current_hp
                cast = self.eye(actor, victim)
                if with_standard:
                    self.save_board(battle, actor, f'向东位移，第一处阻挡在({obstacle},5)')

                def settle(world, *, standard=False):
                    actual = world.get_unit(victim.unit_id)
                    world.perform_action(cast)
                    self.await_victim_choice(world, actual)
                    decision = ai.choose_damage_choice_action(world) if standard else self.choice(actual, 'move')
                    self.assertEqual(decision, self.choice(actual, 'move'))
                    self.play(world, decision)
                    self.assertEqual(actual.position, core.Position(expected, 5))
                    self.assertFalse(actual.has_status(self.slow_name))
                    self.assertEqual((actual.current_hp, actual.current_mana, actual.normal_move_actions_used,
                                      actual.normal_move_steps_used), (initial, 0, 0, 0))
                    return dict(blocker=obstacle, destination=actual.position.to_dict(), choice=decision)

                seen.append(settle(battle))
                if with_standard:
                    self.assertEqual(settle(self.restore(), standard=True), seen[-1])
        atomic_json(Path('outcome.json'), dict(movement=seen))

    def eye_keeps_legal_non_evasion_responses_and_rechecks_the_target(self):
        actor, victim, wall = (create_hero(code, side) for code, side in (
            ('excel_r174', 1), ('excel_r168', 2), ('excel_r165', 2)))
        battle = self.make_board([(actor, 5, 5), (victim, 6, 5), (wall, 6, 7)], (actor, victim))
        actor.current_mana, victim.current_mana, wall.current_mana = 0, 4, 1
        initial = victim.current_hp
        cast = self.eye(actor, victim)
        battle.perform_action(cast)
        self.assertIsNotNone(battle.pending_chain)
        pending = battle.pending_chain
        self.assertNotIn('evasion', {r.action_code for r in battle.available_reaction_options(victim, pending.queued_action)})
        self.assertEqual(pending.current_unit_id(), wall.unit_id)
        self.assertIn('light_wall', {r.action_code for r in pending.options_by_unit[wall.unit_id]})
        wall_action = dict(type='chain_react', unit_id=wall.unit_id, action_code='light_wall',
                           target_unit_ids=[victim.unit_id])
        battle.perform_action(wall_action)
        chain_waits_for_choice = battle.pending_chain is not None and battle.pending_damage_choice is not None
        self.await_victim_choice(battle, victim)
        self.play(battle, self.choice(victim, 'slow'))
        self.assertEqual((victim.current_hp, victim.current_mana, wall.current_mana, victim.stat('speed')),
                         (initial, 4, 0, 1))
        self.assertIsNone(battle.pending_damage_choice)
        self.assertIsNone(battle.pending_chain)
        wall_resolution = dict(chain_waits_for_choice=chain_waits_for_choice, victim_hp=victim.current_hp,
                               victim_speed=victim.stat('speed'), wall_mana=wall.current_mana,
                               remaining_temporary_shields=victim.temporary_shields,
                               shield_breaks=[event for event in battle.summary_events
                                              if event['kind'] == 'shield_break'])

        actor, victim = create_hero('excel_r174', 1), create_hero('excel_r168', 2)
        immune_board = self.make_board([(actor, 5, 5), (victim, 6, 5)], (actor, victim))
        victim.magic_immunity, victim.shields, victim.dodge_charges = True, 1, 1
        before = (victim.current_hp, victim.total_shields(), victim.dodge_charges, victim.position)
        self.play(immune_board, self.eye(actor, victim))
        self.assertEqual((victim.current_hp, victim.total_shields(), victim.dodge_charges, victim.position), before)
        self.assertFalse(victim.has_status(self.slow_name))
        self.assertIsNone(immune_board.pending_damage_choice)
        atomic_json(Path('outcome.json'), dict(cast=cast, permitted_response=wall_action,
                    wall_resolution=wall_resolution, immune_unchanged=True))

    def eye_breaks_one_shield_without_dealing_hp_damage(self):
        actor, victim = create_hero('excel_r174', 1), create_hero('excel_r168', 2)
        battle = self.make_board([(actor, 5, 5), (victim, 6, 5)], (actor, victim))
        actor.current_mana, victim.shields, victim.dodge_charges, victim.base_stats.speed = 0, 2, 1, 5
        initial = victim.current_hp
        cast = self.eye(actor, victim)
        battle.perform_action(cast)
        self.await_victim_choice(battle, victim)
        self.play(battle, self.choice(victim, 'slow'))
        atomic_json(Path('outcome.json'), dict(cast=cast, shields_before=2, shields_after=victim.total_shields(),
                    life_before=initial, life_after=victim.current_hp, dodges=victim.dodge_charges,
                    speed_after=victim.stat('speed'), status=victim.has_status(self.slow_name)))
        self.assertEqual((victim.current_hp, victim.dodge_charges, victim.stat('speed')), (initial, 1, 2))
        self.assertEqual(victim.total_shields(), 1)

    def standard_victim_avoids_an_imminently_lethal_eye_landing(self):
        actor, victim, striker = (create_hero(code, side) for code, side in (
            ('excel_r174', 1), ('excel_r168', 2), ('bard', 1)))
        battle = self.make_board([(actor, 5, 5), (victim, 6, 5), (striker, 9, 5)],
                                 (actor, striker, victim))
        actor.current_mana, actor.cannot_attack = 0, True
        victim.current_mana = 0
        striker.current_mana, striker.cannot_move = 0, True
        striker.base_stats.attack, striker.base_stats.attack_range = 9, 1
        cast = self.eye(actor, victim)
        attack = dict(type='attack', unit_id=striker.unit_id, target_unit_id=victim.unit_id)
        self.save_board(battle, actor, '向东被迫移两格会落到下一行动者范1内，留原地降速便不会受到这次致命攻击')

        def choose(world, result=None):
            actual = world.get_unit(victim.unit_id)
            world.perform_action(cast)
            self.await_victim_choice(world, actual)
            response = self.choice(actual, result) if result is not None else ai.choose_damage_choice_action(world)
            self.play(world, response)
            self.advance(world, world.get_unit(striker.unit_id))
            return actual, response

        mover, _ = choose(battle, 'move')
        self.assertEqual(mover.position, core.Position(8, 5))
        self.play(battle, attack)
        self.assertNotIn(victim.unit_id, battle.units)
        safe = self.restore()
        survivor, _ = choose(safe, 'slow')
        self.assertEqual((survivor.position, survivor.stat('speed')), (core.Position(6, 5), 1))
        with self.assertRaises(core.ActionError):
            safe.perform_action(attack)
        self.assertIn(victim.unit_id, safe.units)

        standard = self.restore()
        owner, response = choose(standard)
        if response['target_unit_id'] == 'move':
            self.play(standard, attack)
        atomic_json(Path('outcome.json'), dict(manual_move_killed=True, manual_slow_alive=True,
                    standard=response, standard_alive=victim.unit_id in standard.units))
        self.assertEqual(response, self.choice(owner, 'slow'))
        self.assertIn(victim.unit_id, standard.units)
