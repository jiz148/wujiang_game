"""R175 formal transformations and Flash on signed standard-AI opportunities."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.hope_emperor_r175 import HopeLightningMark
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class HopeFormsAudit(MirrorCommonAudit):
    ultimate = 'hope_ultimate'
    flash = 'hope_flash'
    lightning = 'hope_lightning_emperor'
    ultimate_name = '希望皇。究极霍普'
    lightning_name = '电光皇。霍普'

    @staticmethod
    def base_stats(actor):
        return tuple(actor.stat(stat) for stat in ('attack', 'defense', 'speed'))

    @staticmethod
    def marks(actor):
        return sum(isinstance(status, HopeLightningMark) for status in actor.statuses)

    def compare(self, battle, actor, code, label, apply):
        self.save_board(battle, actor, label)
        manual = self.skill(actor, code)
        control = apply(battle, manual)
        restored = self.restore()
        chosen, owner = ai.choose_turn_bundle_action(restored, restored.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=control, standard_cast=chosen))
        self.assertEqual({key: chosen.get(key) for key in manual}, manual)
        self.assertEqual(owner.unit_id, actor.unit_id)
        standard = apply(restored, chosen)
        self.assertEqual({k: v for k, v in standard.items() if k != 'cast'},
                         {k: v for k, v in control.items() if k != 'cast'})
        atomic_json(Path('outcome.json'), dict(manual=control, standard=standard))

    def ultimate_changes_name_and_grants_permanent_circle_attack(self):
        actor, east, diagonal, ally, outside = (create_hero(code, side) for code, side in (
            ('excel_r175', 1), ('elite_soldier', 2), ('bard', 2), ('bard', 1), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (east, 6, 5), (diagonal, 4, 4), (ally, 5, 6),
                                  (outside, 7, 7)], (actor, east))
        actor.current_hp, actor.max_health, actor.current_mana = 1, 12, 2
        for unit in (east, diagonal, ally, outside):
            unit.current_mana, unit.current_hp, unit.max_health = 0, 20, 20
        east.base_stats.attack = 9
        self.assertIn('名字改为“希望皇。究极霍普”', actor.raw_skill_text)
        self.assertEqual(self.base_stats(actor), (3, 3, 4))
        actor.mana_points = 9
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill(actor, self.ultimate))
        self.assertEqual((actor.mana_points, actor.name), (9, '希望皇。霍普'))
        actor.mana_points = 10
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()

        def apply(world, payload):
            owner, front, corner, friend, distant = (world.get_unit(u.unit_id) for u in (actor, east, diagonal, ally, outside))
            self.play(world, payload)
            self.assertEqual((owner.name, owner.mana_points, owner.current_mana), (self.ultimate_name, 0, 2))
            self.assertEqual(self.base_stats(owner), (5, 5, 6))
            self.assertTrue(owner.magic_immunity)
            self.assertIsNone(owner.get_status('究级霍普形态').duration)
            owner.mana_points = 10
            with self.assertRaises(core.ActionError):
                world.perform_action(payload)
            self.assertEqual(owner.get_skill(self.ultimate).uses_this_battle, 1)
            owner.mana_points = 2
            self.assertTrue(owner.get_skill(self.flash).can_use(world, owner)[0])
            owner.mana_points = 0

            attack = dict(type='attack', unit_id=owner.unit_id, target_unit_id=front.unit_id,
                          x=front.position.x, y=front.position.y)
            expected = [world.damage_rule.calculate_damage(owner.stat('attack'), u.stat('defense'))
                        for u in (front, corner)]
            self.play(world, attack)
            self.assertEqual([20 - u.current_hp for u in (front, corner)], expected)
            self.assertEqual((friend.current_hp, distant.current_hp, owner.current_hp), (20, 20, 1.5))
            self.advance(world, front)
            self.assertEqual(owner.current_mana, 2)
            incoming = self.skill(front, 'machine_gun', cells=[dict(x=x, y=5) for x in (5, 4, 3)])
            self.assertGreater(world.damage_rule.calculate_damage(front.stat('attack'), owner.stat('defense')), 0)
            self.play(world, incoming)
            self.assertEqual((front.get_skill('machine_gun').uses_this_turn, owner.current_hp), (1, 1.5))
            self.advance(world, owner)
            self.assertEqual((owner.name, owner.current_mana, self.base_stats(owner)), (self.ultimate_name, 3, (5, 5, 6)))
            return dict(cast=payload, name=owner.name, stats=self.base_stats(owner), hit=expected,
                        ally_hp=friend.current_hp, outside_hp=distant.current_hp, owner_hp=owner.current_hp,
                        owner_mana=owner.current_mana, magic_immunity=owner.magic_immunity)

        self.compare(battle, actor, self.ultimate, '10点和两名贴身敌军，变身改变攻守速、普攻与续航', apply)

    def flash_spends_points_stacks_and_expires_at_own_turn_end(self):
        actor, enemy = create_hero('excel_r175', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 6, 5)], (actor, enemy))
        actor.current_mana, enemy.current_mana, enemy.current_hp, enemy.max_health = 0, 0, 20, 20
        actor.mana_points = 10
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill(actor, self.flash))
        self.assertEqual((actor.mana_points, self.marks(actor)), (10, 0))
        self.play(battle, self.skill(actor, self.ultimate))
        actor.mana_points = 1
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill(actor, self.flash))
        self.assertEqual((actor.mana_points, self.marks(actor)), (1, 0))
        actor.mana_points = 4
        actor.get_skill('hope_victory_sword').uses_this_turn = 1
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()

        def apply(world, payload):
            owner, target = (world.get_unit(u.unit_id) for u in (actor, enemy))
            base_attacks, base_moves = owner.attack_actions_per_turn(), owner.normal_move_actions_per_turn()
            attack = dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id,
                          x=target.position.x, y=target.position.y)
            for copies in (1, 2):
                self.play(world, payload)
                self.assertEqual((owner.mana_points, owner.current_mana, self.marks(owner)), (4 - 2 * copies, 0, copies))
                self.assertEqual((owner.attack_actions_per_turn(), owner.normal_move_actions_per_turn()),
                                 (base_attacks + copies, base_moves + copies))
            expected_damage = world.damage_rule.calculate_damage(owner.stat('attack'), target.stat('defense'))
            for y in (4, 5):
                self.play(world, attack)
                self.play(world, dict(type='move', unit_id=owner.unit_id, path=[dict(x=5, y=y)]))
            self.assertEqual((target.current_hp, owner.attacks_used, owner.normal_move_actions_used),
                             (20 - 2 * expected_damage, base_attacks + 2, base_moves + 2))
            with self.assertRaises(core.ActionError):
                world.perform_action(attack)
            with self.assertRaises(core.ActionError):
                world.perform_action(dict(type='move', unit_id=owner.unit_id, x=5, y=4))
            self.advance(world, target)
            self.assertEqual((owner.attack_actions_per_turn(), owner.normal_move_actions_per_turn(), self.marks(owner)),
                             (base_attacks, base_moves, 2))
            self.advance(world, owner)
            self.assertEqual((owner.attacks_used, owner.normal_move_actions_used, self.marks(owner)), (0, 0, 2))
            return dict(cast=payload, spent_points=4, additional_attacks=2, additional_moves=2,
                        remaining_marks=self.marks(owner), target_hp=target.current_hp)

        self.compare(battle, actor, self.flash, '究极霍普已用完本轮普通机会，仍有4点及贴身敌军', apply)

    def lightning_emperor_requires_marks_and_passes_through_enemies(self):
        actor, first, ally, second, outside = (create_hero(code, side) for code, side in (
            ('excel_r175', 1), ('bard', 2), ('bard', 1), ('bard', 2), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (first, 6, 5), (ally, 7, 4), (second, 8, 5),
                                  (outside, 7, 6)], (actor, first))
        actor.current_hp, actor.max_health, actor.current_mana, actor.mana_points = 1, 12, 0, 10
        for unit in (first, ally, second, outside):
            unit.current_mana, unit.current_hp, unit.max_health = 0, 20, 20
        first.current_mana = second.current_mana = 1
        final = self.skill(actor, self.lightning)
        with self.assertRaises(core.ActionError):
            battle.perform_action(final)
        self.play(battle, self.skill(actor, self.ultimate))
        actor.mana_points = 12
        for number in range(6):
            if number == 4:
                with self.assertRaises(core.ActionError):
                    battle.perform_action(final)
                self.assertEqual((actor.name, self.marks(actor)), (self.ultimate_name, 4))
            self.play(battle, self.skill(actor, self.flash))
        self.assertEqual((actor.mana_points, self.marks(actor)), (0, 6))
        self.advance(battle, first)
        self.advance(battle, actor)
        first.current_mana = 1
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        prepared_attack = dict(type='attack', unit_id=actor.unit_id, target_unit_id=first.unit_id,
                               x=first.position.x, y=first.position.y)
        self.play(battle, prepared_attack)
        self.assertEqual(actor.attacks_used, actor.attack_actions_per_turn())
        actor.current_mana = 0
        prepared_skills = [self.skill(actor, code) for code in ('hope_victory_sword', 'harden')]
        self.play(battle, prepared_skills[0])
        self.assertEqual((actor.current_mana, actor.mana_points, actor.get_skill(self.ultimate).uses_this_battle), (1, 1, 1))
        self.play(battle, prepared_skills[1])
        self.assertEqual((actor.current_mana, actor.get_skill('hope_victory_sword').uses_this_turn,
                          actor.get_skill('harden').uses_this_turn), (0, 1, 1))
        self.assertTrue(first.alive)
        self.assertEqual((first.current_mana, second.current_mana), (1, 1))

        def apply(world, payload, *, first_can_protect):
            owner, shielded, friend, target, distant = (world.get_unit(u.unit_id) for u in (actor, first, ally, second, outside))
            mana, points = owner.current_mana, owner.mana_points
            previous_stats = self.base_stats(owner)
            before, shielded_before = owner.current_hp, shielded.current_hp
            self.play(world, payload)
            self.assertEqual((owner.name, self.marks(owner), owner.current_mana, owner.mana_points),
                             (self.lightning_name, 1, mana, points))
            self.assertEqual(self.base_stats(owner), previous_stats)
            self.assertTrue(owner.magic_immunity)
            self.assertTrue(owner.has_status('究级霍普形态'))
            self.assertIsNone(owner.get_status('电光皇形态').duration)
            self.assertEqual(owner.normal_move_actions_per_turn(), int(owner.stat('speed')))
            self.assertTrue(world.unit_passes_through_units(owner))
            owner.mana_points = 2
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(owner, self.flash))
            owner.mana_points = points
            with self.assertRaises(core.ActionError):
                world.perform_action(payload)
            self.assertEqual(owner.get_skill(self.lightning).uses_this_battle, 1)

            def move_through(last):
                return dict(type='move', unit_id=owner.unit_id, path=[dict(x=x, y=5) for x in range(6, last + 1)])

            with self.assertRaises(core.ActionError):
                world.perform_action(move_through(8))
            self.assertEqual((owner.position, owner.normal_move_actions_used), (core.Position(5, 5), 1))
            first_damage = world.damage_rule.calculate_damage(owner.stat('attack'), shielded.stat('defense'))
            self.assertGreater(first_damage, 0)
            world.perform_action(move_through(9))
            if first_can_protect:
                window = world.pending_chain
                self.assertIsNotNone(window)
                self.assertEqual((window.queued_action.display_name, window.queued_action.target_unit_ids, window.current_unit_id()),
                                 ('电光皇穿人', [shielded.unit_id], shielded.unit_id))
                world.perform_action(dict(type='chain_react', unit_id=shielded.unit_id, action_code='protection'))
                self.assertEqual((shielded.current_hp, shielded.current_mana, owner.current_hp), (shielded_before, 0, before))
                first_damage = 0
            else:
                self.assertEqual((shielded.current_hp, shielded.current_mana, owner.current_hp),
                                 (shielded_before - first_damage, 0, before + first_damage))
            window = world.pending_chain
            self.assertIsNotNone(window)
            self.assertEqual((window.queued_action.display_name, window.queued_action.target_unit_ids, window.current_unit_id()),
                             ('电光皇穿人', [target.unit_id], target.unit_id))
            expected_damage = world.damage_rule.calculate_damage(owner.stat('attack'), target.stat('defense'))
            self.play(world, {'type': 'chain_skip'})
            self.assertEqual((owner.position, owner.normal_move_actions_used), (core.Position(9, 5), 2))
            self.assertEqual((target.current_hp, owner.current_hp),
                             (20 - expected_damage, before + first_damage + expected_damage))
            self.assertEqual((friend.current_hp, distant.current_hp), (20, 20))
            return dict(cast=payload, name=owner.name, marks=self.marks(owner), moves=owner.normal_move_actions_per_turn(),
                        first_protected=first_can_protect, first_damage=first_damage,
                        shielded_hp=shielded.current_hp, target_hp=target.current_hp, heal=owner.current_hp - before,
                        landing=owner.position.to_dict())

        self.save_board(battle, actor, '已实用普攻、必胜之剑和变硬，零魔六标记，路径可穿两敌')
        control = apply(battle, final, first_can_protect=True)
        restored = self.restore()
        owner, defender = (restored.get_unit(u.unit_id) for u in (actor, first))
        original_turn = restored.turn_number
        chosen, _ = ai.choose_turn_bundle_action(restored, restored.current_turn_bundle_units(), 'standard')
        preliminary = []
        packet = dict(prepared_attack=prepared_attack, prepared_skills=prepared_skills, manual=control,
                      standard_first=chosen, preliminary=preliminary)
        atomic_json(Path('outcome.json'), packet)
        if chosen.get('skill_code') == 'drain_mana':
            self.assertEqual((chosen.get('type'), chosen.get('unit_id'), chosen.get('target_unit_id')),
                             ('skill', owner.unit_id, defender.unit_id))
            self.assertEqual((owner.current_mana, defender.current_mana, owner.get_skill('drain_mana').mana_cost),
                             (0, 1, 0))
            self.play(restored, chosen)
            preliminary.append(dict(action=chosen, owner_mana=owner.current_mana, defender_mana=defender.current_mana))
            atomic_json(Path('outcome.json'), packet)
            self.assertEqual((defender.current_mana, owner.current_mana, self.marks(owner), restored.turn_number),
                             (0, 1, 6, original_turn))
            chosen, _ = ai.choose_turn_bundle_action(restored, restored.current_turn_bundle_units(), 'standard')
        packet['standard_cast'] = chosen
        atomic_json(Path('outcome.json'), packet)
        self.assertEqual({key: chosen.get(key) for key in final}, final)
        standard = apply(restored, chosen, first_can_protect=not preliminary)
        self.assertEqual(restored.turn_number, original_turn)
        self.assertEqual({key: standard[key] for key in ('name', 'marks', 'moves', 'target_hp', 'landing')},
                         {key: control[key] for key in ('name', 'marks', 'moves', 'target_hp', 'landing')})
        self.assertLessEqual(standard['shielded_hp'], control['shielded_hp'])
        self.assertGreaterEqual(standard['heal'], control['heal'])
        packet['standard'] = standard
        atomic_json(Path('outcome.json'), packet)
