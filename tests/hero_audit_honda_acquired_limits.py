"""R212 real acquired area skills: two per own turn, ordinary shields and frozen recipients."""

from hero_audit_honda_release_rules import HondaReleaseRules
from wujiang.tactical.engine.core import ActionError, Position, Trait
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero


class HondaLateEntrant(Trait):
    def __init__(self, code, evader, entrant):
        super().__init__('大型技能宣告受体见证')
        self.code, self.evader, self.entrant = code, evader, entrant
        self.old_cell = evader.position

    def on_chain_reaction_resolved(self, battle, declared, response):
        if (declared.payload.get('skill_code') == self.code and response.actor_id == self.evader.unit_id
                and response.payload.get('action_code') == 'evasion'):
            battle.move_unit(self.entrant, self.old_cell, via_skill=True, forced=True,
                             triggered_by_reaction=True, max_distance=1)


class HondaAcquiredLimits(HondaReleaseRules):
    def area(self, owner, code):
        cells = [Position(x, 5) for x in (6, 7, 8)] if code in ('strong_drill', 'large_pierce') else [
            Position(x, y) for x in (6, 7, 8) for y in (4, 5, 6)]
        return self.skill(owner, code, cells=[cell.to_dict() for cell in cells])

    def both_released_area_skills_can_cast_twice_reject_a_funded_third_and_refresh_on_own_turn(self):
        findings = []
        for code, fee in (('large_pierce', 1.5), ('large_dragon_breath', 2)):
            owner, target, reserve = (create_hero(code, side) for code, side in (
                ('excel_r212', 1), ('excel_r031', 2), ('bard', 2)))
            board = self.arena([(owner, (5, 5)), (target, (8, 5)), (reserve, (14, 9))],
                               (owner, target, reserve))
            owner.add_status(StatModifierStatus('预存一格额外魔量', mana_delta=1), source=reserve)
            owner.gain_mana(1)
            target.current_hp, target.max_health, target.current_mana = 8, 8, 0
            target.base_stats.defense, target.shields = 5, 1
            self.release(board, owner, Position(5, 5))
            skill = owner.get_skill(code)
            self.assertEqual((owner.current_mana, owner.max_mana(), skill.mana_cost, skill.max_uses_per_turn),
                             (6, 6, fee, 2))
            command = self.area(owner, code)
            queued = board.build_queued_action(command)
            self.assertEqual(queued.target_unit_ids, [target.unit_id])
            self.assertFalse(queued.payload.get('ignore_shield'))
            self.play(board, command)
            self.assertEqual((target.current_hp, target.total_shields(), owner.current_mana, skill.uses_this_turn),
                             (8, 0, 6 - fee, 1))
            self.play(board, command)
            self.assertEqual((target.current_hp, owner.current_mana, skill.uses_this_turn, skill.uses_this_battle),
                             (7, 6 - 2 * fee, 2, 2))
            self.assertGreaterEqual(owner.current_mana, fee)
            before_third = owner.current_mana, target.current_hp, skill.uses_this_turn, skill.uses_this_battle
            with self.assertRaises(ActionError):
                board.perform_action(command)
            self.assertEqual((owner.current_mana, target.current_hp, skill.uses_this_turn, skill.uses_this_battle),
                             before_third)
            self.advance(board, target)
            with self.assertRaises(ActionError):
                board.perform_action(command)
            self.assertEqual((owner.current_mana, target.current_hp), (6 - 2 * fee, 7))
            self.advance(board, owner)
            before_refresh_cast = owner.current_mana
            self.assertTrue(skill.can_use(board, owner, command)[0])
            self.play(board, command)
            self.assertEqual((target.current_hp, owner.current_mana, skill.uses_this_turn, skill.uses_this_battle),
                             (6, before_refresh_cast - fee, 1, 3))
            findings.append(dict(skill=code, actual_cost=fee, first_ordinary_shield_consumed_no_hp_loss=True,
                                 second_cast_hp=7, funded_mana_when_third_rejected=before_third[0],
                                 refreshed_own_turn_cast_hp=6, uses_next_turn=1, battle_total_uses=3))
        self.evidence(branches=findings)

    def all_three_area_skills_honor_frozen_receivers_after_actual_evasion_and_entry(self):
        findings = []
        for code, fee in (('strong_drill', 0), ('large_pierce', 1.5), ('large_dragon_breath', 2)):
            owner, evader, staying, entrant = (create_hero(code, side) for code, side in (
                ('excel_r212', 1), ('excel_r168', 2), ('bard', 2), ('bard', 2)))
            anchor = (5, 5) if fee else (4, 5)
            board = self.arena([(owner, anchor), (evader, (8, 5)), (staying, (7, 5)),
                                (entrant, (9, 6))], (owner, evader, staying, entrant))
            for unit in (evader, staying, entrant):
                unit.current_hp, unit.max_health, unit.current_mana = 8, 8, 0
                unit.base_stats.defense = 5 if fee else 3
            evader.current_mana = 0.5
            if fee:
                self.release(board, owner, Position(5, 5))
            else:
                staying.shields = 1
            mana = owner.current_mana
            owner.traits.append(HondaLateEntrant(code, evader, entrant).bind(owner))
            command = self.area(owner, code)
            board.perform_action(command)
            queue = board.pending_chain.queued_action
            self.assertCountEqual(queue.target_unit_ids, [evader.unit_id, staying.unit_id])
            self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
            self.assertIn('evasion', {item.action_code for item in board.pending_chain.options_by_unit[evader.unit_id]})
            self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=9, y=5))
            self.assertEqual((evader.position, entrant.position), (Position(9, 5), Position(8, 5)))
            self.assertEqual((evader.current_hp, staying.current_hp, entrant.current_hp, owner.current_mana),
                             (8, 7 if fee else 8, 8, mana - fee))
            if not fee:
                self.assertEqual(staying.total_shields(), 0)
                self.advance(board, owner)
                self.play(board, command)
                self.assertEqual(staying.current_hp, 7)
            findings.append(dict(skill=code, original_evader_avoided=True, late_entrant_untouched=True,
                                 original_stayer_hp=7, actual_mana_paid=fee,
                                 native_drill_shield_absorbed_first=not fee,
                                 old_tile_now_occupied=entrant.position.to_dict()))
        self.evidence(branches=findings)
