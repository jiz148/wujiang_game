"""R195's approved Gale shortlist and a legal manual exception."""

from pathlib import Path

from hero_audit_bestiari_gale_choice import BestiariGaleChoice
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class BestiariGaleShortlist(BestiariGaleChoice):
    def immediate_damage_shortlist_retains_empty_rescue_and_leaves_manual_handoff_legal(self):
        owner, partner, fragile, east, north, west, threat = (
            create_hero(code, side) for code, side in (
                ('excel_r195', 1), ('bard', 1), ('bard', 1), ('bard', 2),
                ('bard', 2), ('bard', 2), ('excel_r168', 2)))
        board = self.tactical_board(
            [(owner, 5, 5), (partner, 1, 8), (fragile, 3, 5), (east, 6, 5),
             (north, 5, 2), (west, 4, 5), (threat, 7, 6)],
            (owner, partner, threat, east, north, west, fragile), signed=True)
        for unit, hp, defense in ((owner, 0.25, 1), (partner, 4, 6), (fragile, 0.25, 2),
                                   (east, 0.75, 2), (north, 2, 2), (west, 1.5, 3), (threat, 4, 3)):
            self.combat_setup(unit, hp=hp, defense=defense)
        owner.base_stats.attack = 3
        partner.base_stats.attack, partner.base_stats.attack_range = 6, 1
        threat.base_stats.attack = 6
        threat.cannot_move = threat.cannot_use_skills = True
        self.assertFalse(board.unit_target_in_range_and_line(partner, west, partner.targeting_range()))
        self.assertIn(owner.unit_id, board.basic_attack_target_ids_for_payload(threat))

        self.save_board(board, owner, '东线击破，北线重伤，西线低收益但独有下一手击破，空线可撤出致命区。')
        gale = owner.get_skill(self.code)
        action = {'kind': 'skill', 'code': self.code, 'mana_cost': 0,
                  'target_mode': gale.target_mode, 'preview': gale.preview(board, owner)}
        legal = [payload for payload in ai.skill_payloads_for_action(board, owner, action)
                 if ai.payload_is_legal(board, payload)]
        retained = gale.ai_legal_shortlist(board, owner, legal, ai._CANDIDATE_PLAN_SERVICES)

        def cells(payload):
            return tuple((cell['x'], cell['y']) for cell in payload['cells'])

        lines = {'east': tuple((x, 5) for x in range(6, 11)),
                 'north': tuple((5, y) for y in range(4, -1, -1)),
                 'west': tuple((x, 5) for x in range(4, -1, -1))}
        for ally in (partner, fragile):
            choice = f'swap:{ally.unit_id}'
            self.assertTrue(set(lines.values()) <= {cells(payload) for payload in legal
                                                    if payload['choice_code'] == choice})
            self.assertEqual({cells(payload) for payload in retained if payload['choice_code'] == choice
                              and board.build_queued_action(payload).target_unit_ids},
                             {lines['east'], lines['north']})
        empty = next((payload for payload in retained
                      if payload['choice_code'] == f'swap:{partner.unit_id}'
                      and not board.build_queued_action(payload).target_unit_ids), None)
        self.assertIsNotNone(empty)

        outcomes = {}
        for label, line in lines.items():
            live = self.restore()
            actor, relay, foe = (live.get_unit(unit.unit_id) for unit in (owner, partner, west))
            move = self.gale(actor, relay, line)
            receipt = live.build_queued_action(move)
            if label == 'west':
                self.assertCountEqual(receipt.target_unit_ids, [west.unit_id, fragile.unit_id])
            self.play(live, move)
            self.assertEqual((actor.position, relay.position), (core.Position(1, 8), self.origin))
            after_gale = tuple(live.units[unit.unit_id].current_hp if unit.unit_id in live.units else 0
                               for unit in (east, north, west, fragile))
            self.advance(live, relay)
            followup = self.attack(relay, foe)
            self.play(live, followup)
            outcomes[label] = dict(action=move, actual_targets=receipt.target_unit_ids, hp_after_gale=after_gale,
                                   followup=followup, west_defeated=west.unit_id not in live.units)
        self.assertEqual({label: (entry['hp_after_gale'], entry['west_defeated'])
                          for label, entry in outcomes.items()},
                         {'east': ((0, 2, 1.5, 0.25), False), 'north': ((0.75, 1, 1.5, 0.25), False),
                          'west': ((0.75, 2, 1, 0), True)})

        skipped = self.restore()
        self.advance(skipped, skipped.get_unit(threat.unit_id))
        self.play(skipped, self.attack(skipped.get_unit(threat.unit_id), skipped.get_unit(owner.unit_id)))
        self.assertNotIn(owner.unit_id, skipped.units)
        rescued = self.restore()
        self.play(rescued, empty)
        attacker = rescued.get_unit(threat.unit_id)
        self.advance(rescued, attacker)
        self.assertNotIn(owner.unit_id, rescued.basic_attack_target_ids_for_payload(attacker))
        relay = rescued.get_unit(partner.unit_id)
        self.play(rescued, self.attack(attacker, relay))
        self.assertEqual((rescued.get_unit(owner.unit_id).current_hp, relay.current_hp), (0.25, 3.5))
        atomic_json(Path('outcome.json'), dict(legal=legal, shortlist=retained, actual_damage=outcomes,
                    retained_empty_rescue=empty, owner_without_swap_defeated=True,
                    owner_after_rescue_hp=0.25, relay_after_rescue_hp=relay.current_hp))
