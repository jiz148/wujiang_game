"""R204 signed shared sword and native Thunder, Ancient Dragon, Berserker bonds."""

import random
from types import SimpleNamespace

from hero_audit_spear_dragon_choices import Position, SpearDragonChoices, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class SpearDragonBonds(SpearDragonChoices):
    @staticmethod
    def rows(units, keys):
        catalog = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                   for unit in units}
        pieces = [SimpleNamespace(code=unit.hero_code) for unit in units]
        return [row for row in synergy_counts(pieces, catalog) if (row['category'], row['name']) in keys]

    def tier_one(self, board, units, below, keys):
        active = self.rows(units, keys)
        near = self.rows(below, keys)
        self.assertEqual({(row['category'], row['name'], row['count'], row['tier']) for row in active},
                         {(*key, 3, 1) for key in keys})
        self.assertEqual({(row['category'], row['name'], row['count'], row['tier']) for row in near},
                         {(*key, 2, 0) for key in keys})
        field = SynergyField({1: active})
        board.add_field_effect(field)
        field.apply_initial(board)
        return active

    def three_real_swords_grant_an_independent_zero_fee_pierce_that_standard_uses(self):
        owner = create_hero('excel_r204', 1)
        sponsors = [create_hero('excel_r' + code, 1) for code in ('041', '047', '055')]
        first, second, witness = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 5, 5), (first, 4, 5), (second, 3, 5), (witness, 5, 7)]
        pieces.extend((sponsor, 10 + 2 * index, 8) for index, sponsor in enumerate(sponsors))
        board = self.board(pieces, (owner, witness, first, second))
        code = 'chess_synergy_pierce'
        self.assertEqual(owner.role, '狂战')
        self.assertNotIn('pierce', owner.skill_map())
        self.assertNotIn(code, owner.skill_map())
        active = self.tier_one(board, [owner, *sponsors], [owner, *sponsors[:2]], {('role', '剑士')})
        self.assertEqual((owner.get_skill(code).mana_cost, owner.get_skill(code).max_uses_per_turn), (0, 1))
        self.assertNotIn(code, first.skill_map())
        owner.current_mana = 0
        owner.cannot_move = True
        for foe in (first, second, witness):
            foe.current_mana = 0
            foe.base_stats.defense = 4
            foe.physical_immunity = True
        first.current_hp = second.current_hp = 0.25
        witness.current_hp = witness.max_health = 5
        hand = self.skill(owner, code, cells=[first.position.to_dict(), second.position.to_dict()])
        other = self.skill(owner, code, cells=[dict(x=5, y=6), witness.position.to_dict()])
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [first.unit_id, second.unit_id])
        self.save_board(board, owner, '三名其他真剑士给狂战矛星免费穿刺。在0魔、不能移动时击破两名物免残血敌。')

        ordinary = self.restore()
        self.play(ordinary, self.strike(owner, first))
        self.assertEqual(ordinary.get_unit(first.unit_id).current_hp, 0.25)
        self.assertEqual(ordinary.get_unit(second.unit_id).current_hp, 0.25)

        def finish(world, choice):
            source, target = world.get_unit(owner.unit_id), world.get_unit(witness.unit_id)
            self.assertEqual((choice.get('type'), choice.get('skill_code'), choice.get('unit_id')),
                             ('skill', code, source.unit_id))
            self.play(world, choice)
            self.assertTrue(all(foe.unit_id not in world.units for foe in (first, second)))
            self.assertEqual((source.current_mana, source.get_skill(code).uses_this_turn, source.attacks_used), (0, 1, 0))
            with self.assertRaises(core.ActionError):
                world.perform_action(other)
            self.advance(world, source)
            mana = source.current_mana
            self.play(world, other)
            self.assertEqual((target.current_hp, source.current_mana, source.get_skill(code).uses_this_turn),
                             (4.75, mana, 1))
            return dict(fee=0, double_kill=True, renewed_damage=0.25)

        expected = finish(board, hand)
        trial = self.restore()
        standard = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, standard=standard, bond=active)
        actual = finish(trial, standard)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=standard, standard_result=actual, bond=active)

    def thunder_ancient_dragon_and_berserker_tier_one_transform_real_outcomes(self):
        owner, adjacent, ranged = (create_hero(code, side) for code, side in
                                   (('excel_r204', 1), ('bard', 2), ('bard', 2)))
        sponsors = [create_hero('excel_r' + code, 1) for code in ('203', '205', '071', '192')]
        keys = {('attribute', '雷'), ('race', '古龙'), ('role', '狂战')}
        pieces = [(owner, 5, 5), (adjacent, 6, 5), (ranged, 9, 5)]
        pieces.extend((sponsor, 10 + 2 * (index % 2), 8 + 2 * (index // 2))
                      for index, sponsor in enumerate(sponsors))
        board = self.board(pieces, (owner, adjacent, ranged, *sponsors))
        active = self.tier_one(board, [owner, *sponsors], sponsors, keys)
        owner.current_mana = 0
        owner.current_hp = owner.max_health = 10
        for foe in (adjacent, ranged):
            foe.current_hp = foe.max_health = 5
            foe.current_mana = 0
            foe.base_stats.defense, foe.base_stats.attack, foe.base_stats.attack_range = 4, 8, 4
        attack = self.strike(owner, adjacent)
        move = self.move(adjacent, 7, 5)
        self.save_board(board, owner, '三兄弟让雷和古龙各达一级，两名狂战盟友让狂战达一级。正式落地检验三种概率。',
                        sponsors=[unit.hero_code for unit in sponsors], probability_seeds=[0, 1, 4])

        def ancient_and_thunder(world, attack_seed, move_seed):
            source, target = world.get_unit(owner.unit_id), world.get_unit(adjacent.unit_id)
            self.assertIsNone(target.get_status('羁绊·雷·受击'))
            random.seed(attack_seed)
            mana_gain = int(random.Random(attack_seed).random() < 0.25)
            self.play(world, attack)
            self.assertEqual((target.current_hp, source.current_mana, source.attacks_used), (4.75, mana_gain, 1))
            self.assertEqual(target.get_status('羁绊·雷·受击').source_side, 1)
            self.advance(world, target)
            random.seed(move_seed)
            cancelled = random.Random(move_seed).random() < 0.25
            self.play(world, move)
            self.assertEqual(target.position, Position(6 if cancelled else 7, 5))
            self.advance(world, world.get_unit(ranged.unit_id))
            self.assertIsNone(target.get_status('羁绊·雷·受击'))
            return dict(attack_seed=attack_seed, move_seed=move_seed, mana_gained=mana_gain,
                        move_cancelled=cancelled, thunder_expired=True)

        def berserker(world, next_attacker, seed):
            source, foe = world.get_unit(owner.unit_id), world.get_unit(next_attacker.unit_id)
            self.advance(world, foe)
            random.seed(seed)
            self.play(world, self.strike(foe, source))
            self.assertEqual(foe.attacks_used, 1)
            return 10 - source.current_hp

        main = ancient_and_thunder(board, 1, 0)
        alternative = ancient_and_thunder(self.restore(), 0, 1)
        self.assertEqual([(case['mana_gained'], case['move_cancelled']) for case in (main, alternative)],
                         [(1, False), (0, True)])
        losses = dict(ranged_proc_seed4=berserker(self.restore(), ranged, 4),
                      ranged_miss_seed0=berserker(self.restore(), ranged, 0),
                      adjacent_same_seed4=berserker(self.restore(), adjacent, 4))
        self.assertEqual(losses, dict(ranged_proc_seed4=0, ranged_miss_seed0=1, adjacent_same_seed4=1))
        self.evidence(bonds=active, ancient_and_thunder=[main, alternative], berserk=losses)
