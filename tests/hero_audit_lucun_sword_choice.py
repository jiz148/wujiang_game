"""R211 conditional free Sword Pierce on a real exact-thirty Sun Wheel board."""

from types import SimpleNamespace

from hero_audit_lucun_wall_choices import create_hero
from hero_audit_lucun_wheel_choices import LucunWheelChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class LucunSwordChoice(LucunWheelChoices):
    def standard_uses_true_three_sword_free_pierce_when_normal_attacks_cannot_hurt_either_target(self):
        owner = create_hero('excel_r211', 1)
        swords = [create_hero('excel_r' + code, 1) for code in ('041', '047', '055')]
        first, second, ward, reserve = [create_hero('bard', 2) for _ in range(4)]
        pieces = [(owner, 5, 5), (first, 6, 5), (second, 7, 5), (ward, 5, 7), (reserve, 12, 9)]
        pieces.extend((member, 11 + 2 * index, 8) for index, member in enumerate(swords))
        board = self.board(pieces, (owner, ward, first, second, reserve), total=29)
        wheel = self.actual_summon(board, owner, Position(6, 6))
        self.prepare_wheel(board, owner, wheel)
        empty = self.blast(wheel, 6, 0)
        self.assertEqual(board.build_queued_action(empty).target_unit_ids, [])
        self.play(board, empty)
        self.assertFalse(wheel.get_skill('sun_wheel_blast').can_use(board, wheel, empty)[0])
        self.assertEqual((len(board.all_units()), owner.role), (30, '术士'))
        grant = 'chess_synergy_pierce'
        self.assertNotIn('pierce', owner.skill_map())
        self.assertNotIn(grant, owner.skill_map())
        team = [owner, *swords]
        catalog = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                   for unit in team}
        roster = [SimpleNamespace(code=unit.hero_code) for unit in team]

        def sword_row(lineup):
            return next(row for row in synergy_counts(lineup, catalog)
                        if (row['category'], row['name']) == ('role', '剑士'))

        below, applied = sword_row(roster[:-1]), sword_row(roster)
        self.assertEqual((below['count'], below['tier'], applied['count'], applied['tier']), (2, 0, 3, 1))
        field = SynergyField({1: [applied]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertNotIn(grant, first.skill_map())
        self.assertNotIn(grant, wheel.skill_map())
        self.assertNotIn('pierce', owner.skill_map())
        self.assertEqual((owner.get_skill(grant).mana_cost, owner.get_skill(grant).max_uses_per_turn), (0, 1))
        owner.current_mana, owner.cannot_move = 0, True
        for source in (owner, wheel, *swords):
            source.current_hp = source.max_health
        for foe in (first, second, ward, reserve):
            foe.current_mana, foe.base_stats.defense = 0, 2
        for prey in (first, second):
            prey.current_hp, prey.physical_immunity = 0.5, True
        ward.current_hp = ward.max_health = 4
        ward.shields = 1
        hand = self.skill(owner, grant, cells=[prey.position.to_dict() for prey in (first, second)])
        spare = self.skill(owner, grant, cells=[dict(x=5, y=6), ward.position.to_dict()])
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [first.unit_id, second.unit_id])
        self.save_board(board, owner, '实有日轮且已用本轮焚照，三名真剑士队友为术士吕村提供惟一免费穿刺。两名半血物免均在合法双格线上。')

        ordinary = self.restore()
        self.play(ordinary, self.strike(owner, first))
        self.assertEqual([ordinary.get_unit(prey.unit_id).current_hp for prey in (first, second)], [0.5, 0.5])

        def finish(world, command):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('unit_id')),
                             ('skill', grant, source.unit_id))
            self.assertCountEqual(world.build_queued_action(command).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, command)
            self.assertTrue(all(prey.unit_id not in world.units for prey in (first, second)))
            self.assertEqual((source.current_mana, source.attacks_used, source.get_skill(grant).uses_this_turn), (0, 0, 1))
            with self.assertRaises(ActionError):
                world.perform_action(spare)
            self.advance(world, source)
            defender = world.get_unit(ward.unit_id)
            defender.shields = 1
            mana = source.current_mana
            before = defender.current_hp
            self.play(world, spare)
            self.assertEqual((source.current_mana, defender.current_hp, defender.total_shields()), (mana, before, 0))
            return dict(kills=2, fee=0, physical_immunity_ignored_by_skill_damage=True,
                        same_turn_repetition_rejected=True, next_owner_turn_restores_grant=True)

        self.compare_active(board, owner, hand, finish, true_sword_bond=applied, ordinary_control_hurt_neither=True)
