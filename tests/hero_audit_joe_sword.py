"""R217's real three-Sword tier and full Standard free Pierce at thirty units."""

from types import SimpleNamespace

from hero_audit_joe_common import JoeCommonAudit
from hero_audit_lucun_wall_choices import Position, core, create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class JoeSwordChoice(JoeCommonAudit):
    def sword_board(self, final_code):
        joe, first_sword, last_ally = (create_hero(code, 1) for code in (
            'excel_r217', 'excel_r041', final_code))
        near, far, ward = (create_hero('bard', 2) for _ in range(3))
        board = self.attack_board(joe, [(near, 9, 8), (far, 10, 8), (ward, 8, 10),
                                        (first_sword, 15, 12), (last_ally, 17, 12)])
        roster = [joe, first_sword, last_ally]
        self.assertEqual((joe.role, first_sword.role), ('剑士', '剑士'))
        catalog = {unit.hero_code: {name: getattr(unit, name) for name in ('role', 'attribute', 'race')}
                   for unit in roster}
        swords = next(row for row in synergy_counts([SimpleNamespace(code=unit.hero_code) for unit in roster], catalog)
                      if (row['category'], row['name']) == ('role', '剑士'))
        grant = 'chess_synergy_pierce'
        self.assertNotIn(grant, joe.skill_map())
        if swords['tier'] > 0:
            bond = SynergyField({1: [swords]})
            board.add_field_effect(bond)
            bond.apply_initial(board)
        self.assertNotIn(grant, near.skill_map())
        joe.current_mana = 0
        for target in (near, far):
            target.current_hp, target.physical_immunity = 0.5, True
        ward.shields = 1
        self.assertEqual((joe.get_skill('joe_feather_fan').uses_this_turn, joe.attacks_used), (1, 0))
        return board, joe, near, far, ward, swords

    def standard_three_actual_swords_grant_joe_free_pierce_for_real_double_kill(self):
        grant = 'chess_synergy_pierce'
        below_board, below_joe, below_near, below_far, _, below = self.sword_board('bard')
        self.assertEqual((below['count'], below['tier'], len(below_board.all_units())), (2, 0, 30))
        self.assertNotIn(grant, below_joe.skill_map())
        unavailable = self.skill(below_joe, grant, cells=[below_near.position.to_dict(), below_far.position.to_dict()])
        with self.assertRaises(core.ActionError):
            below_board.perform_action(unavailable)
        self.assertEqual((below_near.current_hp, below_far.current_hp, below_joe.current_mana), (0.5, 0.5, 0))

        board, joe, near, far, ward, swords = self.sword_board('excel_r047')
        self.assertEqual((swords['count'], swords['tier'], len(board.all_units())), (3, 1, 30))
        paid = self.pierce(joe, (9, 8), (10, 8))
        free = self.skill(joe, grant, cells=[near.position.to_dict(), far.position.to_dict()])
        spare = self.skill(joe, grant, cells=[Position(8, 9).to_dict(), ward.position.to_dict()])
        rending = self.skill(joe, 'rending', **near.position.to_dict())
        native = joe.get_skill('pierce')
        granted = joe.get_skill(grant)
        self.assertEqual((native.mana_cost_for_payload(board, joe, paid),
                          granted.mana_cost_for_payload(board, joe, free), granted.max_uses_per_turn), (1.5, 0, 1))
        with self.assertRaises(core.ActionError) as refused:
            board.perform_action(paid)
        self.assertIn('魔力不足', str(refused.exception))
        self.assertCountEqual(board.build_queued_action(free).target_unit_ids, [near.unit_id, far.unit_id])
        self.assertEqual(board.build_queued_action(rending).target_unit_ids, [near.unit_id])
        self.assertEqual(board.build_queued_action(spare).target_unit_ids, [ward.unit_id])
        self.save_board(board, joe, '真实三剑士含乔本人。羽毛扇已实际打过独立高血目标，当前零魔。免费穿刺可双杀，普攻无伤，撕裂只有一杀。')

        ordinary = self.restore()
        self.play(ordinary, self.strike(joe, near))
        self.assertEqual([ordinary.get_unit(prey.unit_id).current_hp for prey in (near, far)], [0.5, 0.5])
        single = self.restore()
        self.play(single, rending)
        self.assertNotIn(near.unit_id, single.units)
        self.assertEqual(single.get_unit(far.unit_id).current_hp, 0.5)

        def finish(world, command):
            owner, defender = world.get_unit(joe.unit_id), world.get_unit(ward.unit_id)
            self.assertIsNotNone(command)
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('unit_id')),
                             ('skill', grant, owner.unit_id))
            self.assertCountEqual(world.build_queued_action(command).target_unit_ids, [near.unit_id, far.unit_id])
            self.play(world, command)
            self.assertTrue(all(prey.unit_id not in world.units for prey in (near, far)))
            self.assertEqual((owner.current_mana, owner.attacks_used, owner.get_skill('pierce').uses_this_turn,
                              owner.get_skill(grant).uses_this_turn), (0, 0, 0, 1))
            before = defender.current_hp
            with self.assertRaises(core.ActionError) as refused:
                world.perform_action(spare)
            self.assertIn('次数', str(refused.exception))
            self.assertEqual((defender.current_hp, defender.total_shields()), (before, 1))
            own_turn = world.turn_number
            self.advance(world, owner)
            self.assertGreater(world.turn_number, own_turn)
            self.assertEqual(defender.total_shields(), 0)
            self.play(world, spare)
            self.assertEqual((owner.current_mana, owner.get_skill(grant).uses_this_turn,
                              defender.current_hp, defender.total_shields()), (0, 1, before - 0.5, 0))
            return dict(kills=[near.unit_id, far.unit_id], fee=0, native_count=0, ordinary_count=0,
                        same_turn_second_rejected=True, next_turn_damage=0.5)

        self.compare_active(board, joe, free, finish, sword_tier=swords, below_threshold=below,
                            native_paid_rejection=str(refused.exception), actual_ordinary_kills=0,
                            actual_rending_kills=1, distinct_fan_spent=True)
