"""Lev's inherited skills through formal actions and unrestricted standard AI."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LevCommon(GoldHornAudit):
    compare = GreatGodChoices.compare

    @staticmethod
    def cast(actor, code, cells):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code,
                    cells=[core.Position(x, y).to_dict() for x, y in cells])

    @staticmethod
    def basic(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def restore_board():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    def active_board(self, positions, mana, *, allow_attack=False):
        actor = create_hero('excel_r157', 1)
        opponents = [create_hero('elite_soldier', 2) for _ in positions]
        board = self.make_board([(actor, 4, 5), *((unit, *cell) for unit, cell in zip(opponents, positions))],
                                (actor, *opponents))
        self.assertEqual(actor.targeting_range(), 1)
        actor.current_mana = mana
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        if not allow_attack:
            actor.attacks_used = actor.attack_actions_per_turn()
        return board, actor, opponents

    def protection_free_choice(self):
        actor, ally, first, second = (create_hero(code, side) for code, side in
                                     (('excel_r157', 1), ('elite_soldier', 1),
                                      ('excel_r102', 2), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (ally, 6, 5), (first, 4, 5), (second, 5, 4)],
                                (first, second, actor, ally))
        actor.current_hp, actor.current_mana = 0.25, 2
        ally.max_health = ally.current_hp = 8
        first.base_stats.attack = second.base_stats.attack = 10
        board.perform_action(self.cast(first, 'pierce', [(5, 5), (6, 5)]))
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.save_board(board, actor, '列夫与友军同受穿刺，保护列夫可免于击破；下一名敌将再普攻')
        skipped = self.restore_board()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)
        control = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection', target_unit_id=actor.unit_id)
        record = dict(skipped_survives=False)

        def play(trial, reaction):
            source, friend = trial.get_unit(actor.unit_id), trial.get_unit(ally.unit_id)
            protection = source.get_skill('protection')
            self.assertEqual(protection.chain_speed, 2)
            queued = trial.pending_chain.queued_action
            trial.perform_action(reaction)
            self.settle(trial)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields,
                              protection.uses_this_turn), (0.25, 1, 1, 1))
            self.assertLess(friend.current_hp, 8)
            self.assertEqual(friend.protection_shields, 0)
            self.assertFalse(protection.can_react_to(trial, source, queued)[0])
            next_enemy = trial.get_unit(second.unit_id)
            trial.perform_action({'type': 'end_turn'})
            self.settle(trial)
            self.assertIs(trial.current_turn_unit(), next_enemy)
            self.assertEqual(source.protection_shields, 0)
            trial.perform_action(self.basic(next_enemy, source))
            self.assertEqual(trial.pending_chain.current_unit_id(), source.unit_id)
            trial.perform_action(control)
            self.settle(trial)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields,
                              protection.uses_this_turn), (0.25, 0, 1, 1))
            return dict(hp=source.current_hp, mana=source.current_mana, ally_hp=friend.current_hp)

        record['manual'] = control
        record['manual_result'] = play(board, control)
        restored = self.restore_board()
        source = restored.get_unit(actor.unit_id)
        chosen = ai.choose_chain_reaction(restored, source, restored.reaction_snapshot_for(source)['actions'], 'standard')
        record['standard_choice'] = chosen
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((chosen or {}).get('action_code'), 'protection')
        record['standard_result'] = play(restored, chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(record['standard_result'], record['manual_result'])

    def remote_pierce_free_choice(self):
        board, actor, (first, second, shielded) = self.active_board([(5, 5), (6, 5), (3, 5)], 1.5)
        for victim in (first, second):
            victim.current_hp, victim.base_stats.defense = 0.125, 1
        shielded.max_health = shielded.current_hp = 12
        shielded.shields = 1
        code = 'remote_pierce'
        line = {(5, 5), (6, 5)}
        control = self.cast(actor, code, sorted(line))
        shield_line = self.cast(actor, code, [(2, 5), (3, 5)])
        for invalid in ([(5, 5)], [(5, 5), (7, 5)], [(6, 5), (7, 5)]):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.cast(actor, code, invalid))
        self.assertEqual(actor.current_mana, 1.5)

        def play(trial, action):
            source, other = trial.get_unit(actor.unit_id), trial.get_unit(shielded.unit_id)
            skill = source.get_skill(code)
            self.assertEqual({(cell['x'], cell['y']) for cell in action['cells']}, line)
            trial.perform_action(action)
            self.settle(trial)
            self.assertTrue(all(unit.unit_id not in trial.units for unit in (first, second)))
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 1))
            self.assertEqual((other.current_hp, other.total_shields()), (12, 1))
            source.current_mana = 3
            trial.perform_action(shield_line)
            self.settle(trial)
            self.assertEqual((other.current_hp, other.total_shields()), (12, 0))
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1.5, 2))
            with self.assertRaises(core.ActionError):
                trial.perform_action(shield_line)
            self.assertEqual(source.current_mana, 1.5)
            trial.perform_action({'type': 'end_turn'})
            self.settle(trial)
            self.advance(trial, source)
            trial.perform_action(shield_line)
            self.settle(trial)
            self.assertLess(other.current_hp, 12)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 1))
            return dict(defeated=[first.unit_id, second.unit_id], shield_target_hp=other.current_hp)

        self.compare(board, actor, '普攻额度已用；穿刺可同时击破范内和范外紧连的残血敌将', control, play)

    def chain_pull_free_choice(self):
        board, actor, (first, farther) = self.active_board([(8, 5), (9, 5)], 0.5, allow_attack=True)
        first.current_hp, first.base_stats.defense = 0.25, 1
        code = 'chain_pull'
        original = (first.position, farther.position)
        control = self.cast(actor, code, [(x, 5) for x in range(5, 10)])
        for invalid in (self.basic(actor, first), self.cast(actor, code, [(x, 5) for x in range(5, 9)])):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual(actor.current_mana, 0.5)

        def play(trial, action):
            source, pulled, untouched = (trial.get_unit(unit.unit_id) for unit in (actor, first, farther))
            skill = source.get_skill(code)
            trial.perform_action(action)
            self.settle(trial)
            self.assertEqual((pulled.position, untouched.position, pulled.current_hp),
                             (core.Position(5, 5), original[1], 0.25))
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 1))
            source.current_mana = 0.5
            with self.assertRaises(core.ActionError):
                trial.perform_action(control)
            self.assertEqual(source.current_mana, 0.5)
            trial.perform_action(self.basic(source, pulled))
            self.settle(trial)
            self.assertNotIn(first.unit_id, trial.units)
            trial.perform_action({'type': 'end_turn'})
            self.settle(trial)
            self.advance(trial, source)
            trial.perform_action(control)
            self.settle(trial)
            self.assertEqual((untouched.position, source.current_mana, skill.uses_this_turn),
                             (core.Position(5, 5), 0, 1))
            return dict(defeated=first.unit_id, next_pulled=farther.unit_id, landing=untouched.position.to_dict())

        self.compare(board, actor, '普移已用，五格直线锁链只拉第一个目标入普攻范围', control, play)
        for obstacle in ('shield', 'landing'):
            restored = self.restore_board()
            source, near, far = (restored.get_unit(unit.unit_id) for unit in (actor, first, farther))
            if obstacle == 'shield':
                near.shields = 1
            else:
                restored.blocked_cells.add((5, 5))
            restored.perform_action(control)
            self.settle(restored)
            self.assertEqual((near.position, far.position), original)
            self.assertEqual((source.current_mana, near.current_hp, near.total_shields()), (0, 0.25, 0))

    def remote_breath_free_choice(self):
        board, actor, (first, second, third, witness, outside) = self.active_board(
            [(5, 5), (6, 5), (5, 6), (6, 6), (8, 5)], 4)
        for victim in (first, second, third):
            victim.current_hp, victim.base_stats.defense = 0.125, 1
        witness.max_health = witness.current_hp = 12
        witness.base_stats.defense = 1
        witness.shields = 1
        outside_hp = outside.current_hp
        damage = board.damage_rule.calculate_damage(actor.stat('attack'), witness.stat('defense'))
        self.assertGreater(damage, 0)
        code = 'remote_dragon_breath'
        area = {(x, y) for x in (5, 6) for y in (5, 6)}
        control = self.cast(actor, code, sorted(area))
        for invalid in ([(5, 5), (5, 6), (6, 5)], [(x, y) for x in (6, 7) for y in (5, 6)]):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.cast(actor, code, invalid))
        self.assertEqual((actor.current_mana, witness.current_hp, witness.total_shields()), (4, 12, 1))

        def play(trial, action):
            source, measured, untouched = (trial.get_unit(unit.unit_id) for unit in (actor, witness, outside))
            skill = source.get_skill(code)
            self.assertEqual({(cell['x'], cell['y']) for cell in action['cells']}, area)
            trial.perform_action(action)
            self.settle(trial)
            self.assertTrue(all(unit.unit_id not in trial.units for unit in (first, second, third)))
            self.assertEqual((measured.current_hp, measured.total_shields(), untouched.current_hp), (12, 0, outside_hp))
            self.assertEqual((source.current_mana, skill.uses_this_turn), (2, 1))
            trial.perform_action(control)
            self.settle(trial)
            self.assertEqual((measured.current_hp, source.current_mana, skill.uses_this_turn), (12 - damage, 0, 2))
            source.current_mana = 2
            with self.assertRaises(core.ActionError):
                trial.perform_action(control)
            self.assertEqual(source.current_mana, 2)
            trial.perform_action({'type': 'end_turn'})
            self.settle(trial)
            self.advance(trial, source)
            before = source.current_mana
            trial.perform_action(control)
            self.settle(trial)
            self.assertEqual((measured.current_hp, source.current_mana, skill.uses_this_turn),
                             (12 - 2 * damage, before - 2, 1))
            return dict(defeated=[first.unit_id, second.unit_id, third.unit_id], witness_hp=measured.current_hp,
                        outside_hp=untouched.current_hp)

        self.compare(board, actor, '范内接点的远程2×2可击破不共线的三敌，并用第四名戴盾敌将核伤害', control, play)
