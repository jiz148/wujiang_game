"""Formal declaration limit and defense wear of R170 天地的光藓."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.tree_moss import TreeMossDefenseTrait, TreeMossTurnLimitTrait
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class TreeMossCounterAudit(MirrorCommonAudit):
    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def receipts(actor):
        defense = next(item for item in actor.traits if isinstance(item, TreeMossDefenseTrait))
        limit = next(item for item in actor.traits if isinstance(item, TreeMossTurnLimitTrait))
        return defense, limit

    def attack_and_skill_share_one_declaration_and_wear_persists_to_floor(self):
        outcomes = []
        for first_kind in ('attack', 'skill'):
            with self.subTest(first_kind=first_kind):
                moss, ally, enemy, next_enemy = [create_hero(code, side) for code, side in (
                    ('excel_r170', 1), ('bard', 1), ('excel_r102', 2), ('bard', 2))]
                board = self.make_board([(enemy, 5, 5), (moss, 6, 5), (ally, 7, 5), (next_enemy, 6, 6)],
                                        (enemy, next_enemy, moss, ally))
                moss.current_hp = moss.max_health = ally.current_hp = ally.max_health = 8
                moss.shields = 1
                enemy.base_stats.attack = next_enemy.base_stats.attack = 4
                wear, limit = self.receipts(moss)
                self.assertEqual((moss.stat('defense'), wear.defense_loss, limit.first_declaration), (4, 0, ''))
                attack = self.attack(enemy, moss)
                pierce = self.skill(enemy, 'pierce', cells=[moss.position.to_dict(), ally.position.to_dict()])
                choices = (attack, pierce) if first_kind == 'attack' else (pierce, attack)
                self.assertCountEqual(board.build_queued_action(pierce).target_unit_ids, (moss.unit_id, ally.unit_id))
                wall, cpu = perf_counter(), process_time()
                self.play(board, choices[0])
                sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
                first = limit.first_declaration
                self.assertTrue(first)
                self.assertEqual((moss.current_hp, moss.total_shields(), moss.stat('defense'), wear.defense_loss),
                                 (8, 0, 3, 1))
                # Both orders use two different legal actions against the same recipient.
                self.play(board, choices[1])
                self.assertEqual((moss.current_hp, moss.stat('defense'), wear.defense_loss, limit.first_declaration),
                                 (8, 3, 1, first))
                self.assertEqual(len(limit.blocked_declarations), 1)
                self.assertLess(ally.current_hp, 8)
                self.assertEqual((enemy.attacks_used, enemy.get_skill('pierce').uses_this_turn), (1, 1))
                if first_kind == 'attack':
                    atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                        seed=self.audit_spec['seed'], candidates=1, choice=choices[0], samples_wall_cpu_ms=[sample],
                        verified_components=['TreeMossDefenseTrait', 'TreeMossTurnLimitTrait'],
                        selection='真实首次普攻被盾完全吸收但仍减守并用掉同轮唯一受击额度'))

                ally_hp = ally.current_hp
                for expected_defense, expected_loss in ((2, 2), (1, 3), (1, 3)):
                    self.advance(board, next_enemy)
                    hp = moss.current_hp
                    self.play(board, self.attack(next_enemy, moss))
                    self.assertLess(moss.current_hp, hp)
                    self.assertEqual((moss.stat('defense'), wear.defense_loss, len(limit.blocked_declarations)),
                                     (expected_defense, expected_loss, 0))
                outcomes.append(dict(first_kind=first_kind, first_action=choices[0], second_action=choices[1],
                                     moss_hp_after_first_turn=8, ally_hp=ally_hp,
                                     final_hp=moss.current_hp, permanent_wear=wear.defense_loss,
                                     final_defense=moss.stat('defense')))
        atomic_json(Path('outcome.json'), dict(orders=outcomes))

    def standard_keeps_protection_for_a_future_declaration(self):
        moss, enemy = create_hero('excel_r170', 1), create_hero('bard', 2)
        board = self.make_board([(enemy, 5, 5), (moss, 6, 5)], (enemy, moss))
        moss.current_hp, moss.current_mana, moss.shields = 0.25, 2, 1
        enemy.base_stats.attack, enemy.base_attack_actions_per_turn = 10, 2
        attack = self.attack(enemy, moss)
        self.play(board, attack)
        self.assertEqual((moss.current_hp, moss.stat('defense'), moss.total_shields()), (0.25, 3, 0))
        self.save_board(board, moss, '同一敌将内首击已被单盾挡住，第二次高攻声明即使放弃保护也不会伤本体')

        def declare_again(world):
            world.perform_action(attack)
            while (world.pending_chain is not None
                   and world.pending_chain.current_unit_id() != moss.unit_id):
                world.perform_action({'type': 'chain_skip'})
            source = world.get_unit(moss.unit_id)
            return source, world.reaction_snapshot_for(source)['actions'] if world.pending_chain else []

        manual, options = declare_again(board)
        available = any(option['action_code'] == 'protection' for option in options)
        if available:
            wasted = dict(type='chain_react', unit_id=moss.unit_id, action_code='protection')
            self.play(board, wasted)
            self.assertEqual((manual.current_hp, manual.current_mana), (0.25, 1))
        else:
            self.assertEqual((manual.current_hp, manual.current_mana), (0.25, 2))

        standard = self.restore()
        source, options = declare_again(standard)
        chosen = ai.choose_chain_reaction(standard, source, options, 'standard') if options else None
        if chosen:
            self.play(standard, chosen)
        else:
            self.settle(standard)
        atomic_json(Path('outcome.json'), dict(incoming=attack, manual_paid=available, chosen=chosen,
                    actual_health=source.current_hp, actual_mana=source.current_mana,
                    protection_uses=source.get_skill('protection').uses_this_battle))
        self.assertTrue(chosen is None or chosen.get('type') == 'chain_skip')
        self.assertEqual((source.current_hp, source.current_mana, source.stat('defense'),
                          source.get_skill('protection').uses_this_battle), (0.25, 2, 3, 0))
