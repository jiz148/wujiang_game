"""R206 atomic taunt activation, ally targeting, and actual termination edges."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_boxer_ring_contracts import BoxerRingContracts
from hero_audit_counter_boxer_choices import CounterBoxerChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class CounterBoxerTauntTrigger(CounterBoxerChoices, BoxerRingContracts):
    def actual_owner_turn_activates_taunt_to_a_friendly_source(self):
        boxer, ally, other, enemy = (create_hero(code, side) for code, side in (
            ('excel_r206', 1), ('bard', 1), ('bard', 1), ('excel_r162', 2)))
        board = self.board([(boxer, 5, 5), (ally, 5, 6), (other, 6, 7), (enemy, 10, 8)],
                           (boxer, enemy, ally, other))
        for target in (boxer, ally, other):
            target.current_hp = target.max_health = 10
            target.current_mana = 0
            target.base_stats.defense = 2
        ally.base_stats.attack, ally.current_hp = 3, 9
        ring = self.skill(boxer, 'ring_taunt')
        self.assertCountEqual(board.build_queued_action(ring).target_unit_ids, [ally.unit_id])
        self.play(board, ring)
        taunt = ally.get_status('擂台嘲讽')
        self.assertIsNotNone(taunt)
        self.assertEqual((ally.current_hp, boxer.current_hp), (9, 10))
        self.assertFalse(taunt.forces_attack_target(board))
        end = {'type': 'end_turn'}
        self.play(board, end)
        self.assertIs(board.current_turn_unit(), enemy)
        self.assertFalse(taunt.forces_attack_target(board))
        units = len(board.all_units())
        wall, cpu = perf_counter(), process_time()
        self.play(board, end)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual(units, 30)
        self.assertIs(board.current_turn_unit(), ally)
        self.assertTrue(taunt.requirement_satisfied)
        self.assertFalse(taunt.forces_attack_target(board))
        self.assertEqual((ally.attacks_used, ally.player_id, boxer.current_hp, other.current_hp),
                         (1, boxer.player_id, 9, 10))
        ally.current_mana = 1
        heal = self.skill(ally, 'heal', target_unit_id=ally.unit_id)
        injured = ally.current_hp
        self.play(board, heal)
        self.assertEqual((ally.current_mana, ally.current_hp - injured), (0, 0.25))
        self.play(board, end)
        self.assertIsNone(ally.get_status('擂台嘲讽'))
        self.outcome(units=units, active_before_recipient_turn=False, automatic_at_recipient_turn=True,
                     friendly_damage=1, consumed_attacks=1, other_ally_spared=True, expired=True)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=units, seed=self.audit_spec['seed'], choice=end,
            source_choice=ring, verified_components=['BoxerTauntStatus'], samples_wall_cpu_ms=[sample],
            selection='结束未受影响者的回合时进入被击中友方的实际本人轮，同侧受体自动向拳手出拳并实际消耗一次',
        ))

    def real_immunity_rejects_ring_and_real_attack_lock_prevents_a_taunt_obligation(self):
        boxer, target, innate, prohibitor = (create_hero(code, side) for code, side in (
            ('excel_r206', 1), ('bard', 2), ('excel_r088', 2), ('excel_r063', 2)))
        board = self.arena([(boxer, Position(5, 5)), (target, Position(6, 5)),
                            (innate, Position(5, 6)), (prohibitor, Position(8, 5))],
                           (boxer, prohibitor, target, innate))
        for unit in (target, innate):
            unit.current_hp = unit.max_health = 10
            unit.current_mana = 0
            unit.base_stats.defense = 2
        innate.shields, target.current_hp = 1, 9
        self.assertTrue(innate.magic_immunity)
        cast = self.skill(boxer, 'ring_taunt')
        self.assertCountEqual(board.build_queued_action(cast).target_unit_ids, [target.unit_id, innate.unit_id])
        self.play(board, cast)
        self.assertEqual((innate.current_hp, innate.total_shields(), innate.has_status('擂台嘲讽')),
                         (10, 1, False))
        self.assertEqual((target.current_hp, target.total_shields()), (9, 0))
        taunt = target.get_status('擂台嘲讽')
        self.assertIsNotNone(taunt)
        self.advance(board, prohibitor)
        prohibitor.current_mana = 1.5
        ban = self.skill(prohibitor, 'ethereal_form', target_unit_id=target.unit_id)
        self.play(board, ban)
        self.assertEqual(prohibitor.current_mana, 0)
        self.assertTrue(target.has_status('虚灵'))
        self.assertTrue(target.cannot_attack)
        self.advance(board, target)
        self.assertTrue(target.cannot_attack)
        self.assertFalse(taunt.forces_attack_target(board))
        self.assertFalse(taunt.requirement_active)
        self.assertTrue(taunt.requirement_satisfied)
        with self.assertRaises(ActionError):
            board.perform_action(self.strike(target, boxer))
        self.assertEqual(target.attacks_used, 0)
        target.current_mana = 1
        self.play(board, self.skill(target, 'heal', target_unit_id=target.unit_id))
        self.assertEqual(target.current_mana, 0)
        self.assertGreater(target.current_hp, 9)
        self.play(board, {'type': 'end_turn'})
        self.outcome(innate_magic_immune=innate.magic_immunity, immune_hp=innate.current_hp,
                     immune_shields=innate.total_shields(), immune_mark=False,
                     real_attack_block=True, forced_in_blocked_turn=False,
                     actual_heal=target.current_hp-9, clean_end=not target.has_status('擂台嘲讽'))

    def destroying_the_boxer_releases_another_touched_unit_before_its_turn(self):
        boxer, reserve, striker, other = (create_hero(code, side) for code, side in (
            ('excel_r206', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.arena([(boxer, Position(5, 5)), (reserve, Position(10, 10)),
                            (striker, Position(4, 5)), (other, Position(6, 5))],
                           (boxer, striker, other, reserve))
        boxer.current_hp, boxer.current_mana = 0.5, 0
        striker.current_mana, striker.base_stats.attack = 0, 5
        other.current_mana, other.base_stats.defense = 0, 2
        other.current_hp, other.max_health = 9, 10
        self.play(board, self.skill(boxer, 'ring_taunt'))
        taunt = other.get_status('擂台嘲讽')
        self.assertIsNotNone(taunt)
        self.advance(board, striker)
        self.assertNotIn(boxer.unit_id, board.units)
        self.assertFalse(boxer.alive)
        self.assertEqual((striker.attacks_used, other.current_hp), (1, 9))
        self.advance(board, other)
        self.assertFalse(taunt.forces_attack_target(board))
        other.current_mana = 1
        self.play(board, self.skill(other, 'heal', target_unit_id=other.unit_id))
        self.assertEqual(other.current_mana, 0)
        self.assertGreater(other.current_hp, 9)
        self.play(board, {'type': 'end_turn'})
        self.outcome(boxer_destroyed=True, lethal_attack_consumed=1,
                     other_active_after_source_death=False, other_healed_to=other.current_hp,
                     no_obligation_at_turn_end=not other.has_status('擂台嘲讽'))

    def friendly_opening_attack_does_not_offer_boxer_combo(self):
        boxer, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r206', 1), ('bard', 1), ('bard', 2),
        ))
        board = self.board([(boxer, 5, 5), (ally, 5, 6), (enemy, 10, 8)], (boxer, ally, enemy))
        boxer.current_hp = boxer.max_health = 10
        boxer.current_mana = 1
        ally.base_stats.attack = 5
        self.play(board, self.skill(boxer, 'ring_taunt'))
        board.perform_action({'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), ally)
        window = board.pending_chain
        offered = {option.action_code for option in window.options_by_unit.get(boxer.unit_id, [])} if window else set()
        self.assertNotIn('boxer_block_counter', offered)
        self.settle(board)
        self.assertEqual((ally.attacks_used, boxer.current_hp), (1, 9))
        self.outcome(automatic_friendly_attack=True, combo_offered=False, boxer_hp=boxer.current_hp,
                     attack_uses=ally.attacks_used, offered=sorted(offered))

