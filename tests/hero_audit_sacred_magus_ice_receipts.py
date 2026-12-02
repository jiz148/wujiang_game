"""Original Ice Wall recipients and the separate post-damage terrain check."""

from pathlib import Path

from hero_audit_sacred_magus_ice import SacredMagusIceAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class EnterOldIceCell(core.Trait):
    def __init__(self, evader, witness):
        super().__init__('冰墙旧格后来占用者')
        self.evader_id = evader.unit_id
        self.witness_id = witness.unit_id
        self.landing = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == 'ice_wall_summon' and reaction.actor_id == self.evader_id
                and reaction.payload.get('action_code') == 'evasion'):
            witness = battle.get_unit(self.witness_id)
            battle.move_unit(witness, self.landing, via_skill=True, forced=True, triggered_by_reaction=True,
                             max_distance=1, straight_only=True)


class SacredMagusIceReceipts(SacredMagusIceAudit):
    def only_original_staying_recipients_are_hurt_but_terrain_checks_current_occupants(self):
        results = []
        for late_entry in (False, True):
            with self.subTest(late_entry=late_entry):
                actor, evader, guard, witness = [create_hero(code, side) for code, side in (
                    ('excel_r169', 1), ('excel_r168', 2), ('elite_soldier', 2), ('elite_soldier', 2))]
                board = self.make_board([(actor, 5, 5), (evader, 8, 5), (guard, 9, 5), (witness, 8, 4)],
                                        (actor, evader))
                for target in (evader, guard, witness):
                    target.current_hp = target.max_health = 2
                    target.base_stats.defense = 4
                    target.current_mana = 0
                evader.current_mana = 0.5
                if late_entry:
                    actor.traits.append(EnterOldIceCell(evader, witness).bind(actor))
                old_cell = evader.position
                ice = self.ice(actor, [core.Position(x, 5) for x in range(6, 11)])
                board.perform_action(ice)
                self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
                self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [evader.unit_id, guard.unit_id])
                evade = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=8, y=6)
                board.perform_action(evade)
                for _ in range(30):
                    if board.pending_damage_choice is not None or board.pending_chain is None:
                        break
                    board.perform_action({'type': 'chain_skip'})
                self.assertIsNotNone(board.pending_damage_choice)
                options = board.pending_damage_choice['options']
                self.assertEqual('8,5' in options, not late_entry)
                chosen = '7,5' if late_entry else '8,5'
                self.assertIsNone(board.mounted_unit_for(actor))
                self.play(board, self.optional_ice_choice(board, chosen))
                self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (core.Position(8, 6), 2, 0))
                self.assertEqual(guard.current_hp, 1.5)
                self.assertEqual(witness.position, old_cell if late_entry else core.Position(8, 4))
                cells = set(self.walls(board)[0].cells)
                self.assertEqual(old_cell in cells, not late_entry)
                self.assertEqual(actor.position, core.Position(7 if late_entry else 8, 5))
                results.append(dict(late_entry=late_entry, witness_hp=witness.current_hp, original_guard_hp=guard.current_hp,
                                    naked_landing=actor.position.to_dict(), walls=[c.to_dict() for c in
                                        sorted(cells, key=lambda cell: (cell.y, cell.x))]))
                atomic_json(Path('outcome.json'), dict(replays=results))
                self.assertEqual(witness.current_hp, 2)
