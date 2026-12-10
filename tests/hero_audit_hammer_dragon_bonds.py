"""R203 native-tag tier-one consequences and its dynamically granted free attack."""

import random
from types import SimpleNamespace

from hero_audit_hammer_dragon_choices import HammerDragonChoices, Position, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class HammerDragonBonds(HammerDragonChoices):
    @staticmethod
    def bond_rows(units, keys):
        pieces = [SimpleNamespace(code=unit.hero_code) for unit in units]
        roster = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                  for unit in units}
        return [entry for entry in synergy_counts(pieces, roster) if (entry['category'], entry['name']) in keys]

    def apply_tier_one(self, board, owner, sponsors, keys):
        joined = self.bond_rows([owner, *sponsors], keys)
        below = self.bond_rows([owner, sponsors[0]], keys)
        self.assertEqual({(entry['category'], entry['name'], entry['count'], entry['tier']) for entry in joined},
                         {(*key, 3, 1) for key in keys})
        self.assertEqual({(entry['category'], entry['name'], entry['count'], entry['tier']) for entry in below},
                         {(*key, 2, 0) for key in keys})
        field = SynergyField({1: joined})
        board.add_field_effect(field)
        field.apply_initial(board)
        return joined

    def standard_uses_free_sword_bond_pierce_and_turn_renewal_keeps_zero_fee(self):
        owner = create_hero('excel_r203', 1)
        swords = [create_hero('excel_r' + code, 1) for code in ('041', '047')]
        first, second, witness = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 5, 5), (first, 4, 5), (second, 3, 5), (witness, 5, 7),
                  (swords[0], 10, 7), (swords[1], 12, 7)]
        board = self.board(pieces, (owner, witness, first, second))
        code = 'chess_synergy_pierce'
        self.assertNotIn(code, owner.skill_map())
        self.assertNotIn('pierce', owner.skill_map())
        rows = self.apply_tier_one(board, owner, swords, {('role', '剑士')})
        granted = owner.get_skill(code)
        self.assertEqual((granted.mana_cost, granted.max_uses_per_turn), (0, 1))
        self.assertNotIn(code, first.skill_map())
        owner.current_mana = 0
        owner.cannot_move = True
        for foe in (first, second, witness):
            foe.current_mana = 0
            foe.base_stats.defense = 4
            foe.physical_immunity = True
        first.current_hp = second.current_hp = 0.25
        witness.current_hp = witness.max_health = 5
        west = [first.position.to_dict(), second.position.to_dict()]
        wake = [dict(x=5, y=6), witness.position.to_dict()]
        hand = self.skill(owner, code, cells=west)
        follow = self.skill(owner, code, cells=wake)
        counter = self.square(owner, 3, 5)
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [first.unit_id, second.unit_id])
        self.save_board(board, owner, '本人加两名真剑士达一级。0魔且物免敌军中最多只有一名在重锤范围。')

        alternative = self.restore()
        self.play(alternative, counter)
        self.assertEqual([alternative.get_unit(foe.unit_id).current_hp for foe in (first, second)], [0.25, 0.25])

        def finish(world, action):
            source, target = world.get_unit(owner.unit_id), world.get_unit(witness.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                             ('skill', code, source.unit_id))
            self.play(world, action)
            self.assertTrue(all(foe.unit_id not in world.units for foe in (first, second)))
            self.assertEqual((source.current_mana, source.get_skill(code).uses_this_turn, source.attacks_used), (0, 1, 0))
            with self.assertRaises(core.ActionError):
                world.perform_action(follow)
            self.advance(world, source)
            mana = source.current_mana
            self.play(world, follow)
            self.assertEqual((source.current_mana, target.current_hp, source.get_skill(code).uses_this_turn),
                             (mana, 4.5, 1))
            return dict(actual_kills=2, mana_fee=0, next_turn_actual_damage=0.5)

        expected = finish(board, hand)
        trial = self.restore()
        standard = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, standard=standard, bond=rows)
        actual = finish(trial, standard)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=standard, standard_result=actual, bond=rows)

    def three_real_brothers_roll_ancient_mana_and_thunder_move_failure(self):
        owner, spear, magic, foe = (
            create_hero(code, side) for code, side in
            (('excel_r203', 1), ('excel_r204', 1), ('excel_r205', 1), ('bard', 2))
        )
        pieces = [(owner, 5, 5), (spear, 10, 6), (magic, 12, 6), (foe, 7, 5)]
        board = self.board(pieces, (owner, foe, spear, magic))
        rows = self.apply_tier_one(board, owner, [spear, magic], {('attribute', '雷'), ('race', '古龙')})
        owner.current_mana = foe.current_mana = 0
        foe.current_hp = foe.max_health = 5
        foe.base_stats.defense = 4
        attack = self.square(owner, 6, 5)
        move = self.move(foe, 8, 5)
        self.save_board(board, owner, '三兄弟同时满足雷与古龙一级，正式2×2普攻后分别检验本人回魔和敌人移动。')

        def settle(world, attack_seed, move_seed):
            source, target = world.get_unit(owner.unit_id), world.get_unit(foe.unit_id)
            self.assertIsNone(target.get_status('羁绊·雷·受击'))
            random.seed(attack_seed)
            own_expects_mana = random.Random(attack_seed).random() < 0.25
            self.play(world, attack)
            self.assertEqual((target.current_hp, source.current_mana, source.attacks_used), (4.5, int(own_expects_mana), 1))
            self.assertEqual(target.get_status('羁绊·雷·受击').source_side, 1)
            self.advance(world, target)
            random.seed(move_seed)
            move_fails = random.Random(move_seed).random() < 0.25
            self.play(world, move)
            self.assertEqual(target.position, Position(7 if move_fails else 8, 5))
            self.advance(world, world.get_unit(spear.unit_id))
            self.assertIsNone(target.get_status('羁绊·雷·受击'))
            return dict(attack_seed=attack_seed, move_seed=move_seed, mana=int(own_expects_mana),
                        move_fails=move_fails, debuff_expired=True)

        first = settle(board, 1, 0)
        second = settle(self.restore(), 0, 1)
        self.assertEqual([(case['mana'], case['move_fails']) for case in (first, second)], [(1, False), (0, True)])
        self.evidence(bonds=rows, expected_and_actual=[first, second])
