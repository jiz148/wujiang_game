"""R195 Gale is interrupted when a real reaction removes its caster."""

from pathlib import Path

from hero_audit_bestiari_gale_choice import BestiariGaleChoice
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class GaleCasterDisplacement(core.Trait):
    """Put a controlled legal movement inside an actual enemy Evasion response."""

    def __init__(self, evader, destination):
        super().__init__('暴风结算前位移的定向对照')
        self.evader_id = evader.unit_id
        self.destination = destination

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.action_type == 'skill' and declared.payload.get('skill_code') == 'gladiator_gale'
                and reaction.actor_id == self.evader_id and reaction.payload.get('action_code') == 'evasion'):
            battle.move_unit(self.owner, self.destination, via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, exact_distance=1,
                             tags={f'source:{self.evader_id}'})


class BestiariGaleDeparture(BestiariGaleChoice):
    def gale_preserves_declared_cost_but_does_not_hit_or_swap_when_caster_departs(self):
        hazard, safe = core.Position(5, 6), core.Position(5, 4)
        observations = {}
        for name, destination in (('hazard', hazard), ('safe', safe)):
            owner, ally, evader, remaining, shadow = (create_hero(code, side) for code, side in (
                ('excel_r195', 1), ('bard', 1), ('excel_r164', 2), ('bard', 2), ('excel_r306', 2)))
            initial_ally = core.Position(2, 8)
            board = self.tactical_board([(owner, 5, 5), (ally, 2, 8), (evader, 6, 5),
                                         (remaining, 8, 5), (shadow, 5, 7)],
                                        (shadow, owner, remaining, evader, ally), width=13, height=12)
            self.combat_setup(owner, hp=0.25, defense=1)
            self.combat_setup(evader, hp=4, defense=2)
            self.combat_setup(remaining, hp=4, defense=2)
            owner.current_mana, evader.current_mana, shadow.current_mana = 1, 0.5, 0.5
            self.assertIs(board.current_turn_unit(), shadow)
            setup = self.skill(shadow, 'afterimage', **hazard.to_dict())
            self.play(board, setup)
            self.assertEqual(shadow.current_mana, 0)
            self.assertTrue(any(effect.name == '残影' and effect.position == hazard
                                and effect.source_unit_id == shadow.unit_id for effect in board.field_effects))
            self.advance(board, owner)
            owner.traits.append(GaleCasterDisplacement(evader, destination).bind(owner))
            gale = owner.get_skill(self.code)
            action = self.gale(owner, ally, [(x, 5) for x in range(6, 11)])
            board.perform_action(action)
            chain = board.pending_chain
            self.assertIsNotNone(chain)
            self.assertEqual(chain.current_unit_id(), evader.unit_id)
            self.assertCountEqual(chain.queued_action.target_unit_ids, [evader.unit_id, remaining.unit_id])
            receipt = chain.queued_action.payload['_prepaid_resource_receipt']
            self.assertEqual((receipt['mana_paid'], receipt['turn_uses_paid'], receipt['battle_uses_paid']), (0, 1, 1))
            self.assertIn('evasion', [option['action_code'] for option in board.reaction_snapshot_for(evader)['actions']])
            reply = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=6, y=4)
            self.play(board, reply)
            dead = owner.unit_id not in board.units
            observed = dict(native_hazard=setup, action=action, reaction=reply,
                            forced_landing=destination.to_dict(), queued_receipt=receipt,
                            caster_gone=dead, caster_hp=owner.current_hp, caster_mana=owner.current_mana,
                            caster_uses=gale.uses_this_battle,
                            actor=owner.position and owner.position.to_dict(), ally=ally.position.to_dict(),
                            evader=evader.position.to_dict(), evader_hp=evader.current_hp,
                            remaining_hp=remaining.current_hp)
            observations[name] = observed
            atomic_json(Path('outcome.json'), observations)

            self.assertEqual((evader.position, evader.current_mana, evader.current_hp),
                             (core.Position(6, 4), 0, 4))
            self.assertEqual((owner.current_mana, gale.uses_this_battle), (1, 1))
            if name == 'hazard':
                self.assertTrue(dead)
                self.assertIn(owner.unit_id, {unit.unit_id for unit in board.destroyed_units})
                self.assertEqual((owner.current_hp, ally.position, remaining.current_hp), (0, initial_ally, 4))
            else:
                self.assertFalse(dead)
                self.assertEqual((owner.current_hp, owner.position, ally.position, remaining.current_hp),
                                 (0.25, initial_ally, safe, 3))
            self.assertIsNone(board.pending_chain)
            self.assertIsNone(board.pending_damage_choice)
