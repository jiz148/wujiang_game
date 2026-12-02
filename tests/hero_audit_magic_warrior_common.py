"""Formal R158 shared-skill checks on the same boards used by standard AI."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MagicWarriorCommon(GoldHornAudit):
    compare = GreatGodChoices.compare

    @staticmethod
    def pierce(actor, cells):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='pierce',
                    cells=[core.Position(x, y).to_dict() for x, y in cells])

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def restore_board():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    def shared_skill_turn(self, battle, actor):
        self.assertIs(battle.current_turn_unit(), actor)
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.get_skill('hell_slash').uses_this_battle = 1
        actor.get_skill('martial_god_seal').cooldown_remaining = 1

    def pierce_free_choice(self):
        actor, first, second, edge, ally = (create_hero(code, side) for code, side in
                                           (('excel_r158', 1), ('elite_soldier', 2), ('elite_soldier', 2),
                                            ('elite_soldier', 2), ('elite_soldier', 1)))
        battle = self.make_board([(actor, 1, 5), (first, 2, 5), (second, 3, 5), (edge, 0, 5), (ally, 2, 4)],
                                 (actor, first, second, edge, ally))
        self.shared_skill_turn(battle, actor)
        actor.current_mana = 3
        for victim in (first, second):
            victim.current_hp = 0.125
        for witness in (edge, ally):
            witness.current_hp = witness.max_health = 12
        edge.shields = 1
        control = self.pierce(actor, [(2, 5), (3, 5)])
        clipped = self.pierce(actor, [(0, 5)])
        mixed_line = self.pierce(actor, [(2, 4), (2, 5)])
        for invalid in ([(2, 5)], [(2, 5), (4, 5)], [(3, 5), (4, 5)]):
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.pierce(actor, invalid))
        self.assertEqual(actor.current_mana, 3)

        def play(board, action):
            source, shielded, friend = (board.get_unit(unit.unit_id) for unit in (actor, edge, ally))
            skill = source.get_skill('pierce')
            self.assertEqual({(cell['x'], cell['y']) for cell in action['cells']}, {(2, 5), (3, 5)})
            board.perform_action(action)
            self.settle(board)
            self.assertTrue(all(unit.unit_id not in board.units for unit in (first, second)))
            self.assertEqual((source.current_mana, skill.uses_this_turn, friend.current_hp), (1.5, 1, 12))
            board.perform_action(clipped)
            self.settle(board)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 2))
            self.assertEqual((shielded.current_hp, shielded.total_shields()), (12, 0))
            source.gain_mana(1.5)
            with self.assertRaises(core.ActionError):
                board.perform_action(clipped)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1.5, 2))
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            mana_before = source.current_mana
            board.perform_action(clipped)
            self.settle(board)
            self.assertLess(shielded.current_hp, 12)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (mana_before - 1.5, 1))
            return dict(defeated=[first.unit_id, second.unit_id], friend_hp=friend.current_hp,
                        shielded_hp=shielded.current_hp)

        self.compare(battle, actor, '普攻普移已用，印冷却且大招已用；两名残血可穿刺击破，邻线会伤友军',
                     control, play)
        friendly_fire = self.restore_board()
        friendly_fire.perform_action(mixed_line)
        self.settle(friendly_fire)
        self.assertNotIn(first.unit_id, friendly_fire.units)
        self.assertIn(second.unit_id, friendly_fire.units)
        self.assertLess(friendly_fire.get_unit(ally.unit_id).current_hp, 12)

    def protection_window(self):
        actor, ally, first, second = (create_hero(code, side) for code, side in
                                     (('excel_r158', 1), ('elite_soldier', 1),
                                      ('excel_r102', 2), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (ally, 6, 5), (first, 4, 5), (second, 5, 4)],
                                 (first, second, actor, ally))
        actor.current_hp, actor.current_mana = 0.25, 2
        ally.current_hp = ally.max_health = 8
        first.base_stats.attack = second.base_stats.attack = 10
        battle.perform_action(self.pierce(first, [(5, 5), (6, 5)]))
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != actor.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(set(battle.pending_chain.queued_action.target_unit_ids), {actor.unit_id, ally.unit_id})
        return battle, actor, ally, second

    def protection_free_choice(self):
        battle, actor, ally, second = self.protection_window()
        control = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection', target_unit_id=actor.unit_id)
        self.save_board(battle, actor, '致命穿刺同时击中魔战士和友军；只护自己，下一敌将可再保护')
        skipped = self.restore_board()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)

        def play(board, action):
            source, friend, next_attacker = (board.get_unit(unit.unit_id) for unit in (actor, ally, second))
            skill = source.get_skill('protection')
            self.assertEqual(skill.chain_speed, 2)
            queued = board.pending_chain.queued_action
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.current_mana, source.current_hp, source.protection_shields,
                              skill.uses_this_turn), (1, 0.25, 1, 1))
            self.assertLess(friend.current_hp, 8)
            self.assertEqual(friend.total_shields(), 0)
            self.assertFalse(skill.can_react_to(board, source, queued)[0])
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertIs(board.current_turn_unit(), next_attacker)
            self.assertEqual(source.total_shields(), 0)
            board.perform_action(self.attack(next_attacker, source))
            self.assertEqual(board.pending_chain.current_unit_id(), source.unit_id)
            board.perform_action(control)
            self.settle(board)
            self.assertEqual((source.current_mana, source.current_hp, source.protection_shields,
                              skill.uses_this_turn), (0, 0.25, 1, 1))
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            with self.assertRaises(core.ActionError):
                board.perform_action(dict(type='skill', unit_id=source.unit_id, skill_code='protection'))
            return dict(hp=source.current_hp, mana=source.current_mana, ally_hp=friend.current_hp,
                        shields=source.total_shields())

        record = dict(skipped_survives=False, manual=control, manual_result=play(battle, control))
        branch = self.restore_board()
        source = branch.get_unit(actor.unit_id)
        record['standard_choice'] = ai.choose_chain_reaction(branch, source, branch.reaction_snapshot_for(source)['actions'],
                                                            'standard')
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((record['standard_choice'] or {}).get('action_code'), 'protection')
        record['standard_result'] = play(branch, record['standard_choice'])
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(record['manual_result'], record['standard_result'])

    def protection_rejects_other_recipients(self):
        battle, actor, ally, _ = self.protection_window()
        self.save_board(battle, actor, '保护提交两个同受威胁的邻接受体或单独指定友军，魔力足够')
        base = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')
        record = []
        for targets in ([actor.unit_id, ally.unit_id], [ally.unit_id]):
            trial = self.restore_board()
            source, friend = trial.get_unit(actor.unit_id), trial.get_unit(ally.unit_id)
            action = base | {'target_unit_ids': targets}
            try:
                trial.perform_action(action)
            except core.ActionError as rejected:
                record.append(dict(action=action, accepted=False, reason=str(rejected), mana=source.current_mana))
                self.assertEqual((source.current_mana, source.total_shields(), friend.total_shields()), (2, 0, 0))
                self.assertEqual(trial.pending_chain.current_unit_id(), source.unit_id)
            else:
                self.settle(trial)
                record.append(dict(action=action, accepted=True, mana=source.current_mana, hp=source.current_hp,
                                   own_shields=source.total_shields(), ally_hp=friend.current_hp,
                                   ally_shields=friend.total_shields()))
        atomic_json(Path('outcome.json'), record)
        self.assertFalse(any(result['accepted'] for result in record), '保护只允许选自身且只付1魔')

    def harden_free_choice(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in
                              (('excel_r158', 1), ('elite_soldier', 1), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (ally, 4, 5), (enemy, 6, 5)], (actor, ally, enemy))
        self.shared_skill_turn(battle, actor)
        actor.current_hp, actor.current_mana = 0.75, 1
        defense = actor.stat('defense')
        enemy.base_stats.attack = defense + 1
        normal_damage = battle.damage_rule.calculate_damage(enemy.stat('attack'), defense)
        hardened_damage = battle.damage_rule.calculate_damage(enemy.stat('attack'), defense + 1)
        self.assertLess(hardened_damage, actor.current_hp)
        self.assertGreaterEqual(normal_damage, actor.current_hp)
        control = dict(type='skill', unit_id=actor.unit_id, skill_code='harden')
        incoming = self.attack(enemy, actor)

        def reach_enemy(board, source=None):
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertEqual(board.current_turn_unit().unit_id, ally.unit_id)
            if source is not None:
                self.assertEqual(source.get_status('变硬').duration, 2)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertEqual(board.current_turn_unit().unit_id, enemy.unit_id)
            if source is not None:
                self.assertEqual(source.get_status('变硬').duration, 2)

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            skill = source.get_skill('harden')
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.stat('defense'), source.current_mana, source.get_status('变硬').duration,
                              skill.uses_this_turn), (defense + 1, 0, 2, 1))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            self.assertEqual(source.current_mana, 1)
            reach_enemy(board, source)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            board.perform_action(incoming)
            self.settle(board)
            self.assertEqual(source.current_hp, 0.75 - hardened_damage)
            self.advance(board, source)
            self.assertEqual((source.stat('defense'), source.get_status('变硬').duration), (defense + 1, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            self.assertEqual(source.current_mana, 1)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            self.assertFalse(source.has_status('变硬'))
            self.assertEqual(source.stat('defense'), defense)
            board.perform_action(control)
            self.settle(board)
            self.assertEqual((source.current_mana, source.stat('defense'), skill.uses_this_turn), (0, defense + 1, 1))
            return dict(hp_after_hit=source.current_hp, restored_defense=defense, recast_mana=source.current_mana)

        self.compare(battle, actor, '印冷却且大招已用，剩1魔；先友后敌，硬化可让0.75血扛住原致命普攻', control, play)
        skipped = self.restore_board()
        reach_enemy(skipped)
        skipped.perform_action(incoming)
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)
