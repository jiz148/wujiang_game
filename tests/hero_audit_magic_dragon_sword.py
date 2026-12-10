"""R205's original body can receive free Sword Pierce; its real plush cannot."""

from types import SimpleNamespace

from hero_audit_magic_dragon_choices import MagicDragonChoices, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class MagicDragonSword(MagicDragonChoices):
    def standard_magic_dragon_uses_team_sword_pierce_but_actual_plush_cannot_borrow_it(self):
        owner = create_hero('excel_r205', 1)
        swords = [create_hero('excel_r' + code, 1) for code in ('041', '047', '055')]
        first, second, witness = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 5, 5), (first, 4, 5), (second, 3, 5), (witness, 5, 6)]
        pieces.extend((unit, 10 + index * 2, 8) for index, unit in enumerate(swords))
        board = self.board(pieces, (owner, witness, first, second), initial_units=29)
        owner.current_mana = 0
        creatures, _ = self.cast_plush(board, self.skill(owner, 'dragon_plush'), face=1, manual=['6,6'])
        plush = creatures[0]
        code = 'chess_synergy_pierce'
        self.assertEqual(owner.role, '术士')
        self.assertNotIn('pierce', owner.skill_map())
        self.assertNotIn(code, owner.skill_map())
        self.assertNotIn(code, plush.skill_map())
        self.play(board, self.skill(owner, 'dragon_mark'))
        owner.cannot_move = plush.cannot_move = True
        board.blocked_cells.update((x, y) for x in range(4, 7) for y in range(4, 7)
                                   if (x, y) not in {(4, 5), (5, 5), (5, 6), (6, 6)})
        self.assertFalse(owner.get_skill('dragon_plush').can_use(board, owner)[0])
        self.assertEqual(owner.current_mana, 0)

        units = [owner, *swords]
        catalog = {unit.hero_code: {tag: getattr(unit, tag) for tag in ('role', 'race', 'attribute')} for unit in units}
        entries = [SimpleNamespace(code=unit.hero_code) for unit in units]

        def sword_entry(team):
            return next(row for row in synergy_counts(team, catalog)
                        if (row['category'], row['name']) == ('role', '剑士'))

        below, active = sword_entry(entries[:-1]), sword_entry(entries)
        self.assertEqual((below['count'], below['tier'], active['count'], active['tier']), (2, 0, 3, 1))
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertNotIn(code, plush.skill_map())
        self.assertNotIn(code, first.skill_map())
        self.assertEqual((owner.get_skill(code).mana_cost, owner.get_skill(code).max_uses_per_turn), (0, 1))
        first.current_hp = second.current_hp = 0.25
        witness.current_hp = witness.max_health = 5
        for unit in (first, second, witness):
            unit.current_mana = 0
            unit.base_stats.defense = 4
            unit.physical_immunity = True
        cast = self.skill(owner, code, cells=[first.position.to_dict(), second.position.to_dict()])
        again = self.skill(owner, code, cells=[witness.position.to_dict(), dict(x=5, y=7)])
        self.assertCountEqual(board.build_queued_action(cast).target_unit_ids, [first.unit_id, second.unit_id])
        self.save_board(board, owner, '三名真剑士给术士魔星0费穿刺，实际骰生绒偶不能继承。两名物免残血敌可被击破。')

        ordinary = self.restore()
        self.play(ordinary, self.strike(owner, first))
        self.assertEqual(ordinary.get_unit(first.unit_id).current_hp, 0.25)

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, code))
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertNotIn(code, world.get_unit(plush.unit_id).skill_map())
            self.assertEqual((source.current_mana, source.attacks_used, source.get_skill(code).uses_this_turn), (0, 0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(again)
            self.advance(world, source)
            before = source.current_mana
            self.play(world, again)
            self.assertEqual((source.current_mana, world.get_unit(witness.unit_id).current_hp), (before, 4.75))
            return dict(fee=0, two_enemies_destroyed=True, grant_renewed=True, plush_excluded=True)

        expected = finish(board, cast)
        trial = self.restore()
        chosen = self.choose(trial)
        self.evidence(manual=cast, manual_result=expected, standard=chosen, bond=active)
        actual = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=cast, manual_result=expected, standard=chosen, standard_result=actual, bond=active)
