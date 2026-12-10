"""R209 real copy of an owner-specific damage quota and retention after its donor dies."""

from hero_audit_kotaro_eye_edges import KotaroEyeEdges
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.shadow_god_wind import ShadowTwoDamageTrait


class KotaroBorrowedQuota(KotaroEyeEdges):
    def quota_board(self):
        kotaro, donor, attacker = (create_hero(code, side) for code, side in (
            ('excel_r209', 1), ('excel_r367', 2), ('bard', 2)))
        board = self.arena([(kotaro, (5, 5)), (donor, (6, 5)), (attacker, (4, 5))],
                           (kotaro, attacker, donor))
        for unit in (kotaro, donor, attacker):
            unit.max_health = unit.current_hp = 12
            unit.current_mana = 0
            unit.base_stats.defense = 3
            unit.base_stats.attack = 4
        attacker.base_attack_actions_per_turn = 3
        original = next(trait for trait in donor.traits if isinstance(trait, ShadowTwoDamageTrait))
        return board, kotaro, donor, attacker, original

    def real_three_strikes(self, board, attacker, kotaro):
        health = []
        for _ in range(3):
            self.play(board, self.strike(attacker, kotaro))
            health.append(kotaro.current_hp)
        return health

    def copied_native_quota_does_not_inherit_two_occurrences_already_used_by_donor(self):
        board, kotaro, donor, attacker, original = self.quota_board()
        self.play(board, self.strike(kotaro, donor))
        self.play(board, self.strike(kotaro, donor))
        self.assertEqual((donor.current_hp, original.damage_count), (10, 2))
        self.assertIsNotNone(original.last_context)
        self.copy_trait(board, kotaro, donor, original.name)
        copied = kotaro.get_status('天眼借特性').borrowed
        self.assertIsNot(copied, original)
        self.assertEqual((copied.owner, copied.damage_count, copied.last_context), (kotaro, 0, None))
        self.assertEqual((original.owner, original.damage_count), (donor, 2))
        self.assertIsNotNone(original.last_context)
        self.advance(board, attacker)
        health = self.real_three_strikes(board, attacker, kotaro)
        self.assertEqual((health, copied.damage_count), ([11, 10, 10], 2))
        self.outcome(donor_spent_before_copy=2, borrower_count_at_copy=0,
                     actual_borrowed_same_enemy_turn_hp=health, independent_owners=True)

    def copy_retains_its_legal_quota_after_the_real_source_is_defeated(self):
        board, kotaro, donor, attacker, original = self.quota_board()
        donor.current_hp = 0.5
        self.copy_trait(board, kotaro, donor, original.name)
        status = kotaro.get_status('天眼借特性')
        self.assertEqual((status.duration, status.borrowed.owner), (2, kotaro))
        self.play(board, self.strike(kotaro, donor))
        self.assertNotIn(donor.unit_id, board.units)
        self.assertIs(kotaro.get_status('天眼借特性'), status)
        self.advance(board, attacker)
        self.assertEqual(status.duration, 1)
        health = self.real_three_strikes(board, attacker, kotaro)
        self.assertEqual((health, status.borrowed.damage_count), ([11, 10, 10], 2))
        self.advance(board, kotaro)
        self.advance(board, attacker)
        self.assertIsNone(kotaro.get_status('天眼借特性'))
        after_expiry = self.real_three_strikes(board, attacker, kotaro)
        self.assertEqual(after_expiry, [9, 8, 7])
        self.outcome(real_donor_removed=True, retained_during_remaining_owner_turn=True,
                     borrowed_hp=health, after_expiry_hp=after_expiry)
