"""R212 actual stepwise attacks and movement interruption."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position, Trait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ChargeReplacement(Trait):
    def __init__(self, evader, replacement):
        super().__init__('战国突进旧格见证')
        self.evader, self.replacement, self.declared = evader, replacement, evader.position

    def on_chain_reaction_resolved(self, battle, attack, response):
        if (attack.payload.get('effect_code') == 'sengoku_charge_attack'
                and response.actor_id == self.evader.unit_id and response.payload.get('action_code') == 'evasion'):
            battle.move_unit(self.replacement, self.declared, via_skill=True, forced=True,
                             triggered_by_reaction=True, max_distance=1)


class HondaChargeRules(MirrorCommonAudit):
    def arena(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.settle(board)
        self.assertIs(board.current_turn_unit(), order[0])
        return board

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def charge(self, owner):
        return self.skill(owner, 'sengoku_charge', direction={'dx': 1, 'dy': 0})

    def full_four_steps_each_hit_visible_surrounding_foes_and_allies_as_basic_attacks(self):
        owner, magic_immune, physical_immune, ally = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('excel_r088', 2), ('bard', 2), ('bard', 1)))
        board = self.arena([(owner, 3, 5), (magic_immune, 6, 4), (physical_immune, 8, 4), (ally, 8, 7)],
                           (owner, magic_immune, physical_immune, ally))
        for unit in (magic_immune, physical_immune, ally):
            unit.current_hp = unit.max_health = 10
            unit.base_stats.defense, unit.current_mana = 4, 0
        self.assertTrue(magic_immune.magic_immunity)
        physical_immune.physical_immunity = True
        self.assertEqual(len(board.unit_cells(owner)), 4)
        self.assertTrue(owner.has_flying)
        self.play(board, self.charge(owner))
        self.assertEqual(owner.position, Position(7, 5))
        self.assertEqual((magic_immune.current_hp, physical_immune.current_hp, ally.current_hp), (9.5, 10, 9.5))
        self.assertEqual((owner.attacks_used, owner.normal_move_actions_used, owner.current_mana), (0, 0, 0))
        skill = owner.get_skill('sengoku_charge')
        self.assertEqual(skill.uses_this_turn, 1)
        back = self.skill(owner, skill.code, direction={'dx': -1, 'dy': 0})
        with self.assertRaises(ActionError):
            board.perform_action(back)
        self.evidence(final_anchor=owner.position.to_dict(), enemy_basic_hits=1, friendly_basic_hits=1,
                      ordinary_immune_unchanged=True, spell_immune_lost_hp=0.5, ordinary_action_slots_spent=0)
        self.advance(board, owner)
        self.assertEqual(skill.uses_this_turn, 0)
        self.play(board, back)
        self.assertEqual((owner.position, skill.uses_this_turn, magic_immune.current_hp), (Position(3, 5), 1, 9))

    def real_evasion_into_next_step_stops_previously_open_four_step_charge(self):
        owner, evader, other, spare = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('excel_r164', 2), ('bard', 2), ('bard', 2)))
        board = self.arena([(owner, 3, 5), (evader, 6, 4), (other, 4, 7), (spare, 8, 4)],
                           (owner, evader, other, spare))
        for unit in (evader, other, spare):
            unit.current_hp = unit.max_health = 10
            unit.base_stats.defense, unit.current_mana = 4, 0
        evader.current_mana = 0.5
        skill = owner.get_skill('sengoku_charge')
        self.assertEqual(skill.route(board, owner, (1, 0)), [Position(x, 5) for x in range(4, 8)])
        board.perform_action(self.charge(owner))
        while board.pending_chain.current_unit_id() != evader.unit_id:
            board.perform_action({'type': 'chain_skip'})
        queued = board.pending_chain.queued_action
        self.assertEqual((queued.action_type, queued.display_name), ('attack', '战国突进普攻'))
        self.assertEqual(queued.target_unit_ids, [evader.unit_id])
        self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=6, y=5))
        self.assertEqual((owner.position, evader.position, evader.current_mana), (Position(4, 5), Position(6, 5), 0))
        self.assertEqual((evader.current_hp, other.current_hp, spare.current_hp), (10, 9.5, 10))
        self.assertEqual((owner.attacks_used, owner.normal_move_actions_used, skill.uses_this_turn), (0, 0, 1))
        self.evidence(legal_original_east_steps=4, actually_moved_one_step=True, first_step_other_lost_hp=0.5,
                      evader_hp=evader.current_hp, beyond_new_blocker_hp=spare.current_hp,
                      new_blocking_cell=evader.position.to_dict())

    def rejects_an_initially_incomplete_route_for_player_and_ai(self):
        owner, blocker, other = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('bard', 2), ('bard', 2)))
        board = self.arena([(owner, 3, 5), (blocker, 6, 5), (other, 8, 4)], (owner, blocker, other))
        for unit in (blocker, other):
            unit.current_hp = unit.max_health = 10
            unit.base_stats.defense, unit.current_mana = 4, 0
        action = self.charge(owner)
        skill = owner.get_skill('sengoku_charge')
        self.assertTrue(board.can_place_unit(owner, Position(4, 5), ignore=owner, mover=owner))
        self.assertFalse(board.can_place_unit(owner, Position(5, 5), ignore=owner, mover=owner))
        preview = skill.preview(board, owner)['selection']['directions']
        candidates = skill.ai_payload_candidates(board, owner, {})
        can_use = skill.can_use(board, owner, action)[0]
        rejected = False
        try:
            self.play(board, action)
        except ActionError:
            rejected = True
        shown = any((option['dx'], option['dy']) == (1, 0) for option in preview)
        offered = any(option['direction'] == action['direction'] for option in candidates)
        self.evidence(initial_blocker=blocker.position.to_dict(), initial_legal_steps_in_direction=1,
                      final_anchor=owner.position.to_dict(), hit_already_blocking_enemy=10 - blocker.current_hp,
                      other_hp=other.current_hp, mana=owner.current_mana, charge_uses=skill.uses_this_turn,
                      can_use=can_use, shown_in_preview=shown, offered_to_ai=offered, action_rejected=rejected)
        self.assertFalse(can_use)
        self.assertFalse(shown)
        self.assertFalse(offered)
        self.assertTrue(rejected)
        self.assertEqual((owner.position, blocker.current_hp, other.current_hp, owner.current_mana,
                          skill.uses_this_turn), (Position(3, 5), 10, 10, 0, 0))

    def ordinary_charge_hit_falls_on_new_valid_occupant_of_the_original_cell(self):
        owner, evader, replacement = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('excel_r164', 2), ('bard', 2)))
        board = self.arena([(owner, 3, 5), (evader, 6, 4), (replacement, 5, 3)], (owner, evader, replacement))
        for target in (evader, replacement):
            target.current_hp = target.max_health = 10
            target.base_stats.defense, target.current_mana = 4, 0
        evader.current_mana = 0.5
        owner.traits.append(ChargeReplacement(evader, replacement).bind(owner))
        board.perform_action(self.charge(owner))
        queued = board.pending_chain.queued_action
        self.assertEqual((queued.action_type, queued.target_unit_ids, queued.target_cells),
                         ('attack', [evader.unit_id], [Position(6, 4)]))
        self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=6, y=3))
        self.evidence(old_target_real_position=evader.position.to_dict(),
                      new_occupant_actual_position=replacement.position.to_dict(),
                      new_occupant_actual_hp=replacement.current_hp, owner_final=owner.position.to_dict())
        self.assertEqual((evader.position, replacement.position), (Position(6, 3), Position(6, 4)))
        self.assertEqual((evader.current_hp, replacement.current_hp, owner.position), (10, 9.5, Position(7, 5)))

    def sideways_knockback_between_real_charge_attacks_stops_the_original_line(self):
        owner, reactor, off_line = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('fire_funeral', 2), ('bard', 2)))
        board = self.arena([(owner, 3, 5), (reactor, 4, 4), (off_line, 7, 8)], (owner, reactor, off_line))
        reactor.current_mana = 1
        off_line.current_hp = off_line.max_health = 10
        off_line.base_stats.defense, off_line.current_mana = 4, 0
        self.assertEqual(owner.get_skill('sengoku_charge').route(board, owner, (1, 0)), [Position(x, 5) for x in range(4, 8)])
        board.perform_action(self.charge(owner))
        window = board.pending_chain
        self.assertEqual((owner.position, window.current_unit_id()), (Position(4, 5), reactor.unit_id))
        self.assertIn('knockback', {option.action_code for option in window.options_by_unit[reactor.unit_id]})
        self.play(board, dict(type='chain_react', unit_id=reactor.unit_id, action_code='knockback'))
        self.evidence(actual_final=owner.position.to_dict(), off_original_line_unit_hp=off_line.current_hp,
                      reactor_mana=reactor.current_mana, current_logs=board.logs[-18:])
        self.assertEqual((owner.position, off_line.current_hp, reactor.current_mana), (Position(4, 6), 10, 0))

    def roar_cooldown_blocks_three_personal_turns_and_allows_real_fourth_use(self):
        owner, foe = [create_hero(code, side) for code, side in (('excel_r212', 1), ('bard', 2))]
        board = self.arena([(owner, 4, 4), (foe, 12, 10)], (owner, foe))
        owner.current_hp, owner.max_health = 1.5, 4
        code = 'sengoku_roar'
        skill = owner.get_skill(code)
        action = self.skill(owner, code)
        self.assertTrue(owner.get_skill('honda_limit_release').is_ultimate)
        self.play(board, action)
        self.assertEqual((owner.current_hp, owner.current_mana, skill.cooldown_remaining), (4, 0, 4))
        for remaining in (3, 2, 1, 0):
            self.advance(board, foe)
            self.assertEqual(skill.cooldown_remaining, remaining)
            self.advance(board, owner)
            self.assertEqual(skill.cooldown_remaining, remaining)
            if remaining:
                with self.assertRaises(ActionError):
                    board.perform_action(action)
        owner.current_hp -= 0.5
        self.play(board, action)
        self.assertEqual((owner.current_hp, owner.current_mana, skill.cooldown_remaining), (4, 0, 4))
        self.evidence(rejected_personal_turns=[1, 2, 3], actual_recast_personal_turn=4, mana_paid=0)

    def roar_can_refresh_a_spent_attack_even_when_healing_is_blocked(self):
        owner, foe = [create_hero(code, side) for code, side in (('excel_r212', 1), ('bard', 2))]
        board = self.arena([(owner, 4, 4), (foe, 9, 10)], (owner, foe))
        owner.current_hp, owner.max_health, owner.cannot_heal = 1.5, 4, True
        drill = owner.get_skill('strong_drill')
        prior = self.skill(owner, drill.code, cells=[dict(x=5, y=y) for y in (1, 2, 3)])
        self.play(board, prior)
        self.assertEqual(drill.uses_this_turn, 1)
        self.play(board, self.skill(owner, 'sengoku_roar'))
        self.assertEqual((owner.current_hp, owner.current_mana, drill.uses_this_turn), (1.5, 0, 0))
        self.play(board, prior)
        self.assertEqual(drill.uses_this_turn, 1)
        self.evidence(actual_hp_not_healed=1.5, drill_used_twice_after_legal_refresh=True)
