"""Compare the same Gale before and after attack changes in a legal chain."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class GaleAttackPowerWitness(core.Trait):
    def __init__(self, evader):
        super().__init__('回避后的攻击力对照')
        self.evader = evader.unit_id

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == 'gladiator_gale' and reaction.actor_id == self.evader
                and reaction.payload.get('action_code') == 'evasion'):
            self.owner.add_status(StatModifierStatus('对照攻加一', attack_delta=1), source=self.owner)


class BestiariAttackPower(MirrorCommonAudit):
    def legal_evasion_can_change_gales_resolution_attack_without_moving_its_cells(self):
        records = []
        for boosts in (False, True):
            owner, ally, evader, target = (create_hero(code, side) for code, side in (
                ('excel_r195', 1), ('bard', 1), ('excel_r164', 2), ('bard', 2)))
            board = self.make_board([(owner, 5, 5), (ally, 3, 7), (evader, 6, 5), (target, 8, 5)],
                                    (owner, evader, target, ally))
            evader.current_mana = 1
            target.max_health = target.current_hp = 4
            target.base_stats.defense, target.shields = 3, 0
            if boosts:
                owner.traits.append(GaleAttackPowerWitness(evader).bind(owner))
            cast = self.skill(owner, 'gladiator_gale', choice_code=f'swap:{ally.unit_id}',
                              cells=[dict(x=x, y=5) for x in range(6, 11)])
            board.perform_action(cast)
            self.assertIsNotNone(board.pending_chain)
            self.assertEqual((board.pending_chain.current_unit_id(), owner.stat('attack')), (evader.unit_id, 3))
            self.assertIn(target.unit_id, board.pending_chain.queued_action.target_unit_ids)
            self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=6, y=4))
            self.assertEqual(owner.stat('attack'), 4 if boosts else 3)
            self.assertEqual((evader.position, evader.current_mana), (core.Position(6, 4), 0.5))
            self.assertEqual((owner.position, ally.position), (core.Position(3, 7), core.Position(5, 5)))
            records.append(dict(boost=boosts, attack=owner.stat('attack'), hp=target.current_hp, line=cast['cells']))
        atomic_json(Path('outcome.json'), records)
        self.assertEqual([record['hp'] for record in records], [3.5, 3])
        self.assertEqual(records[0]['line'], records[1]['line'])
