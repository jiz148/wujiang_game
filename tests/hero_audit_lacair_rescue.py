"""R191 choice after a low-health ally comes under an imminent real attack."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_gladiator_claw_choice import EAST, GladiatorClawDecisionAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LacairRescueAudit(GladiatorClawDecisionAudit):
    def standard_keeps_the_partner_whose_swap_prevents_the_incoming_defeat(self):
        battle, actor, at_risk, short, foe = self.claw_board()
        actor.current_hp = actor.max_health = 4
        at_risk.current_hp, at_risk.base_stats.attack_range = 0.25, 1
        fillers = [u for u in battle.all_units() if u is not foe and u.player_id == 2][:4]
        extra = []
        for filler, point in zip(fillers, ((2,9),(3,2),(3,3),(3,4)), strict=True):
            battle.remove_unit(filler)
            unit = create_hero('bard', 2 if not extra else 1)
            unit.current_mana, unit.base_stats.attack_range = 0, 1
            battle.add_unit(unit, core.Position(*point))
            extra.append(unit)
        killer, *decoys = extra
        killer.base_stats.attack = 5
        battle.configure_turn_order([u.unit_id for u in (actor,killer,*decoys,at_risk,short,foe)])
        battle.start_battle()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        self.save_board(battle, actor, '30单位，正好下一行动槽的敌方普攻会击破0.25血伙伴，力爪能把他换出攻击范围。')
        incoming = dict(type='attack',unit_id=killer.unit_id,target_unit_id=at_risk.unit_id)

        def settle(world, action, partner_id):
            caster, ally, enemy, witness, source = [world.get_unit(i) for i in (
                actor.unit_id,partner_id,foe.unit_id,at_risk.unit_id,killer.unit_id)]
            self.settle_claw(world,action,caster,ally,(enemy,))
            self.advance(world,source)
            if partner_id==at_risk.unit_id:
                with self.assertRaises(core.ActionError):
                    world.perform_action(incoming)
            else:
                world.perform_action(incoming)
                self.settle(world)
            return witness.position.to_dict() if witness.position else None, witness.unit_id in world.units

        defeat = settle(self.restore_signed(),self.claw_action(actor,short),short.unit_id)
        hand = settle(self.restore_signed(),self.claw_action(actor,at_risk),at_risk.unit_id)
        self.assertFalse(defeat[1])
        self.assertTrue(hand[1])

        kind = type(actor.get_skill('gladiator_claw'))
        native = kind.ai_legal_shortlist
        shortlist = []
        def observe(skill, world, owner, payloads, shared):
            kept = native(skill, world, owner, payloads, shared)
            if owner.unit_id==actor.unit_id:
                shortlist.extend(p['choice_code'] for p in kept if p['cells']==[cell.to_dict() for cell in EAST])
            return kept

        with patch.object(kind,'ai_legal_shortlist',observe):
            chosen, _ = self.standard(battle, actor)
        atomic_json(Path('outcome.json'),dict(chosen=chosen,shortlist=shortlist,
                    failed_rescue=defeat,hand_rescue=hand,incoming=incoming))
        self.assertIn(f'swap:{at_risk.unit_id}',shortlist)
        self.assertEqual(chosen,self.claw_action(actor,at_risk))
        result = settle(battle,chosen,at_risk.unit_id)
        self.assertEqual(result,hand)
