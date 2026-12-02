"""R191 damage uses declared cells, then swaps using live body positions."""
from pathlib import Path

from hero_audit_r191_claw import R191ClawAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ClawKnockbackWitness(core.Trait):
    def __init__(self):
        super().__init__('观察已经结算的真实震开')
        self.moves = []

    def on_unit_moved(self, battle, context):
        if context.unit is self.owner and 'knockback' in context.tags:
            self.moves.append((context.start,context.end))


class R191ClawLiveSwap(R191ClawAudit):
    def live_knockback_does_not_move_the_claw_line_but_changes_the_swap_origin(self):
        owner,ally,defender,witness = (create_hero(code,side) for code,side in (
            ('excel_r191',1),('bard',1),('excel_r163',2),('bard',2)))
        board = self.rule_board([(owner,4,5),(ally,8,7),(defender,5,5),(witness,6,5)],
                                (owner,defender,witness,ally))
        observer = ClawKnockbackWitness().bind(owner)
        owner.traits.append(observer)
        owner.current_mana,defender.current_mana,witness.current_mana = 0,1,0
        for unit in (defender,witness):
            unit.max_health = unit.current_hp = 2
            unit.base_stats.defense = 3
        action = self.cast(owner,ally,[(5,5),(6,5)])
        board.perform_action(action)
        chain = board.pending_chain
        self.assertEqual(chain.current_unit_id(),defender.unit_id)
        self.assertCountEqual(chain.queued_action.target_unit_ids,[defender.unit_id,witness.unit_id])
        self.assertIn('knockback',{item['action_code'] for item in board.reaction_snapshot_for(defender)['actions']})
        repel = dict(type='chain_react',unit_id=defender.unit_id,action_code='knockback')
        self.play(board,repel)
        atomic_json(Path('outcome.json'),dict(action=action,reaction=repel,
                    knockback=[[a.to_dict(),b.to_dict()] for a,b in observer.moves],
                    hp=[defender.current_hp,witness.current_hp], defender_shield=defender.total_shields(),
                    witness_landing=witness.position.to_dict(),
                    caster_landing=owner.position.to_dict(), ally_landing=ally.position.to_dict()))
        self.assertEqual(observer.moves,[(core.Position(4,5),core.Position(3,5))])
        self.assertEqual((defender.current_hp,witness.current_hp,defender.total_shields(),defender.current_mana),(1,2,0,0))
        self.assertEqual(witness.position,core.Position(7,5))
        self.assertEqual((owner.position,ally.position),(core.Position(8,7),core.Position(3,5)))
        self.assertEqual((owner.current_mana,owner.stat('attack'),owner.get_skill(self.claw).uses_this_turn),(0,4,1))
