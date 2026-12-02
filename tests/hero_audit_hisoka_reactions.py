"""R156 reaction movement, paid evasion, and paid protection in real windows."""

import gzip
from pathlib import Path
import time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class HisokaReactions(GreatGodAudit):
    move_code = 'hisoka_reactive_move'

    @staticmethod
    def basic(attacker, defender):
        return dict(type='attack', unit_id=attacker.unit_id, target_unit_id=defender.unit_id,
                    **defender.position.to_dict())

    @staticmethod
    def respond(reactor, code, cell=None):
        action = dict(type='chain_react', unit_id=reactor.unit_id, action_code=code)
        if cell is not None:
            action.update(cell.to_dict())
        return action

    @staticmethod
    def other_free_reactions_spent(board, actor):
        for skill in actor.skills:
            if skill.timing != 'instant' or skill.mana_cost:
                continue
            if skill.cooldown_turns:
                skill.cooldown_remaining = 1
            elif skill.max_uses_per_turn is not None:
                skill.sync_turn_scope(board)
                skill.uses_this_turn = skill.max_uses_per_turn

    def options(self, battle, actor, wanted):
        for _ in range(30):
            self.assertIsNotNone(battle.pending_chain)
            if battle.pending_chain.current_unit_id() == actor.unit_id:
                break
            battle.perform_action({'type': 'chain_skip'})
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        actions = battle.reaction_snapshot_for(actor)['actions']
        option = next((option for option in actions if option['action_code'] == wanted), None)
        self.assertIsNotNone(option, [option['action_code'] for option in actions])
        return option, actions

    def move_avoids_pierce_for_standard(self):
        hisoka, attacker, blocker = (create_hero(code, side) for code, side in
                                    (('excel_r156', 1), ('excel_r102', 2), ('elite_soldier', 1)))
        board = self.make_board([(hisoka, 5, 5), (attacker, 4, 5), (blocker, 6, 4)], (attacker, hisoka))
        hisoka.current_hp, hisoka.current_mana = 0.25, 0
        attacker.base_stats.attack = 10
        hisoka.add_status(StatModifierStatus('当前速度减一', speed_delta=-1), source=hisoka)
        self.assertEqual(hisoka.stat('speed'), 2)
        board.blocked_cells.add((6, 5))
        self.other_free_reactions_spent(board, hisoka)
        cast = dict(type='skill', unit_id=attacker.unit_id, skill_code='pierce', cells=[dict(x=5, y=5), dict(x=5, y=6)])
        board.perform_action(cast)
        option, _ = self.options(board, hisoka, self.move_code)
        self.assertIn(dict(x=7, y=6), option['preview']['cells'])
        for forbidden in (dict(x=6, y=4), dict(x=6, y=5), dict(x=7, y=4), dict(x=8, y=6)):
            self.assertNotIn(forbidden, option['preview']['cells'])
        self.save_board(board, hisoka, '敌方穿刺将击破零魔西索，速度降为2且正前方有地形和友军阻挡')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertFalse(skipped.units.get(hisoka.unit_id) and skipped.units[hisoka.unit_id].alive)
        records = dict(incoming=cast, skipped_survives=False)
        for mode in ('manual', 'standard'):
            trial = CatChoiceAudit.restore(raw)
            actor = trial.get_unit(hisoka.unit_id)
            if mode == 'manual':
                with self.assertRaises(core.ActionError):
                    trial.perform_action(self.respond(actor, self.move_code, core.Position(7, 4)))
            actions = trial.reaction_snapshot_for(actor)['actions']
            wall, cpu = time.perf_counter(), time.process_time()
            choice = (self.respond(actor, self.move_code, core.Position(7, 6)) if mode == 'manual'
                      else ai.choose_chain_reaction(trial, actor, actions, 'standard'))
            records[mode] = dict(action=choice)
            atomic_json(Path('outcome.json'), records)
            self.assertEqual((choice or {}).get('action_code'), self.move_code)
            destination = core.Position(choice['x'], choice['y'])
            path = trial.find_path(actor, destination, max_distance=2, use_movement_cost=True)
            self.assertNotIn(destination, trial.pending_chain.queued_action.target_cells)
            trial.perform_action(choice)
            self.settle(trial)
            elapsed = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
            self.assertEqual((actor.position, actor.current_hp, actor.current_mana, actor.get_skill(self.move_code).uses_this_turn),
                             (destination, 0.25, 0, 1))
            self.assertLessEqual(len(path) - 1, 2)
            records[mode].update(path=[cell.to_dict() for cell in path], hp=actor.current_hp, mana=actor.current_mana)
            if mode == 'standard':
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(trial.all_units()),
                    verified_components=['HisokaEnemyTurnTrait'], samples_wall_cpu_ms=[elapsed],
                    selection='标准 AI 对致命穿刺实际连锁移动', action=choice))
        atomic_json(Path('outcome.json'), records)

    def move_resets_on_next_enemy_turn(self):
        hisoka, first, second = (create_hero(code, side) for code, side in
                                 (('excel_r156', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(hisoka, 5, 5), (first, 4, 5), (second, 6, 4)], (first, second, hisoka))
        hisoka.max_health = hisoka.current_hp = 8
        hisoka.current_mana = 0
        first.base_attack_actions_per_turn = 2
        first.base_stats.attack = second.base_stats.attack = 8
        board.perform_action(self.basic(first, hisoka))
        self.options(board, hisoka, self.move_code)
        board.perform_action(self.respond(hisoka, self.move_code, core.Position(5, 4)))
        self.settle(board)
        skill = hisoka.get_skill(self.move_code)
        self.assertEqual((hisoka.position, hisoka.current_hp, skill.uses_this_turn), (core.Position(5, 4), 8, 1))
        board.perform_action(self.basic(first, hisoka))
        self.assertNotIn(self.move_code, {option['action_code'] for option in board.reaction_snapshot_for(hisoka)['actions']})
        self.settle(board)
        self.assertLess(hisoka.current_hp, 8)
        hp = hisoka.current_hp
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        self.assertIs(board.current_turn_unit(), second)
        self.assertEqual(hisoka.get_skill('hisoka_stick').timing, 'instant')
        self.assertEqual(hisoka.get_skill('shensu').timing, 'active')
        board.perform_action(self.basic(second, hisoka))
        self.options(board, hisoka, self.move_code)
        second_move = self.respond(hisoka, self.move_code, core.Position(4, 4))
        record = dict(first_enemy_position=hisoka.position.to_dict(), hp=hp, next_enemy=second.unit_id,
                      attempted=second_move, left_over_move_actions=hisoka.normal_move_actions_used)
        atomic_json(Path('outcome.json'), record)
        board.perform_action(second_move)
        self.settle(board)
        self.assertEqual((hisoka.position, hisoka.current_hp, skill.uses_this_turn), (core.Position(4, 4), hp, 1))
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        self.assertIs(board.current_turn_unit(), hisoka)
        self.assertEqual(hisoka.get_skill('hisoka_stick').timing, 'active')
        self.assertFalse(skill.can_use(board, hisoka)[0])
        atomic_json(Path('outcome.json'), record | dict(actual_position=hisoka.position.to_dict(), actual_hp=hisoka.current_hp))

    def evasion_edge_and_limit(self):
        hisoka, attacker, blocker = (create_hero(code, side) for code, side in
                                    (('excel_r156', 1), ('bard', 2), ('elite_soldier', 1)))
        board = self.make_board([(hisoka, 1, 4), (attacker, 4, 4), (blocker, 0, 3)], (attacker, hisoka))
        hisoka.current_hp, hisoka.current_mana = 0.25, 0.5
        attacker.base_attack_actions_per_turn = 4
        attacker.base_stats.attack = 8
        self.other_free_reactions_spent(board, hisoka)
        board.perform_action(self.basic(attacker, hisoka))
        self.options(board, hisoka, self.move_code)
        board.perform_action(self.respond(hisoka, self.move_code, core.Position(0, 4)))
        self.settle(board)
        self.assertEqual((hisoka.position, hisoka.current_hp), (core.Position(0, 4), 0.25))
        incoming = self.basic(attacker, hisoka)
        board.perform_action(incoming)
        option, actions = self.options(board, hisoka, 'evasion')
        cells = option['preview']['cells']
        self.assertEqual(hisoka.get_skill('evasion').chain_speed, 2)
        self.assertIn(dict(x=1, y=4), cells)
        for forbidden in (dict(x=0, y=4), dict(x=0, y=3), dict(x=2, y=4), dict(x=-1, y=4)):
            self.assertNotIn(forbidden, cells)
        self.assertNotIn(self.move_code, {item['action_code'] for item in actions})
        self.assertNotIn('protection', {item['action_code'] for item in actions})
        self.save_board(board, hisoka, '西索已用免费移动到边缘，下一击致命，仅0.5魔的一格回避可避开')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertFalse(skipped.units.get(hisoka.unit_id) and skipped.units[hisoka.unit_id].alive)
        records = dict(incoming=incoming)
        for mode in ('manual', 'standard', 'two_uses'):
            trial = CatChoiceAudit.restore(raw)
            actor = trial.get_unit(hisoka.unit_id)
            enemy = trial.get_unit(attacker.unit_id)
            mana = 1 if mode == 'two_uses' else 0.5
            actor.current_mana = mana
            choice = (ai.choose_chain_reaction(trial, actor, trial.reaction_snapshot_for(actor)['actions'], 'standard')
                      if mode == 'standard' else self.respond(actor, 'evasion', core.Position(1, 4)))
            records[mode] = dict(action=choice)
            atomic_json(Path('outcome.json'), records)
            self.assertEqual((choice or {}).get('action_code'), 'evasion')
            self.assertIn(dict(x=choice['x'], y=choice['y']), cells)
            trial.perform_action(choice)
            self.settle(trial)
            evasion = actor.get_skill('evasion')
            self.assertEqual((actor.current_hp, actor.current_mana, evasion.uses_this_turn), (0.25, mana - 0.5, 1))
            self.assertEqual(actor.position, core.Position(choice['x'], choice['y']))
            if mode == 'two_uses':
                trial.perform_action(self.basic(enemy, actor))
                self.options(trial, actor, 'evasion')
                trial.perform_action(self.respond(actor, 'evasion', core.Position(0, 4)))
                self.settle(trial)
                self.assertEqual((actor.position, actor.current_hp, actor.current_mana, evasion.uses_this_turn),
                                 (core.Position(0, 4), 0.25, 0, 2))
                actor.current_mana = 0.5
                trial.perform_action(self.basic(enemy, actor))
                self.assertNotIn('evasion', {item['action_code'] for item in trial.reaction_snapshot_for(actor)['actions']})
                self.settle(trial)
                self.assertFalse(actor.alive)
            records[mode].update(position=actor.position.to_dict() if actor.position else None, hp=actor.current_hp)
        atomic_json(Path('outcome.json'), records)

    def protection_while_evasion_is_unavailable(self):
        hisoka, lancer, second = (create_hero(code, side) for code, side in
                                  (('excel_r156', 1), ('excel_r151', 2), ('bard', 2)))
        board = self.make_board([(hisoka, 5, 5), (lancer, 6, 5), (second, 7, 4)], (lancer, second, hisoka))
        hisoka.current_hp, hisoka.current_mana = 0.25, 2
        lancer.base_stats.attack = second.base_stats.attack = 10
        self.other_free_reactions_spent(board, hisoka)
        board.perform_action(self.basic(lancer, hisoka))
        self.options(board, hisoka, self.move_code)
        board.perform_action(self.respond(hisoka, self.move_code, core.Position(5, 4)))
        self.settle(board)
        self.assertEqual((hisoka.position, hisoka.current_hp), (core.Position(5, 4), 0.25))
        gold = dict(type='skill', unit_id=lancer.unit_id, skill_code='cursed_gold_spear', target_unit_id=hisoka.unit_id)
        board.perform_action(gold)
        option, actions = self.options(board, hisoka, 'protection')
        self.assertEqual(hisoka.get_skill('protection').chain_speed, 2)
        self.assertEqual(set(option['preview']['target_unit_ids']), {hisoka.unit_id})
        self.assertNotIn('evasion', {item['action_code'] for item in actions})
        self.assertNotIn(self.move_code, {item['action_code'] for item in actions})
        self.save_board(board, hisoka, '西索已用免费移动，L 正式投出不可回避的金枪，保护是可用保命反应')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertFalse(skipped.units.get(hisoka.unit_id) and skipped.units[hisoka.unit_id].alive)
        records = dict(incoming=gold)
        for mode in ('manual', 'standard'):
            trial = CatChoiceAudit.restore(raw)
            actor = trial.get_unit(hisoka.unit_id)
            skill = actor.get_skill('protection')
            choice = (self.respond(actor, 'protection') if mode == 'manual' else ai.choose_chain_reaction(
                trial, actor, trial.reaction_snapshot_for(actor)['actions'], 'standard'))
            records[mode] = dict(action=choice)
            atomic_json(Path('outcome.json'), records)
            self.assertEqual((choice or {}).get('action_code'), 'protection')
            queued = trial.pending_chain.queued_action
            trial.perform_action(choice)
            self.settle(trial)
            self.assertEqual((actor.current_hp, actor.current_mana, actor.protection_shields, skill.uses_this_turn),
                             (0.25, 1, 1, 1))
            self.assertFalse(actor.cannot_heal)
            self.assertFalse(skill.can_react_to(trial, actor, queued)[0])
            trial.perform_action({'type': 'end_turn'})
            self.settle(trial)
            self.assertEqual(actor.protection_shields, 0)
            enemy = trial.get_unit(second.unit_id)
            self.assertIs(trial.current_turn_unit(), enemy)
            trial.perform_action(self.basic(enemy, actor))
            self.options(trial, actor, 'protection')
            trial.perform_action(self.respond(actor, 'protection'))
            self.settle(trial)
            self.assertEqual((actor.current_hp, actor.current_mana, actor.protection_shields, skill.uses_this_turn),
                             (0.25, 0, 1, 1))
            records[mode].update(hp=actor.current_hp, mana=actor.current_mana)
        atomic_json(Path('outcome.json'), records)
