"""R191's answered magic-immunity and Standard shortlist boundaries."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_gladiator_claw_choice import EAST, FRONT, GladiatorClawDecisionAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class GivePartnerImmunityDuringClaw(core.Trait):
    def __init__(self, partner_id):
        super().__init__('回避期间的魔免对照')
        self.partner_id = partner_id

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if declared.payload.get('skill_code') == 'gladiator_claw' and reaction.payload.get('action_code') == 'evasion':
            battle.get_unit(self.partner_id).magic_immunity = True


class LacairAnsweredAudit(GladiatorClawDecisionAudit):
    def allied_magic_immunity_blocks_the_partner_but_not_the_casters_own_part(self):
        board, actor, immune, normal, foe = self.claw_board()
        actor.magic_immunity = immune.magic_immunity = True
        skill = actor.get_skill('gladiator_claw')
        start = actor.position, immune.position, normal.position
        denied = self.claw_action(actor, immune)
        normal_cast = self.claw_action(actor, normal)
        choices = {row['code'] for row in skill.preview(board, actor)['selection']['choices']}
        with core.battle_state_rollback(board, ai_probe=False):
            try:
                board.perform_action(denied)
                self.settle(board)
                blocked = False
            except core.ActionError:
                blocked = True
            observations = dict(rejected=blocked, preview=sorted(choices), hp=foe.current_hp,
                                counter=skill.uses_this_turn,
                                positions=[unit.position.to_dict() for unit in (actor, immune, normal)])
        atomic_json(Path('outcome.json'), dict(immune=observations, immune_action=denied,
                    legal_action=normal_cast))
        self.assertTrue(blocked)
        self.assertNotIn(f'swap:{immune.unit_id}', choices)
        self.assertIn(f'swap:{normal.unit_id}', choices)
        self.assertEqual((actor.position, immune.position, normal.position), start)
        self.assertEqual((actor.current_mana, foe.current_hp, foe.total_shields(), skill.uses_this_turn),
                         (0, 1.5, 1, 0))
        result = self.settle_claw(board, normal_cast, actor, normal, (foe,))
        atomic_json(Path('outcome.json'), dict(immune=observations, immune_action=denied,
                    legal_action=normal_cast, legal_result=result, target_hp=foe.current_hp))
        self.assertEqual((actor.position, normal.position, immune.position, foe.current_hp),
                         (start[2], start[0], start[1], 0.5))

    def late_magic_immunity_blocks_only_the_exchange_after_claw_damage(self):
        actor, partner, victim, evader = (create_hero(code, player) for code, player in (
            ('excel_r191', 1), ('bard', 1), ('bard', 2), ('excel_r164', 2)))
        board = self.make_board([(actor, 5, 5), (partner, 4, 8), (victim, 6, 5), (evader, 7, 5)],
                                (actor, evader, victim, partner))
        actor.traits.append(GivePartnerImmunityDuringClaw(partner.unit_id).bind(actor))
        actor.current_mana, evader.current_mana = 0, 0.5
        victim.base_stats.defense, victim.current_hp, victim.current_mana = 2, 2, 0
        start = actor.position, partner.position
        action = self.claw_action(actor, partner)
        self.assertCountEqual(board.build_queued_action(action).target_unit_ids, [victim.unit_id, evader.unit_id])
        board.perform_action(action)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        reaction = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=8, y=5)
        board.perform_action(reaction)
        self.settle(board)
        atomic_json(Path('outcome.json'), dict(action=action,reaction=reaction, hp=victim.current_hp,
                    partner_immune=partner.magic_immunity, uses=actor.get_skill('gladiator_claw').uses_this_turn,
                    actual=[actor.position.to_dict(), partner.position.to_dict()]))
        self.assertTrue(partner.magic_immunity)
        self.assertEqual(victim.current_hp, 1)
        self.assertEqual((actor.position, partner.position), start)
        self.assertEqual(actor.get_skill('gladiator_claw').uses_this_turn, 1)

    def standard_keeps_the_real_finisher_within_three_candidates_per_line(self):
        battle, actor, ranged, short, foe = self.claw_board()
        fillers = [u for u in battle.all_units() if u is not foe and u.player_id == 2][:4]
        decoys = []
        for filler, (x,y) in zip(fillers, ((2, 3), (2, 4), (2, 6), (2, 7)), strict=True):
            battle.remove_unit(filler)
            decoy = create_hero('bard', 1)
            decoy.base_stats.attack_range = 1
            decoy.current_mana = 0
            battle.add_unit(decoy, core.Position(x,y))
            decoys.append(decoy)
        battle.configure_turn_order([u.unit_id for u in (actor, *decoys, ranged, short, foe)])
        battle.start_battle()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        self.save_board(battle, actor, '30单位，同一线六名合法同方，只有范2伙伴可在原地补刀。')
        control = self.restore_signed()
        bad_actor, bad_partner, target = [control.get_unit(u.unit_id) for u in (actor, short, foe)]
        self.settle_claw(control, self.claw_action(bad_actor, bad_partner), bad_actor, bad_partner, (target,))
        self.advance(control, bad_partner)
        with self.assertRaises(core.ActionError):
            control.perform_action(dict(type='attack',unit_id=bad_partner.unit_id,target_unit_id=target.unit_id))
        self.assertEqual(target.current_hp, 0.5)

        kind = type(actor.get_skill('gladiator_claw'))
        native = kind.ai_legal_shortlist
        traces = []
        def observe(skill, world, owner, payloads, shared):
            candidates = list(payloads)
            kept = native(skill, world, owner, candidates, shared)
            if owner.unit_id == actor.unit_id:
                traces.append((candidates, kept))
            return kept

        with patch.object(kind, 'ai_legal_shortlist', observe):
            standard, _ = self.standard(battle, actor)
        self.assertEqual(standard, self.claw_action(actor, ranged))
        self.assertTrue(traces)
        def line_choices(candidates, cells):
            return [p['choice_code'] for p in candidates if p.get('cells')==[cell.to_dict() for cell in cells]]

        for original, selected in traces:
            self.assertGreaterEqual(len(line_choices(original, EAST)), 6)
            self.assertEqual(len(line_choices(selected, EAST)), 3)
            self.assertIn(f'swap:{ranged.unit_id}', line_choices(selected, EAST))
            for pattern in actor.get_skill('gladiator_claw').patterns(battle, actor):
                self.assertLessEqual(len(line_choices(selected, pattern)), 3)
        self.settle_claw(battle, standard, actor, ranged, (foe,))
        self.assertEqual(ranged.position, FRONT)
        self.advance(battle, ranged)
        followup = dict(type='attack',unit_id=ranged.unit_id,target_unit_id=foe.unit_id)
        battle.perform_action(followup)
        self.settle(battle)
        atomic_json(Path('outcome.json'), dict(width=len(line_choices(traces[0][0],EAST)),
                    kept=line_choices(traces[0][1],EAST), chosen=standard, finish=followup, target_alive=foe.alive))
        self.assertNotIn(foe.unit_id,battle.units)

    def real_friendly_chain_leaves_an_immune_recipient_in_place_and_gives_no_bonus(self):
        data = {}
        for immunity in (False, True):
            with self.subTest(immunity=immunity):
                donor, actor, foe = (create_hero(code, side) for code, side in (
                    ('excel_r196', 1), ('excel_r191', 1), ('bard', 2)))
                board = self.make_board([(donor, 4, 5), (actor, 7, 5), (foe, 10, 9)], (donor, actor, foe))
                donor.current_mana, actor.current_mana = 0.5, 2
                actor.magic_immunity = immunity
                before = actor.stat('attack'), actor.max_mana(), actor.current_mana
                action = dict(type='skill', unit_id=donor.unit_id, skill_code='chain_pull',
                               cells=[dict(x=x,y=5) for x in range(5,10)])
                self.assertEqual(board.build_queued_action(action).target_unit_ids, [actor.unit_id])
                board.perform_action(action)
                self.settle(board)
                observed = dict(position=actor.position.to_dict(), attack=actor.stat('attack'),
                                cap=actor.max_mana(), mana=actor.current_mana,
                                donor_mana=donor.current_mana,
                                used=donor.get_skill('chain_pull').uses_this_turn)
                data[str(immunity)] = observed
                atomic_json(Path('outcome.json'),data)
                self.assertEqual((observed['donor_mana'], observed['used']), (0,1))
                self.assertEqual(actor.position, core.Position(7 if immunity else 5, 5))
                expected = before if immunity else (before[0]+1, before[1]+1, before[2])
                self.assertEqual((observed['attack'], observed['cap'], observed['mana']), expected)
                self.assertEqual(actor.has_status('剑斗协同增益'), not immunity)
