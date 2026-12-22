"""R206 Ring Taunt's frozen recipients and mandatory attack contracts."""

import json
import random
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BoxerRingContracts(MirrorCommonAudit):
    def registered_boxer_has_its_public_class_stats_and_native_kit(self):
        owner = create_hero('excel_r206', 1)
        self.assertEqual((owner.level, owner.role, owner.attribute, owner.race), (5, '勇者', '土', '人类'))
        self.assertEqual(tuple(owner.stat(key) for key in ('attack', 'defense', 'speed', 'attack_range', 'mana')),
                         (3, 4, 3, 1, 3))
        self.assertEqual(set(owner.skill_map()), {'protection', 'fly_leap', 'pierce', 'ring_taunt', 'boxer_block_counter'})
    def arena(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=12, height=12)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, cell in pieces:
            board.add_unit(unit, cell)
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])
        return board

    @staticmethod
    def outcome(**record):
        atomic_json(Path('outcome.json'), record)

    @staticmethod
    def strike(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def step(actor, cell):
        return dict(type='move', unit_id=actor.unit_id, **cell.to_dict())

    def attempt(self, board, command):
        try:
            self.play(board, command)
        except ActionError as exc:
            return str(exc)
        return None

    def ring_hits_only_original_recipients_still_in_the_frozen_ring(self):
        boxer, reactor, stays, departs, enters, shifted = (
            create_hero(code, side) for code, side in (
                ('excel_r206', 1), ('excel_r231', 2), ('bard', 1), ('excel_r162', 2),
                ('bard', 2), ('bard', 2)))
        origin, pushed = Position(5, 5), Position(4, 5)
        board = self.arena(
            [(boxer, origin), (reactor, Position(6, 5)), (stays, Position(6, 6)),
             (departs, Position(4, 4)), (enters, Position(7, 4)), (shifted, Position(3, 6))],
            (boxer, reactor, stays, departs, enters, shifted),
        )
        board.blocked_cells.update({(6, 3), (6, 7)})
        for target in (reactor, stays, departs, enters, shifted):
            target.current_hp = target.max_health = 10
            target.current_mana, target.base_stats.defense = 0, 2
        reactor.current_mana = 1
        boxer.current_mana = 0
        ring = self.skill(boxer, 'ring_taunt')
        board.perform_action(ring)
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        self.assertEqual(pending.current_unit_id(), reactor.unit_id)
        self.assertIn('knockback', {option.action_code for option in pending.options_by_unit[reactor.unit_id]})
        declared = set(pending.queued_action.target_unit_ids)
        self.assertEqual(declared, {reactor.unit_id, stays.unit_id, departs.unit_id})
        frozen = set(pending.queued_action.target_cells)
        self.assertIn(stays.position, frozen)
        self.assertNotIn(shifted.position, frozen)
        for mover, landing in ((departs, Position(3, 4)), (enters, Position(6, 4))):
            move = board.move_unit(mover, landing, via_skill=True, forced=True, max_distance=1)
            self.assertFalse(move.cancelled)
            self.assertEqual(mover.position, landing)
        self.assertIs(board.pending_chain, pending)
        self.assertNotIn(departs.position, frozen)
        self.assertIn(enters.position, frozen)
        self.play(board, dict(type='chain_react', unit_id=reactor.unit_id, action_code='knockback'))
        self.assertEqual(boxer.position, pushed)
        self.assertEqual((stays.position, enters.position), (Position(6, 6), Position(6, 4)))
        self.assertEqual(reactor.current_mana, 0)
        live = (reactor, stays, departs, enters, shifted)
        settled = [(unit.current_hp, unit.has_status('擂台嘲讽')) for unit in live]
        uses = boxer.get_skill('ring_taunt').uses_this_turn
        with self.assertRaises(ActionError):
            board.perform_action(ring)
        self.outcome(original_ids=sorted(declared), original_cells=[cell.to_dict() for cell in
                     sorted(frozen, key=lambda p: (p.y, p.x))], caster_after=boxer.position.to_dict(),
                     actual_settlement=settled, reactor_shields=reactor.total_shields(),
                     caster_mana=boxer.current_mana, ring_uses=uses, repeat_rejected=True)
        self.assertEqual((uses, boxer.current_mana), (1, 0))
        self.assertEqual(reactor.total_shields(), 0)
        self.assertEqual(settled, [(10, True), (10, True), (10, False), (10, False), (10, False)])
        self.assertEqual(frozen, {origin.offset(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y})

    def taunted_unit_can_end_after_the_opening_attack_or_after_no_legal_attack(self):
        def replay(adjacent):
            boxer, foe = create_hero('excel_r206', 1), create_hero('excel_r162', 2)
            board = self.arena([(boxer, Position(5, 5)), (foe, Position(6, 5))], (boxer, foe))
            foe.base_stats.speed, foe.base_stats.defense, foe.base_stats.attack = 1, 2, 5
            foe.current_hp = foe.max_health = boxer.current_hp = boxer.max_health = 10
            foe.current_mana = boxer.current_mana = 0
            self.play(board, self.skill(boxer, 'ring_taunt'))
            status = foe.get_status('擂台嘲讽')
            self.assertIsNotNone(status)
            self.assertFalse(status.forces_attack_target(board))
            if not adjacent:
                self.play(board, self.step(boxer, Position(2, 5)))
            self.advance(board, foe)
            self.assertEqual((foe.attacks_used, boxer.current_hp), (1, 9) if adjacent else (0, 10))
            self.assertFalse(status.forces_attack_target(board))
            self.assertTrue(status.requirement_satisfied)
            if not adjacent:
                self.assertGreater(board.distance_between_units(foe, boxer), foe.targeting_range() + foe.stat('speed'))
            original_turn = board.turn_number
            skipped = self.attempt(board, {'type': 'end_turn'})
            self.assertIsNone(foe.get_status('擂台嘲讽'))
            return dict(rejection=skipped, same_turn=board.turn_number == original_turn, attacks=foe.attacks_used)

        cannot_reach, adjacent = replay(False), replay(True)
        self.outcome(adjacent=adjacent, cannot_reach=cannot_reach)
        self.assertEqual(cannot_reach, dict(rejection=None, same_turn=False, attacks=0))
        self.assertEqual(adjacent, dict(rejection=None, same_turn=False, attacks=1))

    def opening_area_attack_spends_one_allowance_even_when_protected(self):
        boxer, area_user, other = (create_hero(code, side) for code, side in (
            ('excel_r206', 1), ('excel_r203', 2), ('bard', 1)))
        board = self.arena([(boxer, Position(5, 5)), (area_user, Position(6, 5)),
                            (other, Position(7, 6))], (boxer, area_user, other))
        boxer.current_mana, area_user.current_mana, other.current_mana = 1, 0, 0
        boxer.current_hp = boxer.max_health = 10
        area_user.current_hp = area_user.max_health = 10
        other.current_hp = other.max_health = 10
        other.base_stats.defense, area_user.base_stats.defense = 2, 2
        self.play(board, self.skill(boxer, 'ring_taunt'))
        status = area_user.get_status('擂台嘲讽')
        self.assertIsNotNone(status)
        self.assertFalse(other.has_status('擂台嘲讽'))
        board.perform_action({'type': 'end_turn'})
        window = board.pending_chain
        self.assertIsNotNone(window)
        self.assertIs(board.current_turn_unit(), area_user)
        self.assertEqual((window.queued_action.action_type, window.queued_action.actor_id), ('attack', area_user.unit_id))
        self.assertCountEqual(window.queued_action.target_unit_ids, [boxer.unit_id])
        self.assertIn(boxer.position, window.queued_action.target_cells)
        self.assertEqual((window.current_unit_id(), area_user.attacks_used), (boxer.unit_id, 0))
        self.assertIn('protection', {option.action_code for option in window.options_by_unit[boxer.unit_id]})
        self.play(board, dict(type='chain_react', unit_id=boxer.unit_id, action_code='protection'))
        after_required = (area_user.attacks_used, boxer.current_hp, boxer.current_mana,
                          boxer.total_shields(), status.forces_attack_target(board))
        self.assertEqual(after_required, (1, 10, 0, 1, False))
        other_only = dict(type='attack', unit_id=area_user.unit_id, cells=[dict(x=7, y=5)])
        self.play(board, other_only)
        after_second = (area_user.attacks_used, other.current_hp)
        self.assertEqual(after_second, (2, 9))
        self.outcome(automatic_targets=window.queued_action.target_unit_ids,
                     after_required=after_required, after_second=after_second)

    def taunt_automatically_attacks_only_if_reachable_when_the_turn_opens(self):
        def setup(*, boxer_retreats):
            boxer, foe = create_hero('excel_r206', 1), create_hero('excel_r162', 2)
            board = self.arena([(boxer, Position(5, 5)), (foe, Position(6, 5))], (boxer, foe))
            boxer.current_mana = foe.current_mana = 0
            boxer.current_hp = boxer.max_health = foe.current_hp = foe.max_health = 10
            foe.base_stats.attack, foe.base_stats.speed = 5, 3
            self.play(board, self.skill(boxer, 'ring_taunt'))
            if boxer_retreats:
                self.play(board, self.step(boxer, Position(3, 5)))
            self.advance(board, foe)
            self.assertIs(board.current_turn_unit(), foe)
            return board, boxer, foe

        approach, resting_boxer, approacher = setup(boxer_retreats=True)
        self.assertEqual(approach.distance_between_units(approacher, resting_boxer), 3)
        distant_start = (approacher.attacks_used, resting_boxer.current_hp)
        self.play(approach, self.step(approacher, Position(4, 5)))
        after_walking = (approacher.attacks_used, resting_boxer.current_hp)
        self.play(approach, self.strike(approacher, resting_boxer))
        manual_attack = (approacher.attacks_used, resting_boxer.current_hp)

        early, _, early_foe = setup(boxer_retreats=True)
        early_pass = self.attempt(early, {'type': 'end_turn'})
        self.assertEqual(early_foe.attacks_used, 0)

        retreat, retreat_boxer, retreat_foe = setup(boxer_retreats=False)
        adjacent_start = (retreat_foe.attacks_used, retreat_boxer.current_hp)
        retreat_command = self.step(retreat_foe, Position(9, 5))
        step_result = self.attempt(retreat, retreat_command)
        retreat_pass = self.attempt(retreat, {'type': 'end_turn'})
        self.outcome(distant_start=distant_start, after_walking=after_walking,
                     manual_attack=manual_attack, early_end_rejection=early_pass,
                     adjacent_start=adjacent_start, retreat_rejection=step_result,
                     retreat_position=retreat_foe.position.to_dict(), retreat_end_rejection=retreat_pass,
                     attacks_spent_before_retreat_end=retreat_foe.attacks_used)
        self.assertEqual((distant_start, after_walking, manual_attack), ((0, 10), (0, 10), (1, 9)))
        self.assertIsNone(early_pass)
        self.assertEqual(adjacent_start, (1, 9))
        self.assertEqual(retreat_foe.position, Position(9, 5))
        self.assertEqual((step_result, retreat_pass, retreat_foe.attacks_used), (None, None, 1))

    def a_new_formal_ring_replaces_the_older_attack_target(self):
        cat, boxer, foe = (create_hero(code, side) for code, side in (
            ('excel_r142', 1), ('excel_r206', 1), ('excel_r162', 2)))
        board = self.arena([(cat, Position(3, 5)), (boxer, Position(7, 5)), (foe, Position(6, 5))],
                           (cat, boxer, foe))
        foe.current_hp = foe.max_health = 10
        foe.current_mana = 0
        foe.base_stats.attack_range = 4
        self.play(board, self.skill(cat, 'cat_taunt_roar'))
        self.assertTrue(foe.has_status('嘲讽之吼'))
        self.advance(board, boxer)
        self.play(board, self.skill(boxer, 'ring_taunt'))
        self.assertFalse(foe.has_status('嘲讽之吼'))
        effects = [status for status in foe.statuses if hasattr(status, 'required_attack_target_id')]
        self.assertEqual([status.required_attack_target_id for status in effects], [boxer.unit_id])
        cat_hp, boxer_hp = cat.current_hp, boxer.current_hp
        self.advance(board, foe)
        self.assertTrue(board.unit_target_in_range_and_line(foe, cat, 4))
        self.assertEqual((foe.attacks_used, cat.current_hp), (1, cat_hp))
        self.assertLess(boxer.current_hp, boxer_hp)
        self.assertFalse(effects[0].forces_attack_target(board))
        self.outcome(automatic_target=boxer.unit_id, old_target_untouched=cat.current_hp==cat_hp,
                     attacks=foe.attacks_used, damage=boxer_hp-boxer.current_hp)

    def only_actual_basic_damage_heals_and_mana_pierce_clips_at_the_board_edge(self):
        boxer, shielded, immune = (create_hero(code, side) for code, side in (
            ('excel_r206', 1), ('bard', 2), ('bard', 2)))
        board = self.arena([(boxer, Position(1, 5)), (shielded, Position(0, 5)),
                            (immune, Position(1, 6))], (boxer, shielded, immune))
        boxer.current_hp, boxer.max_health, boxer.current_mana = 1.875, 2, 1.5
        for victim in (shielded, immune):
            victim.current_hp = victim.max_health = 10
            victim.current_mana = 0
            victim.base_stats.defense = 2
        shielded.shields = 1
        immune.physical_immunity = True
        self.play(board, self.strike(boxer, shielded))
        self.assertEqual((shielded.current_hp, shielded.total_shields(), boxer.current_hp), (10, 0, 1.875))
        self.play(board, self.strike(boxer, immune))
        self.assertEqual((immune.current_hp, boxer.current_hp, boxer.attacks_used), (10, 1.875, 2))
        pierce = self.skill(boxer, 'pierce', cells=[dict(x=0, y=5)])
        queued = board.build_queued_action(pierce)
        self.assertEqual((queued.target_cells, queued.target_unit_ids), ([Position(0, 5)], [shielded.unit_id]))
        self.play(board, pierce)
        self.assertEqual((shielded.current_hp, boxer.current_hp, boxer.current_mana), (9, 1.875, 0))
        self.advance(board, boxer)
        before = shielded.current_hp
        self.play(board, self.strike(boxer, shielded))
        self.assertEqual((before - shielded.current_hp, boxer.current_hp), (1, 2))
        self.outcome(blocked_and_immune_no_lifesteal=True, clipped_pierce_paid=1.5, clipped_pierce_damage=1,
                     real_final_attack_damage=1, real_capped_heal=0.125)

    def ring_taunt_causes_no_damage_even_when_attack_exceeds_defense(self):
        from wujiang.tactical.skill_damage_catalog import skill_declares_damage

        losses = []
        for attack in (3, 4):
            boxer, foe = create_hero('excel_r206', 1), create_hero('excel_r162', 2)
            board = self.arena([(boxer, Position(5, 5)), (foe, Position(6, 5))], (boxer, foe))
            boxer.base_stats.attack, foe.base_stats.defense = attack, 3
            foe.current_hp, foe.max_health, foe.current_mana = 10, 10, 0
            self.assertEqual(foe.total_shields(), 0)
            self.assertFalse(skill_declares_damage(boxer.get_skill('ring_taunt')))
            self.play(board, self.skill(boxer, 'ring_taunt'))
            losses.append(10 - foe.current_hp)
            self.assertTrue(foe.has_status('擂台嘲讽'))
        self.assertEqual(losses, [0, 0])
        self.outcome(base_attack_3_loss=losses[0], effective_attack_4_loss=losses[1])

    def pierce_selection_keeps_the_first_cell_highlighted_when_the_second_is_clicked(self):
        import quickjs

        boxer, near, far = (create_hero(code, side) for code, side in (
            ('excel_r206', 1), ('bard', 2), ('bard', 2)))
        board = self.arena([(boxer, Position(5, 5)), (near, Position(6, 5)), (far, Position(7, 5))],
                           (boxer, near, far))
        boxer.current_mana = 1.5
        for foe in (near, far):
            foe.current_hp = foe.max_health = 10
            foe.current_mana = 0
            foe.base_stats.defense = 2
        action = next(item for item in board.action_snapshot_for(boxer)['actions'] if item['code'] == 'pierce')
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = '
                  + json.dumps(action) + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                    'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false; '
                    'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey));')
        targeting = Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js'
        view.eval('\n'.join(line.removeprefix('export ') for line in targeting.read_text(encoding='utf-8').splitlines()
                            if not line.startswith('import ')))

        def check_stage(cells, ready):
            view.eval('setStagedPatternCells(' + json.dumps(cells) + ');')
            selected, highlighted, can_commit = json.loads(view.eval(
                'JSON.stringify([stagedPatternCells(action), [...currentPreview().secondaryCellKeys], '
                'canCompleteTargetSelection()])'))
            self.assertEqual((selected, can_commit), (cells, ready))
            self.assertCountEqual(highlighted, [f'{cell["x"]},{cell["y"]}' for cell in cells])
            return self.skill(boxer, 'pierce', cells=selected), highlighted

        first_cell = near.position.to_dict()
        partial, first_highlights = check_stage([first_cell], False)
        with self.assertRaises(ActionError):
            board.perform_action(partial)
        self.assertEqual((boxer.current_mana, near.current_hp, far.current_hp), (1.5, 10, 10))
        ready, both_highlights = check_stage([first_cell, far.position.to_dict()], True)
        self.play(board, ready)
        self.assertEqual((boxer.current_mana, near.current_hp, far.current_hp), (0, 9, 9))
        self.outcome(first_highlights=first_highlights, both_highlights=both_highlights,
                     actual_action=ready, damage=[1, 1])

