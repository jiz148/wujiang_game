"""R199: native damage, responses, pursuit and stat sacrifices."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import BlockCounterTrait, PassiveEvasionSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ProudOgreRuleTests(GreatGodChoices):
    @staticmethod
    def skill(source, code, **payload):
        return dict(type='skill', unit_id=source.unit_id, skill_code=code, **payload)

    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def test_real_defeat_resets_expended_eye_and_resources_after_nonlethal_lifesteal(self):
        ogre = create_hero('excel_r199', 1)
        guarded, prey, other_prey = [create_hero('bard', 2) for _ in range(3)]
        ally = create_hero('bard', 1)
        battle = self.make_board([(ogre, 4, 4), (guarded, 5, 4), (prey, 4, 3), (ally, 12, 8),
                                  (other_prey, 5, 6)], (ogre, guarded, prey, ally, other_prey))
        battle.add_unit(create_hero('bard', 2), core.Position(15, 15))
        guarded.current_mana = prey.current_mana = 0
        guarded.current_hp = guarded.max_health = 10
        prey.current_hp = 0.25
        ogre.current_hp = 0.25
        eye = ogre.get_skill('ogre_eye')
        eye_use = self.skill(ogre, eye.code, target_unit_id=guarded.unit_id)
        other_eye = self.skill(ogre, eye.code, target_unit_id=prey.unit_id)
        self.play(battle, eye_use)
        self.assertEqual((eye.uses_this_battle, guarded.get_status('食人魔魔眼封技').duration), (1, 3))
        guarded.shields = 1
        self.play(battle, self.attack(ogre, guarded))
        self.assertEqual((guarded.current_hp, guarded.total_shields(), ogre.current_hp), (10, 0, 0.25))
        self.assertEqual(ogre.stat('defense'), 4)

        self.advance(battle, ogre)
        before = ogre.current_hp
        self.play(battle, self.attack(ogre, guarded))
        self.assertEqual((guarded.current_hp, ogre.current_hp), (9.5, before + 0.25))
        self.assertEqual((eye.uses_this_battle, ogre.stat('defense')), (1, 4))
        summon = self.skill(ogre, 'ogre_call', option_code='mana', target_unit_id=ally.unit_id)
        battle.perform_action(summon)
        self.assertIn('4,5', battle.pending_damage_choice['options'])
        self.play(battle, dict(type='damage_choice', unit_id=ogre.unit_id, target_unit_id='4,5'))
        self.assertEqual((ally.position, ogre.max_mana()), (core.Position(4, 5), 4))
        self.advance(battle, ally)
        other_prey.current_hp, other_prey.shields, other_prey.current_mana = 0.125, 0, 0
        prior = ogre.current_hp, ogre.current_mana
        self.play(battle, self.attack(ally, other_prey))
        self.assertNotIn(other_prey.unit_id, battle.units)
        self.assertEqual((eye.uses_this_battle, ogre.stat('defense'), (ogre.current_hp, ogre.current_mana)), (1, 4, prior))
        self.advance(battle, ogre)
        with self.assertRaises(core.ActionError):
            battle.perform_action(other_eye)

        ogre.current_hp, ogre.current_mana = 0.25, 0
        prey.current_hp, prey.current_mana, prey.shields = 0.125, 0, 0
        action = self.attack(ogre, prey)
        count = len(battle.all_units())
        wall, cpu = perf_counter(), process_time()
        self.play(battle, action)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertNotIn(prey.unit_id, battle.units)
        self.assertIn(guarded.unit_id, battle.units)
        self.assertEqual((eye.uses_this_battle, eye.cooldown_remaining, ogre.stat('defense'),
                          ogre.current_hp, ogre.current_mana, ogre.max_mana()), (0, 0, 5, ogre.max_health, 4, 4))
        self.play(battle, eye_use)
        locks = [status.duration for status in guarded.statuses if status.name == '食人魔魔眼封技']
        self.assertEqual((eye.uses_this_battle, max(locks)), (1, 3))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=count, action=action,
                    choice=action, samples_wall_cpu_ms=[elapsed], verified_components=['ProudOgreVictoryTrait'],
                    selection='真实本人普攻击破，魔眼恢复可用，守加一且血魔补到当前上限'))

    def test_onslaught_offers_three_actual_responses_and_lifesteals_on_each_damage(self):
        ogre, defender, distant = [create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 2), ('bard', 2))]
        defender.traits.append(BlockCounterTrait().bind(defender))
        battle = self.make_board([(ogre, 4, 4), (defender, 5, 4), (distant, 6, 4)], (ogre, defender, distant))
        ogre.current_hp, ogre.max_health = 1, 10
        defender.current_hp = defender.max_health = 10
        defender.current_mana, defender.base_stats.defense = 0, 3
        distant.current_mana, distant.current_hp = 0, 1
        action = self.skill(ogre, 'ogre_onslaught', x=5, y=4, direction={'dx': 1, 'dy': 0})
        battle.perform_action(action)
        stages = []
        declaration_windows = []
        for _ in range(24):
            window = battle.pending_chain
            if window is None:
                break
            queued = window.queued_action
            if queued.payload.get('effect_code') != 'ogre_onslaught_hit':
                declaration_windows.append(queued.display_name)
                battle.perform_action({'type': 'chain_skip'})
                continue
            self.assertEqual(window.current_unit_id(), defender.unit_id)
            self.assertEqual(queued.target_cells, [core.Position(5, 4)])
            self.assertIn('block', {option.action_code for option in window.options_by_unit[defender.unit_id]})
            hp, ogre_hp = defender.current_hp, ogre.current_hp
            battle.perform_action(dict(type='chain_react', unit_id=defender.unit_id, action_code='block'))
            stages.append(dict(segment=queued.payload['segment_index'], defender=defender.current_hp,
                               ogre=ogre.current_hp, before=hp, ogre_before=ogre_hp))
        atomic_json(Path('outcome.json'), dict(declaration_windows=declaration_windows, stages=stages))
        self.assertIsNone(battle.pending_chain)
        self.assertEqual(declaration_windows, [])
        self.assertEqual([stage['segment'] for stage in stages], [1, 2, 3])
        self.assertEqual([stage['defender'] for stage in stages], [9.5, 9, 8.5])
        self.assertEqual([stage['ogre'] for stage in stages], [1.25, 1.5, 1.75])
        self.assertEqual((distant.current_hp, ogre.attacks_used), (1, 0))
        cooldown = ogre.get_skill('ogre_onslaught')
        self.assertEqual(cooldown.cooldown_remaining, 2)
        self.advance(battle, ogre)
        self.assertEqual(cooldown.cooldown_remaining, 1)
        with self.assertRaises(core.ActionError):
            battle.perform_action(action)
        self.advance(battle, ogre)
        self.assertTrue(cooldown.can_use(battle, ogre, action)[0])

    def test_lasso_follows_paid_evasion_beyond_range_then_releases_next_turn(self):
        ogre, target = create_hero('excel_r199', 1), create_hero('bard', 2)
        target.skills.append(PassiveEvasionSkill().bind(target))
        battle = self.make_board([(ogre, 4, 4), (target, 5, 4)], (ogre, target))
        target.current_mana, target.shields = 0.5, 1
        target.current_hp = target.max_health = 10
        lasso = ogre.get_skill('ogre_tripwire')
        command = self.skill(ogre, lasso.code, target_unit_id=target.unit_id)
        battle.perform_action(command)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), target.unit_id)
        self.assertIn('evasion', {item.action_code for item in battle.pending_chain.options_by_unit[target.unit_id]})
        self.play(battle, dict(type='chain_react', unit_id=target.unit_id, action_code='evasion', x=6, y=4))
        self.assertEqual((target.position, target.current_mana, target.total_shields(), target.current_hp,
                          lasso.cooldown_remaining), (core.Position(6, 4), 0, 0, 10, 3))
        self.assertEqual(target.get_skill('evasion').uses_this_battle, 1)
        self.assertEqual(target.get_status('绊马索禁移').duration, 1)
        self.assertFalse(battle.unit_target_in_range_and_line(ogre, target, ogre.targeting_range()))

        self.advance(battle, target)
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=target.unit_id, x=7, y=4))
        self.advance(battle, ogre)
        self.assertIsNone(target.get_status('绊马索禁移'))
        self.play(battle, dict(type='move', unit_id=ogre.unit_id, x=5, y=4))
        self.assertEqual(lasso.cooldown_remaining, 2)
        with self.assertRaises(core.ActionError):
            battle.perform_action(command)
        self.advance(battle, ogre)
        self.assertEqual(lasso.cooldown_remaining, 1)
        with self.assertRaises(core.ActionError):
            battle.perform_action(command)
        self.advance(battle, ogre)
        self.assertEqual(lasso.cooldown_remaining, 0)
        self.play(battle, command)
        self.assertIsNotNone(target.get_status('绊马索禁移'))

    def test_call_pays_only_after_legal_placement_and_persists_at_the_confirmed_floors(self):
        ogre, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 1), ('bard', 2)))
        battle = self.make_board([(ogre, 5, 5), (ally, 12, 8), (enemy, 10, 4)], (ogre, enemy, ally))
        ogre.current_mana = 2
        battle.blocked_cells.add((5, 4))
        summon = ogre.get_skill('ogre_call')

        def declaration(stat):
            return self.skill(ogre, summon.code, option_code=stat, target_unit_id=ally.unit_id)

        def place(stat, cell):
            old_stat, old_position, old_mana = ogre.stat(stat), ally.position, ogre.current_mana
            battle.perform_action(declaration(stat))
            for _ in range(10):
                if battle.pending_chain is None:
                    break
                battle.perform_action({'type': 'chain_skip'})
            prompt = battle.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual(prompt['kind'], 'required_placement')
            self.assertIn(cell, prompt['options'])
            self.assertNotIn('5,4', prompt['options'])
            self.assertEqual((ogre.stat(stat), ally.position, ogre.current_mana),
                             (old_stat, old_position, old_mana))
            with self.assertRaises(core.ActionError):
                battle.perform_action(dict(type='damage_choice', unit_id=ogre.unit_id, target_unit_id='5,4'))
            self.assertEqual((ogre.stat(stat), ally.position, ogre.current_mana),
                             (old_stat, old_position, old_mana))
            self.play(battle, dict(type='damage_choice', unit_id=ogre.unit_id, target_unit_id=cell))
            self.assertEqual(ally.position, core.Position(*(int(part) for part in cell.split(','))))
            self.assertEqual(ogre.stat(stat), old_stat - 1)

        with self.assertRaises(core.ActionError):
            battle.perform_action(declaration('attack_range'))
        from wujiang.tactical.heroes.common import StatModifierStatus
        ogre.add_status(StatModifierStatus('审计范+1', range_delta=1), source=ogre)
        self.assertEqual(ogre.targeting_range(), 2)
        place('attack_range', '6,5')
        with self.assertRaises(core.ActionError):
            battle.perform_action(declaration('attack_range'))
        for cell in ('4,5', '6,5', '4,5'):
            place('defense', cell)
        self.assertEqual(ogre.stat('defense'), 1)
        with self.assertRaises(core.ActionError):
            battle.perform_action(declaration('defense'))
        for index, new_cap in enumerate((4, 3, 2, 1, 0)):
            place('mana', '6,5' if index % 2 == 0 else '4,5')
            self.assertEqual((ogre.max_mana(), ogre.current_mana), (new_cap, min(2, new_cap)))
        with self.assertRaises(core.ActionError):
            battle.perform_action(declaration('mana'))
        for stat, destinations in (('attack', ('4,5', '6,5', '4,5')), ('speed', ('6,5', '4,5'))):
            for cell in destinations:
                place(stat, cell)
            self.assertEqual(ogre.stat(stat), 1)
            with self.assertRaises(core.ActionError):
                battle.perform_action(declaration(stat))
        self.advance(battle, ogre)
        self.assertEqual((ogre.stat('defense'), ogre.max_mana(), ogre.current_mana), (1, 0, 0))
        self.assertEqual((ogre.stat('attack'), ogre.stat('speed'), ogre.targeting_range()), (1, 1, 1))

    def test_call_does_not_charge_when_actual_movement_is_cancelled(self):
        ogre, ally, wisp = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 1), ('excel_r353', 2)))
        battle = self.make_board([(ogre, 5, 5), (ally, 10, 5), (wisp, 10, 4)], (wisp, ogre, ally))
        ogre.current_mana = ally.current_mana = 0
        self.play(battle, self.skill(wisp, 'poltergeist'))
        self.assertIsNotNone(ally.get_status('骚灵现象'))
        self.advance(battle, ogre)
        choice = dict(type='damage_choice', unit_id=ogre.unit_id, target_unit_id='6,5')
        origin, defense = ally.position, ogre.stat('defense')
        random.seed(1)
        battle.perform_action(self.skill(ogre, 'ogre_call', option_code='defense', target_unit_id=ally.unit_id))
        for _ in range(10):
            if battle.pending_chain is None:
                break
            battle.perform_action({'type': 'chain_skip'})
        self.assertIn('6,5', battle.pending_damage_choice['options'])
        self.play(battle, choice)
        self.assertEqual(ally.position, origin)
        self.assertTrue(any('骚灵移动判定：失败' in log for log in battle.logs))
        self.assertEqual(ogre.stat('defense'), defense)

    def test_hormone_paid_stacks_survive_turn_and_extend_a_real_move(self):
        ogre, enemy = create_hero('excel_r199', 1), create_hero('bard', 2)
        battle = self.make_board([(ogre, 2, 3), (enemy, 11, 3)], (ogre, enemy))
        ogre.current_mana = 5
        hormone = self.skill(ogre, 'ogre_hormone')
        self.assertEqual(ogre.stat('speed'), 3)
        for completed in (1, 2, 3):
            self.play(battle, hormone)
            self.assertEqual((ogre.stat('speed'), ogre.current_mana),
                             (3 + completed, 5 - 1.5 * completed))
        with self.assertRaises(core.ActionError):
            battle.perform_action(hormone)
        self.play(battle, dict(type='move', unit_id=ogre.unit_id, x=8, y=3))
        self.assertEqual((ogre.position, ogre.normal_move_steps_used), (core.Position(8, 3), 6))
        self.advance(battle, ogre)
        self.assertEqual(ogre.stat('speed'), 6)
        self.assertEqual(sum(status.name == '激素增速' and status.duration is None
                             for status in ogre.statuses), 3)

    def test_eye_prevents_named_skills_for_three_owner_turns_without_disabling_basic_actions(self):
        from wujiang.tactical.heroes.common import ShensuSkill

        ogre, defender = create_hero('excel_r199', 1), create_hero('bard', 2)
        defender.skills.append(PassiveEvasionSkill().bind(defender))
        defender.skills.append(ShensuSkill().bind(defender))
        defender.traits.append(BlockCounterTrait().bind(defender))
        battle = self.make_board([(ogre, 4, 4), (defender, 5, 4)], (ogre, defender))
        defender.current_mana, defender.shields = 4, 1
        ogre.current_hp = ogre.max_health = defender.current_hp = defender.max_health = 10
        command = self.skill(ogre, 'ogre_eye', target_unit_id=defender.unit_id)
        self.play(battle, command)
        self.assertEqual((defender.current_hp, defender.total_shields()), (10, 0))
        battle.perform_action(self.attack(ogre, defender))
        self.assertEqual(battle.pending_chain.current_unit_id(), defender.unit_id)
        allowed = {option.action_code for option in battle.pending_chain.options_by_unit[defender.unit_id]}
        self.assertIn('block', allowed)
        self.assertNotIn('evasion', allowed)
        self.play(battle, dict(type='chain_react', unit_id=defender.unit_id, action_code='block'))

        shensu = self.skill(defender, 'shensu')
        lock_name = '食人魔魔眼封技'
        for remaining in (3, 2, 1):
            self.advance(battle, defender)
            self.assertEqual(defender.get_status(lock_name).duration, remaining)
            with self.assertRaises(core.ActionError):
                battle.perform_action(shensu)
            if remaining == 3:
                self.play(battle, dict(type='move', unit_id=defender.unit_id, x=6, y=4))
                self.assertEqual(defender.position, core.Position(6, 4))
                self.play(battle, self.attack(defender, ogre))
                self.assertLess(ogre.current_hp, 10)
        self.advance(battle, defender)
        self.assertIsNone(defender.get_status(lock_name))
        self.play(battle, shensu)
        self.assertEqual(defender.get_skill('shensu').uses_this_turn, 1)

    def test_eye_resolves_on_the_real_old_cell_entrant_after_native_mercury_swap(self):
        ogre, original, mercury = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 2), ('excel_r281', 2)))
        old_cell, landing = core.Position(5, 4), core.Position(5, 5)
        battle = self.make_board([(ogre, 4, 4), (original, 5, 4), (mercury, 6, 5)],
                                 (ogre, original, mercury))
        original.current_mana, mercury.current_mana = 0, 1
        for unit in (original, mercury):
            unit.current_hp = unit.max_health = 10
            unit.shields = 1
        eye = self.skill(ogre, 'ogre_eye', target_unit_id=original.unit_id)
        battle.perform_action(eye)
        for _ in range(12):
            window = battle.pending_chain
            self.assertIsNotNone(window)
            if window.current_unit_id() == mercury.unit_id:
                break
            battle.perform_action({'type': 'chain_skip'})
        else:
            self.fail('防御水银未获得魔眼的真实连锁窗口')
        self.assertEqual(window.queued_action.target_cells, [old_cell])
        self.assertIn('mercury_defense', {option.action_code
                                        for option in window.options_by_unit[mercury.unit_id]})
        battle.perform_action(dict(type='chain_react', unit_id=mercury.unit_id, action_code='mercury_defense'))
        for kind, value in (('required_unit_selection', original.unit_id), ('required_placement', '5,5')):
            for _ in range(12):
                if battle.pending_damage_choice is not None or battle.pending_chain is None:
                    break
                battle.perform_action({'type': 'chain_skip'})
            prompt = battle.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id']), (kind, mercury.unit_id))
            self.assertIn(value, prompt['options'])
            battle.perform_action(dict(type='damage_choice', unit_id=mercury.unit_id, target_unit_id=value))
        self.settle(battle)
        self.assertEqual((original.position, mercury.position), (landing, old_cell))
        self.assertTrue(battle.unit_target_in_range_and_line(ogre, original, ogre.targeting_range()))
        lock = '食人魔魔眼封技'
        atomic_json(Path('outcome.json'), dict(action=eye, old_cell=old_cell.to_dict(), landing=landing.to_dict(),
                    original=dict(hp=original.current_hp, shields=original.total_shields(),
                                  locked=original.has_status(lock)),
                    entrant=dict(hp=mercury.current_hp, shields=mercury.total_shields(),
                                 locked=mercury.has_status(lock))))
        self.assertEqual((original.current_hp, original.total_shields(), original.has_status(lock)), (10, 1, False))
        self.assertEqual((mercury.current_hp, mercury.total_shields(), mercury.get_status(lock).duration), (10, 0, 3))
        self.assertEqual(ogre.get_skill('ogre_eye').uses_this_battle, 1)

    def test_onslaught_uses_one_selected_cell_at_current_range_two(self):
        ogre = create_hero('excel_r199', 1)
        near, far, beyond = [create_hero('bard', 2) for _ in range(3)]
        puppet = create_hero('excel_r343', 1)
        battle = self.make_board([(ogre, 4, 4), (near, 5, 4), (far, 6, 4), (beyond, 7, 4),
                                  (puppet, 4, 5)], (puppet, ogre, near))
        self.assertEqual(ogre.targeting_range(), 1)
        equipment = self.skill(puppet, 'puppet_equip', target_unit_id=ogre.unit_id)
        self.play(battle, equipment)
        self.assertEqual(puppet.equipped_to_id, ogre.unit_id)
        if battle.current_turn_unit() is not ogre:
            self.advance(battle, ogre)
        for unit in (near, far, beyond):
            unit.current_hp = unit.max_health = 10
            unit.base_stats.defense, unit.current_mana = 3, 0

        self.assertEqual((ogre.base_stats.attack_range, ogre.targeting_range()), (1, 2))
        self.assertTrue(battle.unit_target_in_range_and_line(ogre, far, ogre.targeting_range()))
        self.assertFalse(battle.unit_target_in_range_and_line(ogre, beyond, ogre.targeting_range()))
        skill = ogre.get_skill('ogre_onslaught')

        command = self.skill(ogre, skill.code, x=6, y=4, direction={'dx': 1, 'dy': 0})
        initial_preview = skill.preview(battle, ogre)
        declared = battle.build_queued_action(command)
        try:
            battle.build_queued_action(dict(command, x=7))
        except core.ActionError:
            out_of_range_rejected = True
        else:
            out_of_range_rejected = False
        self.play(battle, command)
        hp = [unit.current_hp for unit in (near, far, beyond)]
        atomic_json(Path('outcome.json'), dict(action=command, equipment=equipment, received_range=ogre.targeting_range(),
                    declared_cells=[cell.to_dict() for cell in declared.target_cells],
                    preview=initial_preview, hp=hp, out_of_range_rejected=out_of_range_rejected))
        self.assertEqual(hp, [10, 7, 10])
        self.assertEqual(declared.target_cells, [core.Position(6, 4)])
        self.assertIn(dict(x=6, y=4), initial_preview['cells'])
        self.assertNotIn(dict(x=7, y=4), initial_preview['cells'])
        self.assertTrue(out_of_range_rejected)
        self.assertEqual((skill.cooldown_remaining, ogre.attacks_used), (2, 0))

    def test_tripwire_respects_real_magic_immunity_and_locks_only_ordinary_movement(self):
        ogre, priest = create_hero('excel_r199', 1), create_hero('bard', 2)
        board = self.make_board([(ogre, 4, 4), (priest, 5, 4)], (priest, ogre))
        priest.current_mana = 2
        self.play(board, self.skill(priest, 'baptism', target_unit_id=priest.unit_id))
        self.advance(board, ogre)
        self.assertTrue(priest.magic_immunity)
        priest.shields = 1
        before = priest.current_hp
        self.play(board, self.skill(ogre, 'ogre_tripwire', target_unit_id=priest.unit_id))
        self.assertEqual((priest.current_hp, priest.total_shields(), priest.get_status('绊马索禁移')),
                         (before, 1, None))

        ogre, jumper = (create_hero('excel_r199', side) for side in (1, 2))
        board = self.make_board([(ogre, 4, 4), (jumper, 5, 4)], (ogre, jumper))
        self.play(board, self.skill(ogre, 'ogre_tripwire', target_unit_id=jumper.unit_id))
        self.assertIsNotNone(jumper.get_status('绊马索禁移'))
        self.advance(board, jumper)
        jumper.current_mana = 1
        with self.assertRaises(core.ActionError):
            board.perform_action(dict(type='move', unit_id=jumper.unit_id, x=6, y=4))
        self.play(board, self.skill(jumper, 'fly_leap', x=8, y=4))
        self.assertEqual((jumper.position, jumper.current_mana, jumper.normal_move_actions_used),
                         (core.Position(8, 4), 0, 0))
        self.assertIsNotNone(jumper.get_status('绊马索禁移'))
        with self.assertRaises(core.ActionError):
            board.perform_action(dict(type='move', unit_id=jumper.unit_id, x=9, y=4))
        self.advance(board, jumper)
        self.assertIsNone(jumper.get_status('绊马索禁移'))
        self.play(board, dict(type='move', unit_id=jumper.unit_id, x=9, y=4))
        self.assertEqual(jumper.position, core.Position(9, 4))

    def test_onslaught_rechecks_original_cell_after_a_real_second_segment_evasion(self):
        ogre, defender = create_hero('excel_r199', 1), create_hero('excel_r162', 2)
        old_cell, landing = core.Position(5, 4), core.Position(6, 4)
        board = self.make_board([(ogre, 4, 4), (defender, 5, 4)], (ogre, defender))
        ogre.current_hp = 0.25
        defender.current_hp = defender.max_health = 10
        defender.current_mana = 0.5
        command = self.skill(ogre, 'ogre_onslaught', x=5, y=4, direction={'dx': 1, 'dy': 0})
        board.perform_action(command)

        def hit_window(index):
            window = board.pending_chain
            self.assertIsNotNone(window)
            self.assertEqual((window.queued_action.payload.get('effect_code'),
                              window.queued_action.payload.get('segment_index'),
                              window.queued_action.target_cells,
                              window.current_unit_id()),
                             ('ogre_onslaught_hit', index, [old_cell], defender.unit_id))
            self.assertIn('evasion', {item.action_code for item in window.options_by_unit[defender.unit_id]})

        hit_window(1)
        board.perform_action(dict(type='chain_skip'))
        self.assertEqual((defender.current_hp, ogre.current_hp), (9, 0.5))
        hit_window(2)
        evasion = dict(type='chain_react', unit_id=defender.unit_id, action_code='evasion', **landing.to_dict())
        self.play(board, evasion)
        self.assertEqual((defender.position, defender.current_hp, defender.current_mana, ogre.current_hp),
                         (landing, 9, 0, 0.5))
        self.assertIsNone(board.unit_at(old_cell))
        self.assertIsNone(board.pending_chain)
        self.assertFalse(board.pending_followup_actions)
        self.assertEqual((defender.get_skill('evasion').uses_this_battle, ogre.attacks_used,
                          ogre.get_skill('ogre_onslaught').cooldown_remaining), (1, 0, 2))
        atomic_json(Path('outcome.json'), dict(onslaught=command, evasion=evasion, vacated_cell=old_cell.to_dict(),
                    defender_hp_after_first_and_after_sequence=defender.current_hp, lifesteal=ogre.current_hp - 0.25))

    def test_call_checks_all_nine_cells_before_moving_a_real_large_ally(self):
        ogre, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('excel_r197', 1), ('bard', 2)))
        board = self.make_board([(ogre, 5, 5), (ally, 11, 8), (enemy, 12, 5)], (ogre, enemy, ally))
        source_cell, blocked, landing = core.Position(11, 8), core.Position(6, 4), core.Position(6, 5)
        board.blocked_cells.add((8, 4))
        self.assertEqual(len(board.unit_cells(ally)), 9)
        self.assertIn(core.Position(8, 4), board.unit_cells_at(ally, blocked))
        self.assertNotIn(core.Position(8, 4), board.unit_cells_at(ally, landing))
        declaration = self.skill(ogre, 'ogre_call', option_code='defense', target_unit_id=ally.unit_id)
        board.perform_action(declaration)
        for _ in range(8):
            if board.pending_chain is None:
                break
            board.perform_action({'type': 'chain_skip'})
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt['kind'], 'required_placement')
        self.assertNotIn('6,4', prompt['options'])
        self.assertIn('6,5', prompt['options'])
        with self.assertRaises(core.ActionError):
            board.perform_action(dict(type='damage_choice', unit_id=ogre.unit_id, target_unit_id='6,4'))
        self.assertEqual((ally.position, ogre.stat('defense')), (source_cell, 4))
        self.assertIsNotNone(board.pending_damage_choice)
        self.play(board, dict(type='damage_choice', unit_id=ogre.unit_id, target_unit_id='6,5'))
        cells = {core.Position(x, y) for x in (6, 7, 8) for y in (5, 6, 7)}
        self.assertEqual((ally.position, ogre.stat('defense')), (landing, 3))
        self.assertEqual(set(board.unit_cells(ally)), cells)
        self.assertFalse(cells.intersection(board.unit_cells(ogre)))
