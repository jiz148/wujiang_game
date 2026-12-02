"""R172 opening stance through formal declarations and standard AI."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.corpse_knight import ZombieHorse
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class BeetleToggleAudit(MirrorCommonAudit):
    @staticmethod
    def panel(unit):
        return tuple(unit.stat(name) for name in ('attack', 'speed', 'defense'))

    def quiet_background(self, pieces):
        return [*pieces, *((create_hero('bard', i % 2 + 1), 1 + i % 13, 12 + i // 13)
                           for i in range(30 - len(pieces)))]

    def standard_opens_for_a_real_kill_and_obeys_the_turn_gate(self):
        actor = create_hero('excel_r172', 1)
        ally = create_hero('bard', 1)
        near, far = (create_hero('bard', 2) for _ in range(2))
        board = self.make_board(self.quiet_background([(actor, 5, 4), (ally, 4, 7),
                                                       (near, 6, 4), (far, 9, 4)]),
                                (actor, ally, near, far))
        actor.current_mana = 0
        for victim in (near, far):
            victim.current_hp, victim.current_mana = 0.75, 0
        switch = self.skill(actor, 'beetle_full_force')
        line = self.skill(actor, 'beetle_spear', cells=[dict(x=x, y=4) for x in range(6, 11)])
        self.assertIs(board.current_turn_unit(), actor)
        self.assertEqual(self.panel(actor), (3, 3, 5))
        self.save_board(board, actor, '三十单位本人开局，右侧两人初始守4血0.75，零魔切形态后兵刺才可同时击破')

        self.play(board, line)
        self.assertEqual((near.current_hp, far.current_hp), (0.5, 0.5))
        with self.assertRaises(core.ActionError):
            self.play(board, switch)
        self.assertFalse(actor.has_status('全力攻击'))
        for earlier in (dict(type='move', unit_id=actor.unit_id, x=5, y=3),
                        dict(type='attack', unit_id=actor.unit_id, target_unit_id=near.unit_id)):
            trial = self.restore()
            pilot = trial.get_unit(actor.unit_id)
            self.play(trial, earlier)
            if earlier['type'] == 'move':
                self.assertEqual(pilot.position, core.Position(5, 3))
            else:
                self.assertEqual(trial.get_unit(near.unit_id).current_hp, 0.5)
            with self.assertRaises(core.ActionError):
                self.play(trial, switch)
            self.assertFalse(pilot.has_status('全力攻击'))

        other_turn = self.restore()
        self.play(other_turn, {'type': 'end_turn'})
        self.assertEqual(other_turn.current_turn_unit().unit_id, ally.unit_id)
        self.play(other_turn, dict(type='move', unit_id=ally.unit_id, x=4, y=8))
        self.assertEqual(other_turn.get_unit(ally.unit_id).position, core.Position(4, 8))
        with self.assertRaises(core.ActionError):
            self.play(other_turn, switch)
        self.play(other_turn, {'type': 'end_turn'})
        self.assertEqual(other_turn.current_turn_unit().unit_id, near.unit_id)
        with self.assertRaises(core.ActionError):
            self.play(other_turn, switch)

        def open_stance(world, action):
            self.play(world, action)
            pilot = world.get_unit(actor.unit_id)
            self.assertEqual((self.panel(pilot), pilot.current_mana), ((5, 5, 2), 0))
            self.assertEqual(sum(status.name == '全力攻击' for status in pilot.statuses), 1)
            self.assertEqual(pilot.get_skill('beetle_full_force').uses_this_turn, 1)

        manual = self.restore()
        open_stance(manual, switch)
        with self.assertRaises(core.ActionError):
            self.play(manual, switch)
        self.play(manual, line)
        self.assertTrue(all(victim.unit_id not in manual.units for victim in (near, far)))

        standard = self.restore()
        choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual_open=switch, standard_first=choice,
                    targets=[near.unit_id, far.unit_id], hp_without_opening=[near.current_hp, far.current_hp]))
        self.assertEqual(choice.get('skill_code'), 'beetle_full_force')
        open_stance(standard, choice)
        follow_up, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        self.play(standard, follow_up)
        atomic_json(Path('outcome.json'), dict(manual_open=switch, manual_attack=line, standard_first=choice,
                    standard_second=follow_up, hp_without_opening=[near.current_hp, far.current_hp],
                    destroyed=[unit.unit_id for unit in (near, far) if unit.unit_id not in standard.units]))
        self.assertEqual(follow_up.get('skill_code'), 'beetle_spear')
        self.assertTrue(all(victim.unit_id not in standard.units for victim in (near, far)))

    def standard_closes_to_survive_and_keeps_other_modifiers(self):
        actor, enemy = create_hero('excel_r172', 1), create_hero('bard', 2)
        enemy.base_stats.defense = 9
        board = self.make_board(self.quiet_background([(actor, 5, 4), (enemy, 6, 4)]), (actor, enemy))
        actor.current_hp, actor.current_mana = 0.75, 0
        actor.add_status(StatModifierStatus('另有攻守修正', attack_delta=1, defense_delta=-3), source=actor)
        switch = self.skill(actor, 'beetle_full_force')
        self.assertEqual(self.panel(actor), (4, 3, 2))
        self.play(board, switch)
        self.assertEqual(self.panel(actor), (6, 5, 1))
        self.advance(board, actor)
        self.assertEqual(self.panel(actor), (6, 5, 1))
        self.assertTrue(actor.has_status('全力攻击'))
        self.save_board(board, actor, '三十单位下一本人开局，仍开全力守下限1，真实邻敌攻2，关全力才可撑过一击')

        incoming = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=actor.unit_id)

        def enemy_turn(world):
            self.play(world, {'type': 'end_turn'})
            self.assertEqual(world.current_turn_unit().unit_id, enemy.unit_id)
            self.play(world, incoming)

        unchecked = self.restore()
        enemy_turn(unchecked)
        self.assertNotIn(actor.unit_id, unchecked.units)

        def close(world, action):
            self.play(world, action)
            pilot = world.get_unit(actor.unit_id)
            self.assertFalse(pilot.has_status('全力攻击'))
            self.assertTrue(pilot.has_status('另有攻守修正'))
            self.assertEqual((self.panel(pilot), pilot.current_mana), ((4, 3, 2), 0))
            enemy_turn(world)
            self.assertEqual(pilot.current_hp, 0.25)
            return pilot.current_hp

        manual = close(board, switch)
        standard = self.restore()
        choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual_close=switch, standard=choice,
                    hp_manual=manual, incoming=incoming, still_open_destroyed=True))
        self.assertEqual(choice.get('skill_code'), 'beetle_full_force')
        actual = close(standard, choice)
        atomic_json(Path('outcome.json'), dict(manual_close=switch, standard=choice,
                    hp_manual=manual, hp_standard=actual, incoming=incoming, still_open_destroyed=True))

    def formal_toggle_changes_the_actual_mount_and_clears_its_own_status_only(self):
        actor, enemy = create_hero('excel_r172', 1), create_hero('bard', 2)
        mount = ZombieHorse(1)
        board = self.make_board([(actor, 5, 4), (mount, 6, 4), (enemy, 12, 5)], (actor, enemy))
        self.play(board, dict(type='move', unit_id=actor.unit_id, x=6, y=4))
        self.assertIs(board.mounted_unit_for(actor), mount)
        self.advance(board, actor)
        toggle = actor.get_skill('beetle_full_force')
        start_actor = self.panel(actor)
        start_mount = self.panel(mount)
        self.assertEqual(toggle.preview(board, actor)['target_unit_ids'], [mount.unit_id])
        payload = self.skill(actor, toggle.code)
        self.play(board, payload)
        self.assertFalse(actor.has_status('全力攻击'))
        self.assertTrue(mount.has_status('全力攻击'))
        self.assertEqual(self.panel(actor), start_actor)
        self.assertEqual(self.panel(mount), (start_mount[0] + 2, start_mount[1] + 2, start_mount[2] - 3))
        self.advance(board, actor)
        self.play(board, payload)
        self.assertFalse(mount.has_status('全力攻击'))
        self.assertEqual(self.panel(mount), start_mount)
        atomic_json(Path('outcome.json'), dict(action=payload, actual_recipient=mount.unit_id,
                    retained_rider_panel=start_actor, restored_mount_panel=start_mount))
