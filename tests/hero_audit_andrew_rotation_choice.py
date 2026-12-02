"""R192 Standard rotation choices against actual damage on one frontline cell."""
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class RotationFrontlinePulse(core.BattleFieldEffect):
    def __init__(self, owner, *, first_damage=0.5, second_damage=1):
        super().__init__('轮转实测双段伤害')
        self.owner_id = owner.unit_id
        self.frontline = owner.position
        self.first_damage = first_damage
        self.second_damage = second_damage
        self.calls = 0
        self.hits = []

    def apply_pulse(self, battle, target, amount, label):
        harm = battle.resolve_damage(core.DamageContext(
            source=None, target=target, attack_power=0, raw_damage=amount,
            is_skill=False, from_field_effect=True, action_name=label,
        ))
        self.hits.append((target.unit_id, harm.actual_damage))

    def on_any_turn_end(self, battle, ended_player_id):
        self.calls += 1
        owner = battle.units[self.owner_id]
        self.apply_pulse(battle, owner, self.first_damage, '轮转实测第一段')
        if self.second_damage is None:
            return
        recipients = battle.effect_units_at_cells([self.frontline])
        if recipients:
            self.apply_pulse(battle, recipients[0], self.second_damage, '轮转实测第二段')


class AndrewRotationChoiceAudit(MirrorCommonAudit):
    def rotation_board(self, *, rescue):
        owner = create_hero('excel_r192', 1)
        safe, risky, enemy = (create_hero('elite_soldier', side) for side in (1, 1, 2))
        board = self.make_board([(owner, 4, 6), (safe, 6, 3), (risky, 6, 9), (enemy, 14, 6)],
                                (enemy, owner, safe, risky))
        owner.max_health, owner.current_hp = 3, 1.25 if rescue else 2.5
        for body in board.player_units(owner.player_id):
            if body is not owner:
                body.max_health = 3
                body.current_hp = 3 if body is safe and rescue else 0.75
        board.field_effects.append(RotationFrontlinePulse(owner))
        return board, owner, safe, risky

    @staticmethod
    def response(owner_id, choice):
        return dict(type='damage_choice', unit_id=owner_id, target_unit_id=choice)

    @staticmethod
    def pulse(board):
        return next(effect for effect in board.field_effects if isinstance(effect, RotationFrontlinePulse))

    def choice_state(self, board):
        prompt = board.pending_damage_choice
        return (board.completed_turns, prompt['prompt_id'], tuple(prompt['options']), self.pulse(board).calls,
                tuple((body.unit_id, body.position, body.current_hp, body.total_shields(), body.current_mana)
                      for body in board.all_units()))

    def settle_rotation(self, board, action, owner, safe, risky):
        completed = board.completed_turns
        board.perform_action(action)
        following = []
        for _ in range(8):
            if board.pending_chain is not None:
                board.perform_action({'type': 'chain_skip'})
            elif board.pending_damage_choice is not None:
                prompt = board.pending_damage_choice
                self.assertEqual((prompt['kind'], prompt['unit_id']), ('rotation', owner))
                following.append((prompt['event_index'], prompt['damage']))
                board.perform_action(self.response(owner, 'decline'))
            else:
                break
        self.assertIsNone(board.pending_chain)
        self.assertIsNone(board.pending_damage_choice)
        self.assertGreater(board.completed_turns, completed)
        self.assertEqual(self.pulse(board).calls, 1)
        result = dict(action=action, following=following, hits=self.pulse(board).hits)
        for role, unit_id in (('andrew', owner), ('safe', safe), ('risky', risky)):
            body = board.units.get(unit_id)
            result[role] = dict(hp=body.current_hp, cell=body.position.to_dict()) if body else None
        return result

    def standard_rotates_to_the_only_teammate_who_can_survive_the_frontline_pulse(self):
        self.compare_rotation(rescue=True)

    def standard_declines_when_every_swap_would_kill_a_teammate(self):
        self.compare_rotation(rescue=False)

    def compare_rotation(self, *, rescue):
        board, owner, safe, risky = self.rotation_board(rescue=rescue)
        owner_id, safe_id, risky_id = owner.unit_id, safe.unit_id, risky.unit_id
        original_cell, safe_cell = owner.position.to_dict(), safe.position.to_dict()
        before_hp = owner.current_hp
        self.assertEqual(len(board.all_units()), 30)
        board.perform_action({'type': 'end_turn'})
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['event_index'], prompt['damage']),
                         ('rotation', owner_id, 0, 0.5))
        options = list(prompt['options'])
        self.assertIn(safe_id, options)
        self.assertIn(risky_id, options)
        self.assertEqual((owner.current_hp, self.pulse(board).calls), (before_hp, 0))
        self.save_board(board, owner, '轮末现场：首段使安德鲁损生命，第二段打前线旧格的实际受体。',
                        pending='rotation', original_cell=original_cell, safe=safe_id, risky=risky_id)
        control_id = safe_id if rescue else 'decline'
        manual = self.settle_rotation(board, self.response(owner_id, control_id), owner_id, safe_id, risky_id)
        wrong_swap = self.settle_rotation(self.restore(), self.response(owner_id, risky_id),
                                          owner_id, safe_id, risky_id)
        self.assertIsNone(wrong_swap['risky'])
        self.assertEqual(wrong_swap['hits'], [(owner_id, 0.5), (risky_id, 0.75)])
        if rescue:
            declined = self.settle_rotation(self.restore(), self.response(owner_id, 'decline'),
                                            owner_id, safe_id, risky_id)
            self.assertIsNone(declined['andrew'])
            self.assertEqual(declined['hits'], [(owner_id, 0.5), (owner_id, 0.75)])
            self.assertEqual((manual['andrew'], manual['safe'], manual['hits'], manual['following']),
                             (dict(hp=0.75, cell=safe_cell), dict(hp=2, cell=original_cell),
                              [(owner_id, 0.5), (safe_id, 1)], []))
        else:
            declined = manual
            self.assertEqual((manual['andrew'], manual['risky']['hp'], manual['hits'], manual['following']),
                             (dict(hp=1, cell=original_cell), 0.75,
                              [(owner_id, 0.5), (owner_id, 1)], [(1, 1)]))

        trial = self.restore()
        before = self.choice_state(trial)
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_damage_choice_action(trial)
        timing = ((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000)
        self.assertEqual(self.choice_state(trial), before)
        actual = self.settle_rotation(trial, chosen, owner_id, safe_id, risky_id)
        atomic_json(Path('outcome.json'), dict(
            offered=options, first_damage=prompt['damage'], manual=manual,
            risky_partner=wrong_swap, decline=declined, standard=actual))
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=30, candidates=len(options) + 1,
            seed=self.audit_spec['seed'], choice=chosen, verified_components=['battle_rotation'],
            samples_wall_cpu_ms=[timing],
            selection='轮末实伤后的选招包括合法伙伴和放弃', outcome=actual))
        self.assertEqual(chosen, self.response(owner_id, control_id))
        self.assertEqual(actual, manual)

    def shield_and_zero_damage_open_no_rotation_and_lethal_damage_has_no_owner(self):
        owner, enemy = (create_hero(code, side) for code, side in (('excel_r192', 1), ('bard', 2)))
        board = self.make_board([(owner, 4, 6), (enemy, 4, 5)], (enemy, owner))
        owner.max_health = owner.current_hp = 2
        owner.current_mana = enemy.current_mana = 0
        owner.shields, enemy.base_stats.attack = 1, 8
        attack = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=owner.unit_id)
        board.perform_action(attack)
        while board.pending_chain is not None and board.pending_damage_choice is None:
            board.perform_action({'type': 'chain_skip'})
        self.assertIsNone(board.pending_damage_choice)
        self.assertEqual((owner.current_hp, owner.total_shields(), enemy.attacks_used), (2, 0, 1))
        summary = dict(shield=dict(action=attack, hp=owner.current_hp, shield=owner.total_shields()))
        for mode in ('zero', 'lethal'):
            board, owner, _, _ = self.rotation_board(rescue=True)
            owner.current_hp = 0.75 if mode == 'lethal' else 2
            pulse = self.pulse(board)
            pulse.first_damage = 1 if mode == 'lethal' else 0
            pulse.second_damage = None
            board.perform_action({'type': 'end_turn'})
            self.assertIsNone(board.pending_damage_choice)
            self.assertEqual(pulse.calls, 1)
            observed = dict(hp=owner.current_hp, shield=owner.total_shields(),
                            alive=owner.unit_id in board.units, hits=pulse.hits)
            summary[mode] = observed
            atomic_json(Path('outcome.json'), summary)
            actual = 0.75 if mode == 'lethal' else 0
            self.assertEqual(observed, dict(hp=0 if mode == 'lethal' else 2, shield=0,
                                           alive=mode != 'lethal', hits=[(owner.unit_id, actual)]))
