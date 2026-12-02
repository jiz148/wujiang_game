"""R192 friendly declarations and public rotation choices under a controlled board change."""
from pathlib import Path
from random import Random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer
from wujiang.tools.ai_stress import atomic_json


class AndrewPublicEdges(MirrorCommonAudit):
    def roar_adds_defense_with_no_damage_and_does_not_redirect_a_friendly_skill(self):
        owner, enemy, ally, donor = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('bard', 2), ('elite_soldier', 1), ('ellie', 1)))
        board = self.make_board([(owner, 2, 5), (enemy, 8, 5), (ally, 7, 5), (donor, 7, 6)],
                                (enemy, owner, donor, ally))
        owner.current_mana = 0
        enemy.base_stats.attack_range = 1
        incoming = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id)
        before = tuple(unit.current_hp for unit in (owner, enemy, ally, donor))
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.play(board, dict(type='chain_react', unit_id=owner.unit_id, action_code='gladiator_roar'))
        after = tuple(unit.current_hp for unit in (owner, enemy, ally, donor))
        self.assertEqual((after, owner.stat('defense'), owner.current_mana), (before, 6, 0))
        self.assertTrue(any('范不足' in line for line in board.logs))
        # The engine's proxy context permits a friendly declaration while the
        # same enemy turn and its active Roar status are still in effect.
        friendly = self.skill(donor, 'experiment', target_unit_id=ally.unit_id)
        with board.controlled_action_context(donor):
            self.play(board, friendly)
        self.assertEqual((board.current_turn_unit(), owner.stat('defense')), (enemy, 6))
        self.assertTrue(ally.has_status('实验倒计时'))
        self.assertFalse(owner.has_status('实验倒计时'))
        atomic_json(Path('outcome.json'), dict(health_before=before, health_after=after,
                    defense_with_roar=6, friendly=friendly, actual_friendly_target=ally.unit_id))

    def rotation_does_not_expose_a_hidden_enemy_or_keep_a_stale_swap(self):
        owner, enemy, partner, hidden = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('bard', 2), ('excel_r190', 1), ('bard', 2)))
        old_owner, old_partner = core.Position(4, 5), core.Position(8, 7)
        board = core.Battle(width=12, height=10)
        board.chess_rng = Random(self.audit_spec['seed'])
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        for unit, position in ((owner, old_owner), (enemy, core.Position(4, 4)),
                               (partner, old_partner), (hidden, core.Position(1, 1))):
            board.add_unit(unit, position)
        board.configure_turn_order([enemy.unit_id, owner.unit_id, partner.unit_id, hidden.unit_id])
        board.start_battle()
        hidden.add_status(InvincibleUntilActionStatus())
        self.assertTrue(hidden.is_stealthed())
        owner.current_hp = owner.max_health = 3
        owner.current_mana = enemy.current_mana = 0
        enemy.base_stats.attack = 8
        board.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=owner.unit_id))
        while board.pending_chain is not None and board.pending_damage_choice is None:
            board.perform_action({'type': 'chain_skip'})
        viewer = battle_state_for_viewer(board, owner.player_id)
        prompt = viewer['pending_damage_choice']
        self.assertEqual((prompt['kind'], prompt['options']), ('rotation', [partner.unit_id]))
        self.assertNotIn(hidden.unit_id, {unit['id'] for unit in viewer['units']})
        self.assertNotIn(hidden.unit_id, repr(prompt))
        self.assertNotIn('action_payload', prompt)
        # Change the test terrain after the original prompt, so the queued
        # action must recompute the locations when the signed choice is applied.
        occupied = {(p.x, p.y) for unit in (owner, enemy, partner, hidden) for p in board.unit_cells(unit)}
        board.blocked_cells = {(x, y) for y in range(board.height) for x in range(board.width)} - occupied
        self.play(board, dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=partner.unit_id))
        self.assertIsNone(board.pending_damage_choice)
        self.assertEqual((owner.position, partner.position, owner.current_hp), (old_owner, old_partner, 2))
        atomic_json(Path('outcome.json'), dict(public_prompt=prompt, hidden_exposed=False, after_hit=owner.current_hp,
                    owner_cell=owner.position.to_dict(), partner_cell=partner.position.to_dict()))
