"""R192's observed team-wide sword grant and its independent Pierce usage."""
from types import SimpleNamespace

from hero_audit_strawman_haste_harden import StrawmanHasteHardenAudit
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts


class AndrewBondAudit(StrawmanHasteHardenAudit):
    bond = 'chess_synergy_pierce'

    def three_sword_allies_grant_the_berserker_one_free_independent_pierce(self):
        owner = create_hero('excel_r192', 1)
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        first, second, witness = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 5, 5), (first, 6, 5), (second, 7, 5), (witness, 5, 4)]
        pieces.extend((sword, 2 + 3 * i, 9) for i, sword in enumerate(swords))
        board = self.make_board(pieces, (owner, witness))
        self.assertEqual((owner.role, [unit.role for unit in swords]), ('狂战', ['剑士'] * 3))
        team = [SimpleNamespace(code=unit.hero_code) for unit in (owner, *swords)]
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')}
                for unit in (owner, *swords)}

        def row(members):
            return next(entry for entry in synergy_counts(members, tags)
                        if (entry['category'], entry['name']) == ('role', '剑士'))

        below, active = row(team[:-1]), row(team)
        self.assertEqual((below['count'], below['tier'], active['count'], active['tier']), (2, 0, 3, 1))
        self.assertNotIn(self.bond, owner.skill_map())
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(self.bond, owner.skill_map())
        self.assertNotIn(self.bond, first.skill_map())
        owner.current_mana = 0
        owner.cannot_move = True
        for target in (first, second, witness):
            target.current_mana, target.base_stats.defense = 0, 4
        first.current_hp = second.current_hp = 0.25
        witness.current_hp, witness.max_health, witness.shields = 4, 4, 1
        cast = self.skill(owner, self.bond, cells=[dict(x=x, y=5) for x in (6, 7)])
        guard_line = [dict(x=5, y=y) for y in (4, 3)]
        lesser = self.skill(owner, self.bond, cells=guard_line)
        paid = self.skill(owner, 'pierce', cells=guard_line)
        self.assertTrue(owner.get_skill(self.bond).can_use(board, owner, lesser)[0])
        self.assertFalse(owner.get_skill('pierce').can_use(board, owner, paid)[0])

        def basic(world):
            src, foe = (world.get_unit(unit.unit_id) for unit in (owner, first))
            self.play(world, self.attack(src, foe))
            self.assertNotIn(first.unit_id, world.units)
            self.assertEqual(world.get_unit(second.unit_id).current_hp, 0.25)
            return dict(second_survives=0.25)

        def settle(world, action, *, automatic):
            src, defender = (world.get_unit(unit.unit_id) for unit in (owner, witness))
            native, grant = src.get_skill('pierce'), src.get_skill(self.bond)
            self.assertEqual((action['skill_code'], grant.mana_cost, grant.max_uses_per_turn), (self.bond, 0, 1))
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((src.current_mana, grant.uses_this_turn, native.uses_this_turn), (0, 1, 0))
            with self.assertRaises(ActionError):
                world.perform_action(lesser)
            src.gain_mana(1.5)
            self.play(world, paid)
            self.assertEqual((src.current_mana, grant.uses_this_turn, native.uses_this_turn,
                              defender.current_hp, defender.total_shields()), (0, 1, 1, 4, 0))
            self.advance(world, src)
            self.assertTrue(grant.can_use(world, src, lesser)[0])
            mana = src.current_mana
            self.play(world, lesser)
            self.assertEqual((src.current_mana, native.uses_this_turn, defender.current_hp), (mana, 0, 3.5))
            return dict(two_defeated=True, next_own_free_hit=0.5, independent_paid=True)

        self.compare_buff(board, owner, '30单位，三位剑士盟友授予安德鲁免费穿刺，手动及完整标准实际双杀。',
                          cast, settle, basic)
