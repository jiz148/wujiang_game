"""R193 Recover Mana settles the originally declared single grid through live Evasion."""

from pathlib import Path
from random import Random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class RecoverManaEvasionEntrant(core.Trait):
    """Set up an alternate actual occupant during the native response window."""

    def __init__(self, evader, entrant):
        super().__init__('回魔原格的后来者对照')
        self.evader_id = evader.unit_id
        self.entrant_id = entrant.unit_id
        self.destination = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.action_type == 'skill' and declared.payload.get('skill_code') == 'recover_mana'
                and reaction.actor_id == self.evader_id and reaction.payload.get('action_code') == 'evasion'):
            entrant = battle.get_unit(self.entrant_id)
            battle.move_unit(entrant, self.destination, via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, exact_distance=1)


class SektoruRecoverGrid(MirrorCommonAudit):
    def recover_mana_lands_at_the_declared_cell_after_a_real_evasion(self):
        old_cell, evaded_cell, entrant_start = (core.Position(*xy) for xy in ((7, 5), (8, 5), (7, 4)))
        observations = {}
        for with_entrant in (False, True):
            caster, evader, entrant = (create_hero(code, side) for code, side in (
                ('excel_r193', 1), ('excel_r164', 2), ('bard', 1)))
            board = core.Battle(width=12, height=10)
            board.chess_rng = Random(self.audit_spec['seed'])
            board.fast_ai_simulation = True
            board.record_live_visual_events = False
            for unit, position in ((caster, core.Position(4, 5)), (evader, old_cell),
                                   (entrant, entrant_start)):
                board.add_unit(unit, position)
            board.configure_turn_order([unit.unit_id for unit in (caster, evader, entrant)])
            board.start_battle()
            self.assertIs(board.current_turn_unit(), caster)
            caster.current_mana, evader.current_mana, entrant.current_mana = 1, 1, 0
            if with_entrant:
                caster.traits.append(RecoverManaEvasionEntrant(evader, entrant).bind(caster))

            cast = self.skill(caster, 'recover_mana', target_unit_id=evader.unit_id)
            board.perform_action(cast)
            chain = board.pending_chain
            self.assertIsNotNone(chain)
            self.assertEqual(chain.current_unit_id(), evader.unit_id)
            self.assertEqual((chain.queued_action.target_cells, chain.queued_action.target_unit_ids),
                             ([old_cell], [evader.unit_id]))
            self.assertIn('evasion', [option['action_code'] for option in
                                     board.reaction_snapshot_for(evader)['actions']])
            self.assertEqual(caster.current_mana, 0)
            reaction = dict(type='chain_react', unit_id=evader.unit_id,
                            action_code='evasion', **evaded_cell.to_dict())
            self.play(board, reaction)
            occupant = board.unit_at(old_cell)
            paid = dict(caster=caster.current_mana, evader=evader.current_mana, entrant=entrant.current_mana)
            misses = [entry for entry in board.logs if '回魔' in entry and '原定格' in entry]
            observations['occupied' if with_entrant else 'empty'] = dict(
                cast=cast, reaction=reaction, original_cell=old_cell.to_dict(),
                occupant=occupant and occupant.unit_id, evader=evader.position.to_dict(),
                entrant=entrant.position.to_dict(), mana=paid, misses=misses)
            atomic_json(Path('outcome.json'), observations)

            self.assertEqual((evader.position, evader.current_mana), (evaded_cell, 0.5))
            self.assertEqual((caster.current_mana, caster.get_skill('recover_mana').uses_this_turn), (0, 1))
            self.assertIs(occupant, entrant if with_entrant else None)
            self.assertEqual((entrant.position, entrant.current_mana),
                             (old_cell, 1) if with_entrant else (entrant_start, 0))
            self.assertEqual(bool(misses), not with_entrant)
            self.assertIsNone(board.pending_chain)
