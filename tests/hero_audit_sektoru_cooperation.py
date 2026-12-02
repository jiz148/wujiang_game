"""R193's actual allied Gale, successive placement choices, and native cooperation."""
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from hero_audit_sektoru_soul import SektoruSoulAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SektoruCooperationAudit(MirrorCommonAudit):
    @staticmethod
    def stats(owner):
        return (owner.stat('attack'), owner.max_mana(), owner.current_mana,
                sum(status.name == '塞克托鲁协同增益' for status in owner.statuses))

    def signed_gale_board(self):
        owner, ally, donor, foe = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('elite_soldier', 1), ('excel_r195', 1), ('elite_soldier', 2)))
        board = self.make_board([(owner, 3, 6), (ally, 4, 6), (donor, 7, 6), (foe, 12, 7)],
                                (owner, ally, donor, foe))
        owner.current_mana = 1
        cast = self.skill(owner, 'gladiator_soul')
        self.play(board, cast)
        self.assertEqual(owner.get_skill('gladiator_soul').uses_this_battle, 1)
        self.advance(board, donor)
        self.assertEqual(ally.get_status('剑斗之魂').duration, 2)
        gale = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                          cells=[dict(x=7, y=y) for y in range(5, 0, -1)])
        self.assertEqual(board.build_queued_action(gale).target_unit_ids, [])
        return board, owner, ally, donor, foe, gale

    def perform_manual_formation(self, board, owner, ally, foe, gale):
        first, second = f'{ally.unit_id}@8,6', f'{foe.unit_id}@7,7'
        board.perform_action(gale)
        while board.pending_chain is not None and board.pending_damage_choice is None:
            board.perform_action({'type': 'chain_skip'})
        prompt = board.pending_damage_choice
        self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['action_name']),
                         ('formation', owner.unit_id, '剑斗布阵第1位'))
        self.assertIn(first, prompt['options'])
        board.perform_action(dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=first))
        prompt = board.pending_damage_choice
        self.assertEqual((prompt['kind'], prompt['action_name']), ('formation', '剑斗布阵第2位'))
        self.assertIn(second, prompt['options'])
        self.assertFalse(any(option.startswith(f'{ally.unit_id}@') for option in prompt['options']))
        self.assertFalse(any(option.endswith('@8,6') for option in prompt['options']))
        board.perform_action(dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=second))
        self.assertIsNone(board.pending_damage_choice)
        self.assertEqual((owner.position, ally.position, foe.position),
                         (core.Position(7, 6), core.Position(8, 6), core.Position(7, 7)))
        return (first, second)

    def allied_gale_uses_two_real_placements_and_resets_soul_without_refilling_mana(self):
        board, owner, ally, _, foe, gale = self.signed_gale_board()
        before = self.stats(owner)
        positions = self.perform_manual_formation(board, owner, ally, foe, gale)
        after = self.stats(owner)
        soul = owner.get_skill('gladiator_soul')
        old_increment = SektoruSoulAudit.stats(ally)
        atomic_json(Path('outcome.json'), dict(action=gale, selections=positions, before=before, after=after,
                    duration_at_relocation=ally.get_status('剑斗之魂').duration, soul_uses=soul.uses_this_battle))
        self.assertEqual((before, after), ((2, 5, 1, 0), (3, 6, 1, 1)))
        self.assertEqual((soul.uses_this_battle, ally.get_status('剑斗之魂').duration), (0, 2))
        self.advance(board, owner)
        self.assertTrue(soul.can_use(board, owner)[0])
        self.play(board, self.skill(owner, 'gladiator_soul'))
        self.assertEqual((SektoruSoulAudit.stats(ally), ally.get_status('剑斗之魂').duration, soul.uses_this_battle),
                         (old_increment, 3, 1))
        atomic_json(Path('outcome.json'), dict(action=gale, selections=positions, before=before, after=after,
                    reset_before_own_slot=True, old_ally_duration=2, renewed_ally_duration=3,
                    ally_stats_after_renew=SektoruSoulAudit.stats(ally)))

    def allied_turn_cooperation_ends_at_next_own_end_and_clamps_current_mana(self):
        board, owner, ally, donor, foe, gale = self.signed_gale_board()
        self.perform_manual_formation(board, owner, ally, foe, gale)
        self.advance(board, foe)
        hostile_slot = self.stats(owner)
        self.advance(board, owner)
        owner.gain_mana(10)
        at_cap = self.stats(owner)
        self.advance(board, donor)
        expired = self.stats(owner)
        atomic_json(Path('outcome.json'), dict(action=gale, hostile_slot=hostile_slot,
                    next_own_cap=at_cap, next_own_end=expired))
        self.assertEqual((hostile_slot[:2], at_cap), ((3, 6), (3, 6, 6, 1)))
        self.assertEqual(expired, (2, 5, 5, 0))
