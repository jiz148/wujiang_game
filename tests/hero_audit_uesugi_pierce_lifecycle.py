"""R215 clipped native Pierce and independent paid/Sword pools over a real own turn."""

from types import SimpleNamespace

from hero_audit_lucun_wall_choices import Position, core, create_hero
from hero_audit_uesugi_common_lifecycle import UesugiCommonLifecycle
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class UesugiPierceLifecycle(UesugiCommonLifecycle):
    def native_clipped_pierce_and_real_sword_grant_have_independent_own_turn_pools(self):
        owner = create_hero('excel_r215', 1)
        sword_one, sword_two = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047')]
        edge, near, far, reserve = [create_hero('bard', 2) for _ in range(4)]
        world = self.board([(owner, 1, 5), (edge, 0, 5), (near, 2, 5), (far, 3, 5),
                            (reserve, 12, 9), (sword_one, 10, 10), (sword_two, 12, 10)],
                           (owner, edge, near, far, reserve, sword_one, sword_two))
        for target in (edge, near, far):
            target.current_hp, target.max_health, target.current_mana, target.base_stats.defense = 8, 8, 0, 4
        edge.shields = 1
        self.assertEqual((edge.total_shields(), edge.protection_shields, owner.current_mana), (1, 0, 5))
        native, grant = 'pierce', 'chess_synergy_pierce'
        self.assertIn(native, owner.skill_map())
        self.assertNotIn(grant, owner.skill_map())
        team = [owner, sword_one, sword_two]
        catalog = {unit.hero_code: dict(role=unit.role, race=unit.race, attribute=unit.attribute) for unit in team}
        roster = [SimpleNamespace(code=unit.hero_code) for unit in team]

        def swords(members):
            return next(row for row in synergy_counts(members, catalog)
                        if (row['category'], row['name']) == ('role', '剑士'))

        below, unlocked = swords(roster[:-1]), swords(roster)
        self.assertEqual((below['count'], below['tier'], unlocked['count'], unlocked['tier']), (2, 0, 3, 1))
        bond = SynergyField({1: [unlocked]})
        world.add_field_effect(bond)
        bond.apply_initial(world)
        self.assertNotIn(grant, edge.skill_map())
        paid_skill, free_skill = owner.get_skill(native), owner.get_skill(grant)
        clipped = self.skill(owner, native, cells=[edge.position.to_dict()])
        paid_full = self.skill(owner, native, cells=[near.position.to_dict(), far.position.to_dict()])
        free_full = self.skill(owner, grant, cells=[near.position.to_dict(), far.position.to_dict()])
        gap = self.skill(owner, native, cells=[near.position.to_dict(), dict(x=4, y=5)])
        interior_single = self.skill(owner, native, cells=[near.position.to_dict()])
        self.assertIn(clipped['cells'], paid_skill.preview(world, owner)['selection']['patterns'])
        clipped_packet = world.build_queued_action(clipped)
        self.assertEqual((clipped_packet.target_cells, clipped_packet.target_unit_ids), ([Position(0, 5)], [edge.unit_id]))
        self.assertCountEqual(world.build_queued_action(paid_full).target_unit_ids, [near.unit_id, far.unit_id])
        self.assertEqual((paid_skill.mana_cost_for_payload(world, owner, clipped),
                          free_skill.mana_cost_for_payload(world, owner, free_full)), (1.5, 0))
        self.save_board(world, owner, '三位真实剑士。上衫在边缘单格可正式穿刺，断线和内部单格不合法。普通盾挡血，同轮付费两次和免费一次分开计次，放弃轮末穿行后次轮恢复。')

        def pools():
            return owner.current_mana, paid_skill.uses_this_turn, free_skill.uses_this_turn

        for invalid in (gap, interior_single):
            with self.assertRaises(core.ActionError):
                world.perform_action(invalid)
            self.assertEqual(pools(), (5, 0, 0))
            self.assertEqual((edge.current_hp, near.current_hp, far.current_hp, edge.total_shields()), (8, 8, 8, 1))

        self.play(world, clipped)
        self.assertEqual((edge.current_hp, edge.total_shields(), pools()), (8, 0, (3.5, 1, 0)))
        self.play(world, free_full)
        self.assertEqual((near.current_hp, far.current_hp, pools()), (7.5, 7.5, (3.5, 1, 1)))
        self.play(world, paid_full)
        self.assertEqual((near.current_hp, far.current_hp, pools()), (7, 7, (2, 2, 1)))
        for capped in (clipped, free_full):
            with self.assertRaises(core.ActionError):
                world.perform_action(capped)
            self.assertEqual(pools(), (2, 2, 1))
        self.assertEqual((owner.attacks_used, owner.normal_move_actions_used), (0, 0))

        signed_turn = world.turn_number
        self.assertEqual(self.next_turn_declining_native_dash(world, edge), [owner.unit_id])
        self.assertEqual(self.next_turn_declining_native_dash(world, owner), [])
        self.assertGreater(world.turn_number, signed_turn)
        self.assertEqual((owner.position, pools()), (Position(1, 5), (2, 0, 0)))
        before = near.current_hp, far.current_hp, edge.current_hp
        self.play(world, free_full)
        self.assertEqual((near.current_hp, far.current_hp, pools()), (before[0] - 0.5, before[1] - 0.5, (2, 0, 1)))
        self.play(world, clipped)
        self.assertEqual((edge.current_hp, pools()), (before[2] - 0.5, (0.5, 1, 1)))
        self.evidence(actual_units=30, actual_sword_tier=unlocked, clipped_cells=clipped['cells'],
                      real_noncontiguous_and_nonedge_short_rejected=True, shield_consumed_without_hp_loss=True,
                      first_own_turn_paid_uses=2, first_own_turn_free_uses=1, both_pool_caps_denied=True,
                      had_mana_after_caps=2, real_end_dash_declined=True, next_turn_free_and_paid_actually_hit=True,
                      owner_uses_no_attack_or_movement=True)
