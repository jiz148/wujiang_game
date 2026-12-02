"""R195's declared damage targets remain separate from the allied exchange."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class GaleEvasionWitness(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('六格外回避中的进入对照')
        self.evader = evader.unit_id
        self.entrant = entrant.unit_id

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == 'gladiator_gale' and reaction.actor_id == self.evader
                and reaction.payload.get('action_code') == 'evasion'):
            for unit_id, destination in ((self.owner.unit_id, core.Position(4, 4)),
                                         (self.entrant, core.Position(7, 5))):
                battle.move_unit(battle.get_unit(unit_id), destination, forced=True,
                                 triggered_by_reaction=True, via_skill=True, exact_distance=1)


class BestiariGaleEdges(MirrorCommonAudit):
    def gale(self, owner, ally, y=5, start=5):
        return self.skill(owner, 'gladiator_gale', choice_code=f'swap:{ally.unit_id}',
                          cells=[dict(x=x, y=y) for x in range(start, start + 5)])

    def open_turn_offers_attack_move_both_paid_skills_and_a_profitable_gale(self):
        owner, relay, first, second = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(owner, 5, 5), (relay, 9, 8), (first, 6, 5), (second, 8, 5)],
                                (owner, first, second, relay))
        owner.current_mana = 3
        for enemy in (first, second):
            enemy.current_hp, enemy.base_stats.defense, enemy.shields = 0.75, 2, 0
        gale = self.gale(owner, relay, start=6)
        actions = [gale, self.skill(owner, 'shensu'),
                   self.skill(owner, 'pierce', cells=[dict(x=x, y=5) for x in (6, 7)]),
                   dict(type='attack', unit_id=owner.unit_id, target_unit_id=first.unit_id),
                   dict(type='move', unit_id=owner.unit_id, x=5, y=7)]
        for action in actions:
            self.assertIsNotNone(board.build_queued_action(action))
        self.save_board(board, owner, '30单位，全部能力及通常移动与普攻均可，所有背景同方按正式规则成为潜在换位受体。')
        self.play(board, gale)
        self.assertNotIn(first.unit_id, board.units)
        self.assertNotIn(second.unit_id, board.units)
        self.assertEqual((owner.position, relay.position, owner.current_mana),
                         (core.Position(9, 8), core.Position(5, 5), 3))
        atomic_json(Path('outcome.json'), dict(legal_actions=actions, actual=gale,
                    destroyed=[first.unit_id, second.unit_id], mana=owner.current_mana))

    def declared_gale_hits_staying_recipients_after_real_evasion_and_ignores_an_entrant(self):
        owner, ally, evader, entrant, stays = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('bard', 1), ('excel_r164', 2), ('bard', 2), ('bard', 2)))
        board = self.make_board([(owner, 5, 5), (ally, 3, 7), (evader, 6, 5), (entrant, 7, 4), (stays, 8, 5)],
                                (owner, evader, stays))
        for foe in (evader, entrant, stays):
            foe.current_hp = foe.max_health = 4
            foe.base_stats.defense, foe.current_mana, foe.shields = 2, 0, 0
        evader.current_mana = 1
        witness = GaleEvasionWitness(evader, entrant).bind(owner)
        owner.traits.append(witness)
        payload = self.gale(owner, ally, start=6)
        board.perform_action(payload)
        chain = board.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.current_unit_id(), evader.unit_id)
        self.assertCountEqual(chain.queued_action.target_unit_ids, [evader.unit_id, stays.unit_id])
        self.assertEqual([cell.to_dict() for cell in chain.queued_action.target_cells], payload['cells'])
        reply = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=6, y=4)
        self.play(board, reply)
        actual = [dict(position=unit.position.to_dict(), hp=unit.current_hp) for unit in (evader, entrant, stays)]
        atomic_json(Path('outcome.json'), dict(declared=payload, reply=reply, damage=actual,
                    swap=[owner.position.to_dict(), ally.position.to_dict()], paid_evasion=evader.current_mana))
        self.assertEqual(actual, [dict(position=dict(x=x, y=y), hp=hp)
                                  for x, y, hp in ((6, 4, 4), (7, 5, 4), (8, 5, 3))])
        self.assertEqual((owner.position, ally.position), (core.Position(3, 7), core.Position(4, 4)))
        self.assertEqual(evader.current_mana, 0.5)
        self.assertFalse(owner.has_status('剑斗双移'))

    def losing_the_selected_ally_does_not_undo_gale_damage(self):
        owner, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('bard', 1), ('bard', 2)))
        board = self.make_board([(owner, 4, 5), (ally, 6, 5), (enemy, 5, 5)], (owner, enemy, ally))
        for victim in (ally, enemy):
            victim.base_stats.defense, victim.shields, victim.current_mana = 2, 0, 0
        ally.current_hp, enemy.current_hp, enemy.max_health = 0.25, 4, 4
        payload = self.gale(owner, ally)
        self.assertCountEqual(board.build_queued_action(payload).target_unit_ids, [ally.unit_id, enemy.unit_id])
        self.play(board, payload)
        atomic_json(Path('outcome.json'), dict(action=payload, ally_destroyed=ally.unit_id not in board.units,
                    enemy_hp=enemy.current_hp, owner=owner.position.to_dict()))
        self.assertNotIn(ally.unit_id, board.units)
        self.assertEqual((enemy.current_hp, owner.position), (3, core.Position(4, 5)))
        self.assertEqual(owner.get_skill('gladiator_gale').uses_this_turn, 1)
        self.assertTrue(any('交换对象已离场' in entry for entry in board.logs))

    def an_eye_bound_partner_is_unusable_while_a_free_partner_still_swaps(self):
        owner, bound, free, foe, eye = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('bard', 1), ('bard', 1), ('bard', 2), ('excel_r181', 2)))
        board = self.make_board([(owner, 4, 5), (bound, 8, 6), (free, 4, 9), (foe, 5, 5), (eye, 8, 4)],
                                (eye, owner, foe, bound))
        foe.current_hp = foe.max_health = 4
        foe.base_stats.defense, foe.shields, bound.shields = 2, 0, 0
        bind = self.skill(eye, 'iro_eye', target_unit_id=bound.unit_id)
        self.play(board, bind)
        self.assertTrue(bound.has_status('六武冢之眼束缚'))
        self.advance(board, owner)
        before = bound.position
        skill = owner.get_skill('gladiator_gale')
        options = [entry['code'] for entry in skill.preview(board, owner)['selection']['choices']]
        rejected = self.gale(owner, bound)
        with core.battle_state_rollback(board, ai_probe=False):
            try:
                self.play(board, rejected)
            except core.ActionError:
                bound_moved = False
            else:
                bound_moved = bound.position != before
        self.assertIn(f'swap:{free.unit_id}', options)
        legal = self.gale(owner, free)
        self.play(board, legal)
        atomic_json(Path('outcome.json'), dict(bind=bind, rejected=rejected, legal=legal, options=options,
                    bound_moved_in_counterexample=bound_moved, spent=skill.uses_this_turn, enemy_hp=foe.current_hp))
        self.assertNotIn(f'swap:{bound.unit_id}', options)
        self.assertFalse(bound_moved)
        self.assertEqual((owner.position, free.position, bound.position, foe.current_hp),
                         (core.Position(4, 9), core.Position(4, 5), before, 3))
