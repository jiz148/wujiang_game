"""R181's native shield pressure and local Castle defense in actual combat."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_spear_left_traits import SpearLeftTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class IroTraitsAudit(SpearLeftTraitsAudit):
    def basic_pair(self, attack, defense, *, shields=2, evader=False):
        actor = create_hero('excel_r181', 1)
        target = create_hero('excel_r164' if evader else 'bard', 2)
        board = self.make_board([(actor, 5, 5), (target, 6, 5)], (actor, target))
        target.base_stats.attack, target.base_stats.defense = attack, defense
        target.max_health = target.current_hp = 2
        target.shields, target.current_mana = shields, int(evader)
        return board, actor, target

    def exact_attack_and_defense_thresholds_control_real_shield_damage(self):
        cases = (
            ('full', 4, 3, 2, (True, False), 1, 1),
            ('half', 3, 4, 2, (False, True), 1.75, 1),
            ('both', 3, 3, 2, (True, True), 1, 1),
            ('both_equal', 4, 4, 2, (False, False), 2, 1),
            ('both_higher', 5, 5, 2, (False, False), 2, 1),
            ('half_without_shield', 3, 4, 0, (False, True), 1.5, 0),
        )
        observed = {}
        for name, attack, defense, shields, flags, hp_after, shields_after in cases:
            with self.subTest(case=name):
                board, actor, target = self.basic_pair(attack, defense, shields=shields)
                strike = self.attack(actor, target)
                data = board.build_queued_action(strike).payload
                actual_flags = data.get('ignore_shield', False), data.get('half_ignore_shield', False)
                self.assertEqual((actor.stat('attack'), target.stat('attack'), target.stat('defense')), (4, attack, defense))
                self.assertEqual(actual_flags, flags)
                self.play(board, strike)
                observed[name] = dict(flags=actual_flags, hp=target.current_hp, shields=target.total_shields())
                atomic_json(Path('outcome.json'), observed)
                self.assertEqual((target.current_hp, target.total_shields(), actor.attacks_used), (hp_after, shields_after, 1))

        board, actor, target = self.basic_pair(3, 3, shields=1)
        skill = self.skill(actor, 'pierce', cells=[dict(x=x, y=5) for x in (6, 7)])
        mana = actor.current_mana
        self.play(board, skill)
        self.assertEqual((target.current_hp, target.total_shields(), actor.current_mana, actor.attacks_used),
                         (2, 0, mana - 1.5, 0))
        observed['paid_skill'] = dict(action=skill, hp=target.current_hp, shields=target.total_shields())
        atomic_json(Path('outcome.json'), observed)

    def only_actual_piercing_opens_evasion_and_target_can_actually_escape(self):
        observed = {}
        for name, attack, defense in (('plain', 4, 4), ('full', 4, 3), ('half', 3, 4)):
            with self.subTest(case=name):
                board, actor, target = self.basic_pair(attack, defense, shields=1, evader=True)
                strike = self.attack(actor, target)
                board.perform_action(strike)
                if name == 'plain':
                    self.assertIsNone(board.pending_chain)
                    self.assertEqual((target.position, target.current_hp, target.total_shields(), target.current_mana),
                                     (core.Position(6, 5), 2, 0, 1))
                else:
                    self.assertIsNotNone(board.pending_chain)
                    self.assertEqual(board.pending_chain.current_unit_id(), target.unit_id)
                    self.assertIn('evasion', [row['action_code'] for row in board.reaction_snapshot_for(target)['actions']])
                    self.play(board, dict(type='chain_react', unit_id=target.unit_id, action_code='evasion', x=7, y=5))
                    self.assertEqual((target.position, target.current_hp, target.total_shields(), target.current_mana),
                                     (core.Position(7, 5), 2, 1, 0.5))
                observed[name] = dict(incoming=strike, position=target.position.to_dict(), hp=target.current_hp,
                                      shields=target.total_shields(), mana=target.current_mana)
        atomic_json(Path('outcome.json'), observed)

    def one_piercing_choice(self, *, full):
        actor, target, decoy = [create_hero(code, side) for code, side in (
            ('excel_r181', 1), ('bard', 2), ('bard', 2))]
        board = self.make_board([(actor, 5, 5), (target, 6, 5), (decoy, 4, 5)], (actor, target, decoy))
        actor.current_mana, actor.cannot_move = 0, True
        actor.get_skill('iro_eye').cooldown_remaining = 2
        target.base_stats.attack, target.base_stats.defense = (4, 3) if full else (3, 4)
        target.current_hp = 0.75 if full else 0.25
        decoy.base_stats.attack = decoy.base_stats.defense = 4
        decoy.current_hp = 0.25
        for unit in (target, decoy):
            unit.shields, unit.current_mana = 1, 0
        self.save_board(board, actor, '30单位两名带盾敌人，只有满足破盾条件的那一击能结束对手')
        worse = self.restore()
        self.play(worse, self.attack(actor, decoy))
        stopped = worse.get_unit(decoy.unit_id)
        self.assertEqual((stopped.current_hp, stopped.total_shields()), (0.25, 0))
        self.assertIn(target.unit_id, worse.units)
        hand = self.attack(actor, target)

        def actual(world, choice):
            owner = world.get_unit(actor.unit_id)
            self.assertEqual((choice.get('type'), choice.get('target_unit_id')), ('attack', target.unit_id))
            self.play(world, choice)
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual((world.get_unit(decoy.unit_id).total_shields(), owner.attacks_used), (1, 1))

        actual(board, hand)
        trial = self.restore()
        owner = trial.get_unit(actor.unit_id)
        units = len(trial.all_units())
        wall, cpu = perf_counter(), process_time()
        chosen, candidates = self.standard_turn(trial, owner)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(hand=hand, standard=chosen, plain_shielded_hp=stopped.current_hp,
                    plain_shield_after=stopped.total_shields(), intended_target=target.unit_id))
        self.assertGreaterEqual(candidates, 2)
        actual(trial, chosen)
        component = 'IroFullPierceTrait' if full else 'IroHalfPierceTrait'
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units, candidates=candidates,
                    seed=self.audit_spec['seed'], choice=chosen, verified_components=[component],
                    samples_wall_cpu_ms=[elapsed], selection='标准AI实选条件破盾，击破原本受普通盾保护的敌人'))

    def standard_prefers_the_real_full_pierce_kill(self):
        self.one_piercing_choice(full=True)

    def standard_prefers_the_real_half_pierce_kill(self):
        self.one_piercing_choice(full=False)

    def moving_castle_changes_six_step_access_and_blocks_only_the_spell(self):
        actor, enemy, castle = [create_hero(code, side) for code, side in (
            ('excel_r181', 1), ('excel_r164', 2), ('excel_r177', 1))]
        board = self.make_board([(actor, 5, 4), (enemy, 4, 9), (castle, 10, 5)], (actor, enemy, castle))
        self.trim_background(board)
        self.assertTrue(board.unit_in_weather('紫炎的霞城', actor))
        self.assertEqual((actor.stat('speed'), actor.magic_immunity), (6, True))
        self.play(board, self.move(actor, 5, 10))
        self.assertEqual((actor.position, actor.normal_move_steps_used), (core.Position(5, 10), 6))
        self.assertTrue(board.unit_in_weather('紫炎的霞城', actor))
        actor.max_health, actor.current_hp, actor.current_mana = 3, 3, 0
        self.advance(board, enemy)
        enemy.base_stats.attack = 6
        enemy.current_mana = 2
        spell = self.skill(enemy, 'pierce', cells=[dict(x=5, y=y) for y in (9, 10)])
        self.assertIn(actor.unit_id, board.build_queued_action(spell).target_unit_ids)
        self.save_board(board, actor, '30单位，真实紫炎霞城角落，敌方正式穿刺原能命中伊郎')
        wall, cpu = perf_counter(), process_time()
        self.play(board, spell)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((actor.current_hp, enemy.current_mana), (3, 0.5))
        ordinary = self.attack(enemy, actor)
        self.play(board, ordinary)
        self.assertEqual((actor.current_hp, actor.magic_immunity), (2, True))

        self.advance(board, castle)
        mount = board.mounted_unit_for(castle)
        self.assertIsNotNone(mount)
        self.play(board, self.move(mount, 11, 5))
        self.assertEqual(castle.position, core.Position(11, 5))
        self.assertFalse(board.unit_in_weather('紫炎的霞城', actor))
        self.assertEqual((actor.stat('speed'), actor.magic_immunity), (4, False))
        self.advance(board, actor)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(actor, 0, 10))
        self.assertEqual((actor.position, actor.normal_move_steps_used), (core.Position(5, 10), 0))
        self.advance(board, enemy)
        enemy.current_mana = 2
        self.play(board, spell)
        self.assertEqual((actor.current_hp, enemy.current_mana), (1, 0.5))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], choice=spell, verified_components=['IroPurpleWeatherTrait'],
                    samples_wall_cpu_ms=[elapsed], selection='真实霞城角落魔免自动结算，负向局面用同一穿刺对照'))
        atomic_json(Path('outcome.json'), dict(spell=spell, ordinary=ordinary, hp_inside_after_spell=3,
                    hp_inside_after_basic=2, hp_outside_after_spell=actor.current_hp, speed=[6, 4]))
