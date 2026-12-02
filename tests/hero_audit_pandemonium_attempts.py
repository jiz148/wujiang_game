"""R187's Pandemonium rolls through committed engine attack declarations."""

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.masamune import ArcAttackTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class PandemoniumAttemptsAudit(MirrorCommonAudit):
    bonus_status = '万魔殿追加攻击'
    draw_path = 'wujiang.tactical.prediction.random.random'

    @contextmanager
    def weather_draws(self, samples):
        actual = []
        native = core.Battle.roll_chance

        def roll(world, probability, *, action_name, **kwargs):
            if action_name != self.bonus_status:
                return native(world, probability, action_name=action_name, **kwargs)
            self.assertEqual(probability, 0.5)
            if len(actual) >= len(samples):
                self.fail("万魔殿判定次数超过该局的固定序列。")
            sample = samples[len(actual)]
            with patch(self.draw_path, return_value=sample) as primitive:
                result = native(world, probability, action_name=action_name, **kwargs)
            self.assertEqual(primitive.call_count, 1)
            actual.append((sample, result))
            return result

        with patch.object(core.Battle, 'roll_chance', roll):
            yield actual

    @staticmethod
    def strike(actor, target=None, **extra):
        if target is not None:
            extra['target_unit_id'] = target.unit_id
        return dict(type='attack', unit_id=actor.unit_id, **extra)

    def weather(self, board, actor):
        self.play(board, self.skill(actor, 'pandemonium'))
        self.assertTrue(board.unit_in_weather('万魔殿', actor))

    @staticmethod
    def prepare(unit, *, hp=8, defense=3, mana=0, shields=0):
        unit.current_hp = unit.max_health = hp
        unit.base_stats.defense = defense
        unit.current_mana = mana
        unit.shields = shields

    def budget(self, actor):
        status = actor.get_status(self.bonus_status)
        return (actor.attacks_used, actor.attack_actions_per_turn(),
                0 if status is None else status.extra_attacks)

    def assert_reaction_available(self, board, reactor, code):
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), reactor.unit_id)
        self.assertIn(code, {option['action_code']
                             for option in board.reaction_snapshot_for(reactor)['actions']})

    def ordinary_extra_attacks_terminate_when_the_next_draw_fails(self):
        actor, target = create_hero('excel_r187', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (target, 6, 5)], (actor, target))
        self.prepare(target)
        actor.current_mana = 2
        self.weather(board, actor)
        self.assertEqual((actor.stat('attack'), self.budget(actor)), (4, (0, 1, 0)))
        breath = actor.get_skill('dragon_breath')
        cells = next(cells for cells in breath.patterns(board, actor) if target.position in cells)
        attack = self.strike(actor, target)
        rolls = [0.1, 0.2, 0.5]
        states = []
        with self.weather_draws(rolls) as draws:
            self.play(board, self.skill(actor, 'dragon_breath', cells=[cell.to_dict() for cell in cells]))
            self.assertEqual((len(draws), actor.current_mana, target.current_hp,
                              self.budget(actor)), (0, 0, 7, (0, 1, 0)))
            for i in range(3):
                self.play(board, attack)
                states.append((len(draws), self.budget(actor), target.current_hp))
            self.assertEqual(states, [(1, (1, 2, 1), 6), (2, (2, 3, 2), 5), (3, (3, 3, 2), 4)])
            self.assertEqual(draws, [(0.1, True), (0.2, True), (0.5, False)])
            with self.assertRaises(core.ActionError):
                board.perform_action(attack)
            self.assertEqual((len(draws), target.current_hp, self.budget(actor)), (3, 4, (3, 3, 2)))
        self.advance(board, target)
        self.assertIsNone(actor.get_status(self.bonus_status))
        self.assertEqual(actor.attack_actions_per_turn(), 1)
        atomic_json(Path('outcome.json'), dict(attack=attack, weather_draws=draws, committed_states=states,
                    fourth_rejected=True, skill_draws=0, expired_on_global_end=True))

    def evaded_and_shielded_ordinary_attacks_each_roll_after_settlement(self):
        actor, evader, shielded = [create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('excel_r167', 2), ('bard', 2))]
        board = self.make_board([(actor, 5, 5), (evader, 6, 5), (shielded, 5, 6)],
                                (actor, evader, shielded))
        self.prepare(evader, hp=2, mana=0.5)
        self.prepare(shielded, hp=2, shields=1)
        actor.current_mana = 0
        self.weather(board, actor)
        miss = self.strike(actor, evader)
        moved = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=7, y=5)
        blocked = self.strike(actor, shielded)
        with self.weather_draws([0.1, 0.2]) as draws:
            board.perform_action(miss)
            self.assert_reaction_available(board, evader, 'evasion')
            self.assertEqual(len(draws), 0)
            self.play(board, moved)
            self.assertEqual((evader.position, evader.current_hp, evader.current_mana),
                             (core.Position(7, 5), 2, 0))
            self.assertEqual((len(draws), self.budget(actor)), (1, (1, 2, 1)))
            self.play(board, blocked)
            self.assertEqual((shielded.total_shields(), shielded.current_hp), (0, 2))
            self.assertEqual((len(draws), self.budget(actor)), (2, (2, 3, 2)))
        self.advance(board, evader)
        self.assertIsNone(actor.get_status(self.bonus_status))
        self.assertEqual(actor.attack_actions_per_turn(), 1)
        atomic_json(Path('outcome.json'), dict(evaded=miss, response=moved, shielded=blocked,
                    misses_and_shields_still_gain=2, hp=(evader.current_hp, shielded.current_hp),
                    unused_bonus_expired=True, weather_draws=draws))

    def native_counter_gains_an_attack_without_granting_off_turn_actions(self):
        actor, attacker = create_hero('excel_r187', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (attacker, 6, 4)], (actor, attacker))
        self.prepare(actor, hp=4, defense=4)
        self.prepare(attacker, hp=4)
        attacker.base_stats.attack = 3
        self.weather(board, actor)
        self.advance(board, attacker)
        self.play(board, dict(type='move', unit_id=attacker.unit_id, x=6, y=5))
        self.assertFalse(actor.can_take_turn_actions(board))
        incoming = self.strike(attacker, actor)
        reply = dict(type='chain_react', unit_id=actor.unit_id, action_code='counter')
        own_attack = self.strike(actor, attacker)
        with self.weather_draws([0.1, 0.8]) as draws:
            board.perform_action(incoming)
            self.assert_reaction_available(board, actor, 'counter')
            self.assertEqual(len(draws), 0)
            self.play(board, reply)
            self.assertEqual((len(draws), self.budget(actor), actor.current_hp, attacker.current_hp),
                             (1, (0, 2, 1), 3.75, 3))
            self.assertFalse(actor.can_take_turn_actions(board))
            with self.assertRaises(core.ActionError):
                board.perform_action(own_attack)
            self.assertEqual((len(draws), attacker.current_hp), (1, 3))
            self.advance(board, actor)
            self.assertIsNone(actor.get_status(self.bonus_status))
            self.assertEqual(self.budget(actor), (0, 1, 0))
            self.play(board, own_attack)
            self.assertEqual((len(draws), self.budget(actor), attacker.current_hp), (2, (1, 1, 0), 2))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, reply=reply, counter_target_hp=3,
                    lingering_native_hp=actor.current_hp, off_turn_action_rejected=True,
                    next_slot_budget=self.budget(actor), next_slot_real_attack=own_attack, weather_draws=draws))

    def a_real_area_declaration_rolls_once_for_two_bodies_across_three_cells(self):
        actor, ship, target = [create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('excel_r185', 2), ('bard', 2))]
        # Equip the existing area-basic component only in this fixture, to test the
        # weather's declaration count without inventing another native R187 action.
        actor.traits.append(ArcAttackTrait().bind(actor))
        board = self.make_board([(actor, 5, 5), (ship, 6, 3), (target, 6, 6)], (actor, ship))
        self.prepare(ship, hp=3, defense=4)
        self.prepare(target, hp=3)
        self.weather(board, actor)
        attack = self.strike(actor, choice_code='right')
        declared = board.build_queued_action(attack)
        self.assertCountEqual(declared.target_unit_ids, [ship.unit_id, target.unit_id])
        self.assertCountEqual(declared.target_cells, [core.Position(6, y) for y in (4, 5, 6)])
        self.assertEqual([board.unit_hit_count_for_cells(unit, declared.target_cells)
                          for unit in (ship, target)], [2, 1])
        with self.weather_draws([0.1]) as draws:
            self.play(board, attack)
            self.assertEqual((ship.current_hp, target.current_hp), (2, 2))
            self.assertEqual((len(draws), self.budget(actor)), (1, (1, 2, 1)))
        atomic_json(Path('outcome.json'), dict(attack=attack, bodies=declared.target_unit_ids,
                    cells=[cell.to_dict() for cell in declared.target_cells], hp=(ship.current_hp, target.current_hp),
                    weather_draws=draws, fixture_only_area_trait=True))
