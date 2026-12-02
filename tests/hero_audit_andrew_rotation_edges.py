"""Actual R192 damage-choice windows on mounted recipients and movement restrictions."""
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class AndrewRotationEdges(MirrorCommonAudit):
    @staticmethod
    def attack(attacker, target):
        return dict(type='attack', unit_id=attacker.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def response(owner, partner):
        return dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=partner.unit_id)

    @staticmethod
    def reach_damage_choice(board, action):
        board.perform_action(action)
        while board.pending_chain is not None and board.pending_damage_choice is None:
            board.perform_action({'type': 'chain_skip'})
        return board.pending_damage_choice

    def rotation_offers_the_mounted_recipient_once_and_moves_both_units(self):
        owner, enemy, rider, mount = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('bard', 2), ('bard', 1), ('bard', 1)))
        mount.is_mount = True
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        board = self.make_board([(owner, 4, 5), (enemy, 4, 4), (rider, 7, 6), (mount, 7, 7)],
                                (enemy, owner, mount, rider))
        rider.position = mount.position
        board.set_mounted_state(rider, mount)
        owner.current_hp = owner.max_health = 3
        owner.current_mana = enemy.current_mana = 0
        enemy.base_stats.attack = 8
        blow = self.attack(enemy, owner)
        self.save_board(board, owner, '正式敌方攻击造成生命损失，轮转应只选一个实际骑乘受体。')
        self.assertIs(board.effect_recipient(rider), mount)
        prompt = self.reach_damage_choice(board, blow)
        self.assertEqual(prompt['kind'], 'rotation')
        found = dict(action=blow, options=prompt['options'], mount=mount.unit_id, rider=rider.unit_id)
        atomic_json(Path('outcome.json'), found)
        self.assertEqual(prompt['options'].count(mount.unit_id), 1)
        self.assertNotIn(rider.unit_id, prompt['options'])
        with self.assertRaises(core.ActionError):
            board.perform_action(self.response(owner, rider))
        self.play(board, self.response(owner, mount))
        self.assertEqual((owner.position, mount.position, rider.position, owner.current_hp),
                         (core.Position(7, 7), core.Position(4, 5), core.Position(4, 5), 2))
        self.assertIs(board.mounted_unit_for(rider), mount)
        atomic_json(Path('outcome.json'), found | dict(
            owner_pos=owner.position.to_dict(), mount_pos=mount.position.to_dict(),
            rider_pos=rider.position.to_dict(), owner_hp=owner.current_hp))

    def eye_binding_blocks_rotation_until_it_expires(self):
        owner, enemy, partner = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('excel_r181', 2), ('bard', 1)))
        board = self.make_board([(owner, 4, 5), (enemy, 4, 4), (partner, 8, 7)],
                                (enemy, owner, partner))
        owner.current_hp = owner.max_health = 6
        owner.current_mana = 0
        enemy.base_stats.attack = 8
        enemy.current_mana = enemy.max_mana()
        eye = self.skill(enemy, 'iro_eye', target_unit_id=owner.unit_id)
        blow = self.attack(enemy, owner)
        self.save_board(board, owner, '伊郎真实六武冢之眼后普攻造成生命损失，束缚禁止位移轮转。')
        self.play(board, eye)
        self.assertTrue(owner.has_status('六武冢之眼束缚'))
        prompt = self.reach_damage_choice(board, blow)
        atomic_json(Path('outcome.json'), dict(eye=eye, attack=blow,
                    prompt=prompt and prompt['kind'], andrew_hp=owner.current_hp))
        self.assertIsNone(prompt)
        self.assertEqual((owner.current_hp, owner.position), (5, core.Position(4, 5)))
        for _ in range(3):
            self.advance(board, owner)
            self.advance(board, enemy)
        self.assertFalse(owner.has_status('六武冢之眼束缚'))
        prompt = self.reach_damage_choice(board, blow)
        self.assertEqual(prompt['kind'], 'rotation')
        self.assertIn(partner.unit_id, prompt['options'])
        self.play(board, self.response(owner, partner))
        self.assertEqual((owner.current_hp, owner.position), (4, core.Position(8, 7)))
        atomic_json(Path('outcome.json'), dict(eye=eye, attack=blow, bound_hit_hp=5,
                    after_expiry_hp=owner.current_hp, after_expiry_position=owner.position.to_dict()))
