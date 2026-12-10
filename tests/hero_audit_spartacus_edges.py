"""R196's frozen recipients and legal mounted or restrained allies."""

from pathlib import Path

from hero_audit_spartacus_cooperation import SpartacusCooperationAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.gladiator_core import gladiator_swap_destinations
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ShatterEntryWitness(core.Trait):
    def __init__(self, evader, initial_entrant, damage_entrant):
        super().__init__('回避期间进入原区的对照')
        self.evader_id = evader.unit_id
        self.initial_entrant_id = initial_entrant.unit_id
        self.damage_entrant_id = damage_entrant.unit_id

    def on_owner_action_declared(self, battle, action_type, payload):
        if action_type == 'skill' and payload.get('skill_code') == 'earth_shatter':
            battle.move_unit(battle.get_unit(self.initial_entrant_id), core.Position(8, 4),
                             forced=True, exact_distance=1)

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (reaction.actor_id == self.evader_id and reaction.payload.get('action_code') == 'evasion'
                and declared.payload.get('effect_code') == 'area_damage'
                and declared.payload.get('origin_skill_code') == 'earth_shatter'):
            battle.move_unit(battle.get_unit(self.damage_entrant_id), core.Position(8, 5),
                             forced=True, triggered_by_reaction=True, exact_distance=1)


class SpartacusEdgesAudit(SpartacusCooperationAudit):
    def open_choice(self, board, action=None):
        if action is not None:
            board.perform_action(action)
        while board.pending_chain is not None and board.pending_damage_choice is None:
            board.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(board.pending_damage_choice)
        return board.pending_damage_choice

    @staticmethod
    def response(owner, option):
        return dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=option)

    def shatter_preserves_declared_recipients_through_actual_damage_window(self):
        owner, evader, initial, late, stays, friend = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r164', 2), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.make_board([(owner, 5, 5), (evader, 8, 5), (initial, 9, 4), (late, 9, 5),
                                 (stays, 7, 5), (friend, 2, 2)], (owner, evader, stays))
        for unit in (evader, initial, late, stays, friend):
            unit.max_health = unit.current_hp = 4
            unit.base_stats.defense, unit.shields, unit.current_mana = 4, 0, 0
        evader.current_mana = 1
        owner.traits.append(ShatterEntryWitness(evader, initial, late).bind(owner))
        cast = self.skill(owner, 'earth_shatter')
        original = board.build_queued_action(cast)
        self.assertCountEqual(original.target_unit_ids, (evader.unit_id, stays.unit_id, friend.unit_id))
        board.perform_action(cast)
        child = board.pending_chain
        self.assertIsNotNone(child)
        self.assertEqual((child.current_unit_id(), child.queued_action.payload['effect_code']), (evader.unit_id, 'area_damage'))
        recipients = list(child.queued_action.target_unit_ids)
        self.assertCountEqual(recipients, (evader.unit_id, stays.unit_id, friend.unit_id))
        self.assertEqual(initial.position, core.Position(8, 4))
        evasion = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=9, y=6)
        board.perform_action(evasion)
        self.clear_choices(board)
        damage = [(unit.position.to_dict(), unit.current_hp) for unit in (evader, initial, late, stays, friend)]
        atomic_json(Path('outcome.json'), dict(cast=cast, evasion=evasion, child_recipients=recipients,
                    result=damage, mana=evader.current_mana))
        self.assertNotIn(initial.unit_id, recipients)
        self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (core.Position(9, 6), 4, 0.5))
        self.assertEqual((initial.position, initial.current_hp), (core.Position(8, 4), 4))
        self.assertEqual((late.position, late.current_hp), (core.Position(8, 5), 4))
        self.assertEqual((stays.current_hp, friend.current_hp), (3, 3))

    def skill_swap_offers_the_actual_mount_once_after_incoming_pierce(self):
        owner, rider, source = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r177', 1), ('excel_r191', 2)))
        board = self.make_board([(owner, 4, 5), (rider, 10, 8), (source, 4, 4)], (source, owner, rider))
        mount = board.mounted_unit_for(rider)
        self.assertIsNotNone(mount)
        offset = rider.position.x - mount.position.x, rider.position.y - mount.position.y
        owner.max_health = owner.current_hp = 5
        owner.shields, owner.current_mana = 0, 0
        source.current_mana, source.base_stats.attack = 1.5, 6
        before = [unit.position.to_dict() for unit in (owner, mount, rider)]
        incoming = self.skill(source, 'pierce', cells=[dict(x=4, y=y) for y in (5, 6)])
        prompt = self.open_choice(board, incoming)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('optional_swap', owner.unit_id))
        options = list(prompt['options'])
        self.assertIn(mount.unit_id, options)
        split = False
        if rider.unit_id in options:
            with core.battle_state_rollback(board, ai_probe=False):
                board.perform_action(self.response(owner, rider.unit_id))
                self.clear_choices(board)
                split = board.mounted_unit_for(rider) is mount and rider.position not in board.unit_cells(mount)
        board.perform_action(self.response(owner, mount.unit_id))
        self.clear_choices(board)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, candidates=options, before=before,
                    after=[unit.position.to_dict() for unit in (owner, mount, rider)], split=split, hp=owner.current_hp))
        self.assertNotIn(rider.unit_id, options)
        self.assertEqual((owner.position, owner.current_hp), (core.Position(10, 8), 4))
        self.assertIs(board.mounted_unit_for(rider), mount)
        self.assertEqual(rider.position, mount.position.offset(*offset))
        self.assertEqual(self.state(owner)['duration'], 0)

    def shatter_placement_excludes_bound_ally_and_lists_the_mount_only(self):
        owner, rider, bound, eye = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r177', 1), ('bard', 1), ('excel_r181', 2)))
        board = self.make_board([(owner, 4, 5), (rider, 10, 8), (bound, 7, 5), (eye, 7, 3)], (eye, owner, rider, bound))
        bound.max_health = bound.current_hp = eye.max_health = eye.current_hp = 6
        eye.shields = bound.shields = 0
        mount = board.mounted_unit_for(rider)
        self.assertIsNotNone(mount)
        offset = rider.position.x - mount.position.x, rider.position.y - mount.position.y
        bind = self.skill(eye, 'iro_eye', target_unit_id=bound.unit_id)
        board.perform_action(bind)
        self.clear_choices(board)
        self.assertTrue(bound.has_status('六武冢之眼束缚'))
        self.advance(board, owner)
        first = self.open_choice(board, self.skill(owner, 'earth_shatter'))
        self.assertEqual(first['kind'], 'optional_swap')
        second = self.open_choice(board, self.response(owner, 'decline'))
        self.assertEqual(second['kind'], 'optional_placement')
        options = list(second['options'])
        bound_options = [option for option in options if option.startswith(f'{bound.unit_id}@')]
        announced_false_success = False
        if bound_options:
            with core.battle_state_rollback(board, ai_probe=False):
                board.perform_action(self.response(owner, bound_options[0]))
                self.clear_choices(board)
                announced_false_success = any(f'以天崩地裂将{bound.name}搬到' in row for row in board.logs)
                self.assertEqual(bound.position, core.Position(7, 5))
        selected = next(option for option in options if option.startswith(f'{mount.unit_id}@'))
        board.perform_action(self.response(owner, selected))
        self.clear_choices(board)
        landing = core.Position(*[int(value) for value in selected.split('@')[1].split(',')])
        atomic_json(Path('outcome.json'), dict(bind=bind, options=options, chosen=selected,
                    bound=bound.position.to_dict(), mount=mount.position.to_dict(), rider=rider.position.to_dict(),
                    advertised_bound_success=announced_false_success))
        self.assertFalse(bound_options)
        self.assertFalse(announced_false_success)
        self.assertFalse(any(option.startswith(f'{rider.unit_id}@') for option in options))
        self.assertEqual((bound.position, mount.position), (core.Position(7, 5), landing))
        self.assertEqual(rider.position, landing.offset(*offset))
        self.assertIs(board.mounted_unit_for(rider), mount)

    def skill_swap_searches_for_a_legal_large_ally_anchor(self):
        owner, partner, attacker = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r190', 1), ('excel_r191', 2)))
        board = self.make_board([(owner, 4, 5), (partner, 10, 8), (attacker, 4, 4)],
                                (attacker, owner, partner))
        owner.max_health = owner.current_hp = 5
        owner.current_mana = owner.shields = 0
        attacker.current_mana, attacker.base_stats.attack = 1.5, 6
        old_owner, old_partner = owner.position, partner.position
        board.blocked_cells.add((5, 6))
        self.assertFalse(board.can_place_unit(partner, old_owner, ignore=partner, mover=partner))
        expected = gladiator_swap_destinations(board, owner, partner, via_skill=False)
        self.assertIsNotNone(expected)
        incoming = self.skill(attacker, 'pierce', cells=[dict(x=4, y=y) for y in (5, 6)])
        prompt = self.open_choice(board, incoming)
        self.assertIn(partner.unit_id, prompt['options'])
        board.perform_action(self.response(owner, partner.unit_id))
        self.clear_choices(board)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, hp=owner.current_hp,
                    original=[old_owner.to_dict(), old_partner.to_dict()],
                    actual=[owner.position.to_dict(), partner.position.to_dict()],
                    expected=[cell.to_dict() for cell in expected]))
        self.assertLess(owner.current_hp, owner.max_health)
        self.assertEqual(owner.position, old_partner)
        self.assertNotEqual(partner.position, old_owner)
        self.assertEqual((owner.position, partner.position), expected)
        self.assertTrue(board.can_place_unit(partner, partner.position, ignore=partner, mover=partner))
