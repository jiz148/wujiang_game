"""The historical Sword-room ability on Spartacus's own signed board."""

from types import SimpleNamespace

from hero_audit_spartacus_common import SpartacusCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts


class SpartacusBondAudit(SpartacusCommonAudit):
    bond = 'chess_synergy_pierce'

    def sword_room(self, third_sword):
        owner = create_hero('excel_r196', 1)
        swords = [create_hero(code, 1) for code in (
            'excel_r041', 'excel_r047', 'excel_r055' if third_sword else 'bard')]
        first, second, guard = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 0, 5), (first, 1, 6), (second, 2, 7), (guard, 0, 4)]
        pieces.extend((sword, 8, 8 + index) for index, sword in enumerate(swords))
        board = self.make_board(pieces, (owner, guard))
        units = [owner, *swords]
        roles = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')}
                 for unit in units}
        team = [SimpleNamespace(code=unit.hero_code) for unit in units]
        entry = next(row for row in synergy_counts(team, roles)
                     if (row['category'], row['name']) == ('role', '剑士'))
        return board, owner, first, second, guard, entry

    def three_other_swords_grant_free_pierce_without_consuming_native_pierce(self):
        low, low_owner, _, _, _, below = self.sword_room(False)
        board, owner, first, second, guard, above = self.sword_room(True)
        self.assertEqual((low_owner.role, owner.role, below['count'], below['tier'], above['count'], above['tier']),
                         ('狂战', '狂战', 2, 0, 3, 1))
        diagonal = [dict(x=1, y=6), dict(x=2, y=7)]
        clipped = [dict(x=0, y=4)]
        with self.assertRaises(core.ActionError):
            low.perform_action(self.skill(low_owner, self.bond, cells=diagonal))
        self.assertNotIn(self.bond, owner.skill_map())
        field = SynergyField({1: [above]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(self.bond, owner.skill_map())
        self.assertNotIn(self.bond, first.skill_map())
        self.spent_shatter(owner)
        owner.current_mana = 0
        for target in (first, second, guard):
            target.current_mana, target.base_stats.defense, target.dodge_charges = 0, 4, 0
            target.shields = 0
        first.current_hp = second.current_hp = 0.25
        guard.current_hp, guard.max_health, guard.shields = 4, 4, 1
        cast = self.skill(owner, self.bond, cells=diagonal)
        lesser = self.skill(owner, self.bond, cells=clipped)
        paid = self.skill(owner, 'pierce', cells=clipped)
        free, native = owner.get_skill(self.bond), owner.get_skill('pierce')
        self.assertEqual((free.mana_cost, free.max_uses_per_turn, native.mana_cost, native.max_uses_per_turn),
                         (0, 1, 1.5, 2))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(owner, 'pierce', cells=diagonal))
        self.assertEqual((owner.current_mana, free.uses_this_turn, native.uses_this_turn), (0, 0, 0))

        def controls(world):
            foil = world.get_unit(guard.unit_id)
            self.assertEqual(world.build_queued_action(lesser).target_unit_ids, [foil.unit_id])
            self.play(world, lesser)
            self.assertEqual((foil.current_hp, foil.total_shields()), (4, 0))
            self.assertEqual([world.get_unit(unit.unit_id).current_hp for unit in (first, second)], [0.25, 0.25])
            ordinary = self.restore()
            self.play(ordinary, self.arc(owner, 'down_right'))
            self.assertNotIn(first.unit_id, ordinary.units)
            self.assertEqual(ordinary.get_unit(second.unit_id).current_hp, 0.25)
            return dict(clipped_shield_removed=True, two_survive_clipped=True, second_survives_arc=True)

        def settle(world, action, *, automatic):
            actor, foil = [world.get_unit(unit.unit_id) for unit in (owner, guard)]
            free, native = actor.get_skill(self.bond), actor.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), self.bond)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((actor.current_mana, free.uses_this_turn, native.uses_this_turn, actor.attacks_used),
                             (0, 1, 0, 0))
            with self.assertRaises(core.ActionError):
                world.perform_action(lesser)
            actor.gain_mana(1.5)
            self.play(world, paid)
            self.assertEqual((actor.current_mana, free.uses_this_turn, native.uses_this_turn,
                              foil.current_hp, foil.total_shields()), (0, 1, 1, 4, 0))
            self.advance(world, actor)
            mana = actor.current_mana
            self.play(world, lesser)
            self.assertEqual((actor.current_mana, free.uses_this_turn, native.uses_this_turn, foil.current_hp),
                             (mana, 1, 0, 3.5))
            return dict(defeated=[first.unit_id, second.unit_id], native_independent=True, next_turn_free_hp=3.5)

        self.compare_buff(board, owner, '30单位，狂战不计剑士，三名其他真剑士授予免费穿刺。'
                          '标准和手动都双杀，合法裁边只破盾，真弧形只击破近敌。', cast, settle, controls)
