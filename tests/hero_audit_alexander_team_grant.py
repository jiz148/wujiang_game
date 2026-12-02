"""R194 receives the room-mode Sword bond without contributing to its count."""

from types import SimpleNamespace

from hero_audit_alexander_common import AlexanderCommonAudit
from hero_audit_alexander_traits import AlexanderTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts


class AlexanderTeamGrantAudit(AlexanderCommonAudit, AlexanderTraitsAudit):
    def third_other_sword_grants_a_distinct_free_pierce(self):
        owner, sword_one, sword_two, sword_three = [create_hero(code, 1) for code in (
            'excel_r194', 'excel_r041', 'excel_r047', 'excel_r055')]
        first, second, shielded = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([
            (owner, 0, 5), (first, 1, 6), (second, 2, 7), (shielded, 0, 4),
            (sword_one, 8, 8), (sword_two, 8, 9), (sword_three, 8, 10),
        ], (owner, shielded))
        bond = 'chess_synergy_pierce'
        roster = (owner, sword_one, sword_two, sword_three)
        self.assertEqual([unit.role for unit in roster], ['勇者', '剑士', '剑士', '剑士'])
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')}
                for unit in roster}
        members = [SimpleNamespace(code=unit.hero_code) for unit in roster]

        def swords(team):
            return next(row for row in synergy_counts(team, tags)
                        if (row['category'], row['name']) == ('role', '剑士'))

        inactive, active = swords(members[:3]), swords(members)
        self.assertEqual((inactive['count'], inactive['tier'], active['count'], active['tier']), (2, 0, 3, 1))
        SynergyField({1: [inactive] if inactive['tier'] else []}).apply_initial(board)
        self.assertNotIn(bond, owner.skill_map())
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertTrue(all(bond in unit.skill_map() for unit in roster))
        self.assertNotIn(bond, shielded.skill_map())
        self.assertTrue(owner.skill_non_damage_effects_blocked())

        self.spend_hurricane(board, owner)
        owner.current_mana, owner.cannot_move = 0, True
        for foe in (first, second, shielded):
            foe.current_mana, foe.base_stats.defense = 0, 4
        first.current_hp = second.current_hp = 0.25
        shielded.max_health, shielded.current_hp, shielded.shields = 4, 4, 1
        native, free = owner.get_skill('pierce'), owner.get_skill(bond)
        self.assertEqual((native.mana_cost, native.max_uses_per_turn, free.mana_cost, free.max_uses_per_turn),
                         (1.5, 2, 0, 1))
        diagonal = [dict(x=1, y=6), dict(x=2, y=7)]
        clipped = [dict(x=0, y=4)]
        manual = self.skill(owner, bond, cells=diagonal)
        inferior = self.skill(owner, bond, cells=clipped)
        paid = self.skill(owner, 'pierce', cells=clipped)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(owner, 'pierce', cells=diagonal))
        self.assertEqual((owner.current_mana, native.uses_this_turn, free.uses_this_turn), (0, 0, 0))

        def finish_skill(world, action):
            world.perform_action(action)
            self.resolve_windows(world)
            self.assertIsNone(world.pending_chain)
            self.assertIsNone(world.pending_damage_choice)

        def poor_line(world):
            caster, foil = [world.get_unit(unit.unit_id) for unit in (owner, shielded)]
            self.assertEqual(world.build_queued_action(inferior).target_unit_ids, [foil.unit_id])
            finish_skill(world, inferior)
            self.assertEqual((caster.current_mana, foil.current_hp, foil.total_shields()), (0, 4, 0))
            self.assertEqual([world.get_unit(unit.unit_id).current_hp for unit in (first, second)], [0.25, 0.25])
            return dict(action=inferior, remaining_hp=[0.25, 0.25], shield_removed=True)

        def settle(world, action, *, automatic):
            caster, foil = [world.get_unit(unit.unit_id) for unit in (owner, shielded)]
            native, free = caster.get_skill('pierce'), caster.get_skill(bond)
            self.assertEqual(action.get('skill_code'), bond)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            finish_skill(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((caster.current_mana, free.uses_this_turn, native.uses_this_turn), (0, 1, 0))
            with self.assertRaises(core.ActionError):
                world.perform_action(inferior)
            caster.gain_mana(1.5)
            finish_skill(world, paid)
            self.assertEqual((caster.current_mana, free.uses_this_turn, native.uses_this_turn,
                              foil.current_hp, foil.total_shields()), (0, 1, 1, 4, 0))
            self.advance(world, caster)
            mana = caster.current_mana
            finish_skill(world, inferior)
            self.assertEqual((caster.current_mana, free.uses_this_turn, native.uses_this_turn, foil.current_hp),
                             (mana, 1, 0, 3.5))
            return dict(defeated=[first.unit_id, second.unit_id], native_paid_independently=True,
                        next_turn_free_hp=foil.current_hp)

        self.compare_buff(board, owner, '30单位。勇者不计为剑士，第三名原生剑士使本体获免费穿刺；'
                          '手动和完整标准实际双杀，较差的裁边只破盾。', manual, settle, poor_line)
