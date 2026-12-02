"""Formal R168 silver-wing movement, attack scope and standard decisions."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.moon_spirit import MoonSpiritAttackTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MoonSpiritWingsAudit(GreatGodChoices):
    @staticmethod
    def cast(actor, code='silver_moon_wings', **target):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code, **target)

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def clock(actor):
        state = actor.get_status('银月飞翼')
        return (state.duration if state else 0, actor.has_flying,
                actor.stat('speed'), actor.targeting_range())

    def play(self, battle, payload):
        battle.perform_action(payload)
        self.settle(battle)

    def end(self, battle, actor):
        self.assertIs(battle.current_turn_unit(), actor)
        self.play(battle, {'type': 'end_turn'})

    def wings_flight_range_piercing_and_owner_clock(self):
        moon, ally = create_hero('excel_r168', 1), create_hero('bard', 1)
        near, far, pierced, arcana_target, out = (create_hero('bard', 2) for _ in range(5))
        battle = self.make_board([(moon, 5, 5), (ally, 6, 5), (near, 9, 7), (far, 10, 7),
                                  (pierced, 10, 6), (arcana_target, 5, 10), (out, 11, 11)], (moon, near, ally))
        self.assertEqual(set(moon.skill_map()), {'evasion', 'remote_pierce', 'moon_arcana', 'silver_moon_wings'})
        self.assertEqual(self.clock(moon), (0, False, 4, 4))
        for target in (near, far, pierced, arcana_target, out):
            target.max_health = target.current_hp = 8
        near.shields = far.shields = pierced.shields = 1
        wings = self.cast(moon)
        move = dict(type='move', unit_id=moon.unit_id, path=[dict(x=6, y=5), dict(x=7, y=5)])
        piercing = self.cast(moon, 'remote_pierce', cells=[dict(x=10, y=6), dict(x=11, y=6)])
        arcana = moon.get_skill('moon_arcana')
        self.assertEqual(arcana.direct_unit_target_range(battle, moon), 5)
        with self.assertRaises(core.ActionError):
            self.play(battle, move)
        with self.assertRaises(core.ActionError):
            self.play(battle, piercing)
        with self.assertRaises(core.ActionError):
            self.play(battle, self.attack(moon, far))
        self.assertEqual((far.current_hp, far.total_shields(), moon.current_mana, moon.attacks_used), (8, 1, 4, 0))
        self.play(battle, self.attack(moon, near))
        self.assertEqual((near.current_hp, near.total_shields(), moon.attacks_used), (8, 0, 1))
        self.end(battle, moon)
        self.end(battle, near)
        self.end(battle, ally)

        self.play(battle, wings)
        self.assertEqual(self.clock(moon), (3, True, 5, 5))
        self.assertEqual((moon.current_mana, moon.get_skill('silver_moon_wings').uses_this_battle), (4, 1))
        with self.assertRaises(core.ActionError):
            self.play(battle, wings)
        # A normal handoff clears shields. Start this comparison with one
        # live shield per recipient on the actual wing turn.
        far.shields = pierced.shields = 1
        self.assertEqual((far.total_shields(), pierced.total_shields()), (1, 1))
        self.play(battle, self.attack(moon, far))
        self.assertEqual((far.current_hp, far.total_shields(), moon.attacks_used), (7.75, 0, 1))
        self.play(battle, piercing)
        self.assertEqual((pierced.current_hp, pierced.total_shields(), moon.current_mana), (8, 0, 2.5))

        points = next(trait for trait in moon.traits if isinstance(trait, MoonSpiritAttackTrait))
        points.arcana_points = 1
        self.assertEqual(arcana.direct_unit_target_range(battle, moon), 5)
        for invalid in (far, out):
            with self.assertRaises(core.ActionError):
                self.play(battle, self.cast(moon, 'moon_arcana', target_unit_id=invalid.unit_id))
        self.assertEqual((points.arcana_points, arcana.uses_this_battle), (1, 0))
        self.play(battle, self.cast(moon, 'moon_arcana', target_unit_id=arcana_target.unit_id))
        self.assertEqual((arcana_target.current_hp, points.arcana_points, arcana.uses_this_battle), (7.75, 0, 1))
        with self.assertRaises(core.ActionError):
            self.play(battle, dict(move, path=[dict(x=6, y=5)]))
        self.play(battle, move)
        self.assertEqual((moon.position, ally.position, moon.normal_move_actions_used),
                         (core.Position(7, 5), core.Position(6, 5), 1))

        history = []
        for remaining in (2, 1, 0):
            self.end(battle, moon)
            expected = (remaining, bool(remaining), 5 if remaining else 4, 5 if remaining else 4)
            self.assertEqual(self.clock(moon), expected)
            self.end(battle, near)
            self.assertEqual(self.clock(moon), expected)
            self.end(battle, ally)
            self.assertEqual(self.clock(moon), expected)
            history.append(self.clock(moon))
        with self.assertRaises(core.ActionError):
            self.play(battle, dict(move, path=[dict(x=6, y=5), dict(x=5, y=5)]))
        self.assertEqual(moon.position, core.Position(7, 5))
        with self.assertRaises(core.ActionError):
            self.play(battle, wings)
        self.assertEqual(moon.get_skill('silver_moon_wings').uses_this_battle, 1)
        atomic_json(Path('outcome.json'), dict(wings=wings, flight=move, owner_turns=history,
            normal_hp=near.current_hp, winged_hp=far.current_hp, skill_shield_health=pierced.current_hp,
            arcana_hp=arcana_target.current_hp, restored=self.clock(moon)))

    def standard_spends_wings_for_a_real_kill_and_holds_empty_window(self):
        actor, target = create_hero('excel_r168', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 3, 4), (target, 9, 6)], (actor, target))
        actor.current_mana = 0
        target.current_hp, target.shields = 0.25, 1
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=4, y=4))
        wings = self.cast(actor)
        kill = self.attack(actor, target)
        with self.assertRaises(core.ActionError):
            self.play(battle, kill)
        self.assertEqual((target.current_hp, target.total_shields(), actor.attacks_used), (0.25, 1, 0))
        self.save_board(battle, actor, '无魔且已用移动，只有开翼能命中第五格斜侧带盾的残血敌人')
        snapshot, metadata = (Path(name) for name in ('opportunity.pkl.gz', 'opportunity.json'))
        positive_bundle, positive_meta = snapshot.read_bytes(), metadata.read_bytes()
        raw = gzip.decompress(positive_bundle)
        self.play(battle, wings)
        self.play(battle, kill)
        self.assertNotIn(target.unit_id, battle.units)

        standard = CatChoiceAudit.restore(raw)
        first, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(hand_cast=wings, hand_attack=kill, standard_open=first)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(first.get('skill_code'), 'silver_moon_wings')
        self.play(standard, first)
        next_choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record['standard_followup'] = next_choice
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((next_choice.get('type'), next_choice.get('target_unit_id')), ('attack', target.unit_id))
        self.play(standard, next_choice)
        self.assertNotIn(target.unit_id, standard.units)
        winner = standard.get_unit(actor.unit_id)
        self.assertEqual(winner.get_skill('silver_moon_wings').uses_this_battle, 1)

        idle, distant = create_hero('excel_r168', 1), create_hero('bard', 2)
        empty = self.make_board([(idle, 4, 4), (distant, 13, 9)], (idle, distant))
        idle.current_mana = 0
        idle.cannot_move = True
        self.assertTrue(all(empty.distance_between_units(idle, unit) > 5 for unit in empty.enemy_units(1)))
        self.save_board(empty, idle, '无法移动且所有敌人均离开开翼后的攻击范围，保留本战一次机会')
        empty_bundle = snapshot.read_bytes()
        snapshot.replace(Path('empty-window.pkl.gz'))
        metadata.replace(Path('empty-window.json'))
        snapshot.write_bytes(positive_bundle)
        metadata.write_bytes(positive_meta)
        wasted = CatChoiceAudit.restore(gzip.decompress(empty_bundle))
        wasted_actor = wasted.get_unit(idle.unit_id)
        self.play(wasted, self.cast(wasted_actor))
        self.assertEqual(wasted_actor.get_skill('silver_moon_wings').uses_this_battle, 1)
        with self.assertRaises(core.ActionError):
            self.play(wasted, self.attack(wasted_actor, distant))

        empty_choice, _ = ai.choose_turn_bundle_action(empty, list(empty.current_turn_bundle_units()), 'standard')
        record['empty_window_choice'] = empty_choice
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(empty_choice.get('type'), 'end_turn')
        self.play(empty, empty_choice)
        self.assertEqual(idle.get_skill('silver_moon_wings').uses_this_battle, 0)
        self.assertIsNone(idle.get_status('银月飞翼'))
