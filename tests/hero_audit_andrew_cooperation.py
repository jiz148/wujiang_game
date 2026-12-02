"""Formal R192 allied displacement and the two clocks on the cooperation buff."""
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class AndrewCooperationAudit(MirrorCommonAudit):
    @staticmethod
    def stats(actor):
        return (actor.stat('defense'), actor.max_mana(), actor.current_mana,
                sum(status.name == '安德鲁协同增益' for status in actor.statuses))

    def allied_displacement(self):
        owner, donor, enemy = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('excel_r195', 1), ('bard', 2)))
        board = self.make_board([(owner, 3, 6), (donor, 7, 6), (enemy, 12, 7)], (donor, enemy, owner))
        owner.current_mana = 1
        gale = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                          cells=[dict(x=7, y=y) for y in range(5, 0, -1)])
        self.assertIs(board.current_turn_unit(), donor)
        self.assertEqual(board.build_queued_action(gale).target_unit_ids, [])
        return board, owner, donor, enemy, gale

    def allied_swap_grants_defense_and_cap_without_refilling(self):
        board, owner, donor, _, gale = self.allied_displacement()
        self.save_board(board, owner, '30单位，贝斯特罗里实放暴风改变安德鲁位置，核对魔容量与当前魔。')
        before = self.stats(owner)
        self.play(board, gale)
        after = self.stats(owner)
        self.assertEqual((owner.position, donor.position), (core.Position(7, 6), core.Position(3, 6)))
        atomic_json(Path('outcome.json'), dict(before=before, after=after, action=gale))
        self.assertEqual((before, after), ((5, 3, 1, 0), (6, 4, 1, 1)))

    def allied_slot_buff_expires_and_clamps_at_the_first_following_owner_end(self):
        board, owner, donor, enemy, gale = self.allied_displacement()
        self.save_board(board, owner, '友方正式换位，再推进敌方、受援者本人回合和回合末。')
        self.play(board, gale)
        self.advance(board, enemy)
        hostile_slot = self.stats(owner)
        self.advance(board, owner)
        owner.gain_mana(10)
        capped = self.stats(owner)
        self.advance(board, donor)
        expired = self.stats(owner)
        atomic_json(Path('outcome.json'), dict(action=gale, hostile_slot=hostile_slot,
                    next_owner_cap=capped, next_owner_end=expired))
        self.assertEqual((hostile_slot[:2], capped), ((6, 4), (6, 4, 4, 1)))
        self.assertEqual(expired, (5, 3, 3, 0))
