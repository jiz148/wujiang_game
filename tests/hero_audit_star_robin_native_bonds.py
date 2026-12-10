"""R202 signed variants for the Light, Spirit and Berserker tier-one bonds."""

import random

from hero_audit_star_robin_common import StarRobinCommonChoices
from hero_audit_star_robin_choices import Position, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.rooms.synergy_effects import SynergyField


class StarRobinNativeBonds(StarRobinCommonChoices):
    def light_spirit_and_berserk_tier_one_change_formal_actions(self):
        robin, adjacent, ranged = (create_hero(code, side) for code, side in
                                   (('excel_r202', 1), ('bard', 2), ('bard', 2)))
        sponsors = [create_hero('excel_r' + code, 1) for code in ('032', '049', '078', '094', '071', '192')]
        keys = {('attribute', '光'), ('race', '灵体'), ('role', '狂战')}
        active = self.bond_entries([robin, *sponsors], keys)
        self.assertEqual({(item['category'], item['name'], item['count'], item['tier']) for item in active},
                         {(*key, 3, 1) for key in keys})
        below = self.bond_entries(sponsors, keys)
        self.assertEqual({(item['category'], item['name'], item['count'], item['tier']) for item in below},
                         {(*key, 2, 0) for key in keys})
        pieces = [(robin, 5, 5), (adjacent, 4, 5), (ranged, 8, 5)]
        pieces.extend((unit, 10 + index % 3 * 2, 8 + index // 3 * 2) for index, unit in enumerate(sponsors))
        board = self.board(pieces, (robin, adjacent, ranged))
        field = SynergyField({1: active})
        board.add_field_effect(field)
        field.apply_initial(board)
        for unit in board.all_units():
            unit.current_mana = 0
        robin.current_hp = robin.max_health = 10
        for foe in (adjacent, ranged):
            foe.current_hp = foe.max_health = 10
            foe.base_stats.defense = 4
            foe.base_stats.attack = 8
        robin.current_mana = 1
        self.save_board(board, robin, '真实本队3光、3灵体、3狂战。正式结算检验固定随机成功与失败。',
                        sponsors=[unit.hero_code for unit in sponsors], draws=dict(spirit=[1, 0], combat=[4, 0]))
        own_attack = self.square(robin, Position(3, 5))
        harden = self.skill(robin, 'harden')

        def spirit(world, seed, *, proc):
            source, foe = world.get_unit(robin.unit_id), world.get_unit(adjacent.unit_id)
            self.assertEqual(source.attack_actions_per_turn(), 1)
            random.seed(seed)
            expected = random.Random(seed)
            self.assertEqual(expected.random() < 0.25, proc)
            self.play(world, harden)
            self.assertEqual(random.getstate(), expected.getstate())
            self.assertEqual((source.current_mana, source.attack_actions_per_turn()), (0, 2 if proc else 1))
            self.play(world, own_attack)
            self.assertEqual(foe.current_hp, 9.75)
            if proc:
                self.play(world, own_attack)
                self.assertEqual((source.attacks_used, foe.current_hp), (2, 9.5))
                self.advance(world, source)
                self.assertEqual(source.attack_actions_per_turn(), 1)
            else:
                with self.assertRaises(core.ActionError):
                    world.perform_action(own_attack)
            return dict(proc=proc, target_hp=foe.current_hp)

        spirit_yes = spirit(board, 1, proc=True)
        spirit_no = spirit(self.restore(), 0, proc=False)

        def incoming(world, enemy, seed):
            source, foe = world.get_unit(robin.unit_id), world.get_unit(enemy.unit_id)
            self.advance(world, foe)
            source.current_mana = 0
            command = self.strike(foe, source)
            self.assertEqual(world.build_queued_action(command).target_unit_ids, [source.unit_id])
            random.seed(seed)
            start = source.current_hp
            self.play(world, command)
            self.assertEqual(foe.attacks_used, 1)
            return start - source.current_hp

        def light(world, seed):
            foe = world.get_unit(adjacent.unit_id)
            self.assertIsNone(foe.get_status('羁绊·光·受击'))
            self.play(world, own_attack)
            self.assertEqual(foe.current_hp, 9.75)
            status = foe.get_status('羁绊·光·受击')
            self.assertIsNotNone(status)
            self.assertEqual((status.source_side, status.duration), (1, 1))
            loss = incoming(world, adjacent, seed)
            self.advance(world, world.get_unit(ranged.unit_id))
            self.assertIsNone(foe.get_status('羁绊·光·受击'))
            return loss

        light_block, light_pass = light(self.restore(), 4), light(self.restore(), 0)
        self.assertEqual((light_block, light_pass), (0, 1))
        berserker_block = incoming(self.restore(), ranged, 4)
        berserker_pass = incoming(self.restore(), ranged, 0)
        berserker_adjacent = incoming(self.restore(), adjacent, 4)
        self.assertEqual((berserker_block, berserker_pass, berserker_adjacent), (0, 1, 1))
        self.evidence(active=active, spirit=dict(proc_seed1=spirit_yes, miss_seed0=spirit_no),
                      light=dict(block_seed4=light_block, miss_seed0=light_pass, expired=True),
                      berserk=dict(ranged_seed4=berserker_block, ranged_seed0=berserker_pass,
                                   adjacent_same_seed4=berserker_adjacent))
