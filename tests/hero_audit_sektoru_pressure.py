"""R193 active turn with a signed 30-unit choice and ordinary movement available."""
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class SektoruPressureBoard(MirrorCommonAudit):
    def active_board_has_remote_water_soul_recovery_and_movement(self):
        owner, ally, foe, deeper = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('elite_soldier', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(owner, 4, 5), (ally, 4, 6), (foe, 7, 5), (deeper, 8, 5)],
                                (owner, ally, foe, deeper))
        owner.current_mana = 4
        ally.current_mana = foe.current_mana = deeper.current_mana = 0
        foe.current_hp = deeper.current_hp = 0.25
        wave = self.skill(owner, 'water_wave_cannon',
                          cells=[dict(x=x, y=y) for x in (7, 8) for y in (4, 5)])
        self.assertIs(board.current_turn_unit(), owner)
        self.assertIsNone(board.pending_chain)
        self.assertIsNone(board.pending_damage_choice)
        self.assertIn(core.Position(5, 5), board.reachable_positions(owner, max_distance=owner.normal_move_distance()))
        self.assertTrue(owner.get_skill('water_wave_cannon').can_use(board, owner, wave)[0])
        self.assertTrue(owner.get_skill('gladiator_soul').can_use(board, owner)[0])
        self.assertTrue(owner.get_skill('recover_mana').can_use(
            board, owner, self.skill(owner, 'recover_mana', target_unit_id=ally.unit_id))[0])
        self.save_board(board, owner, '30单位的正常本人进攻轮，移动、回魔、剑斗之魂及双受体水波炮均可正式声明。')
