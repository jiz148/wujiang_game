"""R167 rope placement, real return declarations, and standard reactions."""

import gzip
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.arrow_king import RopeAnchorField
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ArrowRopeAudit(GreatGodChoices):
    @staticmethod
    def cast(actor, code, x, y):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code, x=x, y=y)

    @staticmethod
    def marks(battle, actor):
        return [field for field in battle.field_effects
                if isinstance(field, RopeAnchorField) and field.source_id == actor.unit_id]

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def end(self, battle, actor):
        self.assertIs(battle.current_turn_unit(), actor)
        self.play(battle, {'type': 'end_turn'})

    def rope_anchor_replaces_and_returns_to_legal_cells(self):
        archer, occupant, blocker, enemy = (create_hero(code, side) for code, side in
                                            (('excel_r167', 1), ('bard', 1), ('bard', 1), ('bard', 2)))
        battle = self.make_board([(archer, 6, 5), (occupant, 11, 5), (blocker, 10, 4), (enemy, 14, 6)],
                                 (archer, enemy, occupant))
        self.assertEqual(set(archer.skill_map()), {'evasion', 'arrow_rain', 'rope_anchor', 'rope_return', 'binding_shot'})
        anchor, rope = (archer.get_skill(code) for code in ('rope_anchor', 'rope_return'))
        self.assertEqual((archer.targeting_range(), rope.chain_speed, rope.timing), (5, 3, 'instant'))
        with self.assertRaises(core.ActionError):
            self.play(battle, self.cast(archer, 'rope_return', 10, 5))
        with self.assertRaises(core.ActionError):
            self.play(battle, self.cast(archer, 'rope_anchor', 12, 5))
        self.assertEqual((self.marks(battle, archer), anchor.uses_this_battle, rope.uses_this_battle), ([], 0, 0))
        self.save_board(battle, archer, '箭王自身范5，范边有单位可重叠设置绳索锚点')

        mana = archer.current_mana
        first = self.cast(archer, 'rope_anchor', 11, 5)
        self.play(battle, first)
        (original,) = self.marks(battle, archer)
        self.assertEqual(original.to_public_dict(battle)['board_marker'], '绳')
        self.assertEqual((original.affected_cells(battle), occupant.position, archer.position),
                         ([core.Position(11, 5)], core.Position(11, 5), core.Position(6, 5)))
        landings = {(cell['x'], cell['y']) for cell in rope.preview(battle, archer)['cells']}
        self.assertEqual(landings, {(10, 5), (10, 6), (11, 4), (11, 6), (12, 4), (12, 5), (12, 6)})
        for x, y in ((11, 5), (10, 4), (9, 5)):
            with self.assertRaises(core.ActionError):
                self.play(battle, self.cast(archer, 'rope_return', x, y))
        occupied_return = self.cast(archer, 'rope_return', 10, 5)
        self.play(battle, occupied_return)
        self.assertEqual((archer.position, archer.current_mana, archer.normal_move_actions_used,
                          anchor.uses_this_turn, rope.uses_this_battle), (core.Position(10, 5), mana, 0, 1, 1))
        self.assertEqual(self.marks(battle, archer), [original])
        with self.assertRaises(core.ActionError):
            self.play(battle, self.cast(archer, 'rope_anchor', 12, 5))

        self.end(battle, archer)
        self.end(battle, enemy)
        self.end(battle, occupant)
        self.assertIs(battle.current_turn_unit(), archer)
        archer.add_status(StatModifierStatus('实测缩范', range_delta=-3), source=archer)
        self.assertEqual(archer.targeting_range(), 2)
        with self.assertRaises(core.ActionError):
            self.play(battle, self.cast(archer, 'rope_anchor', 13, 5))
        self.assertEqual((self.marks(battle, archer), anchor.uses_this_turn), ([original], 0))
        second = self.cast(archer, 'rope_anchor', 12, 5)
        self.play(battle, second)
        (replacement,) = self.marks(battle, archer)
        self.assertIsNot(replacement, original)
        self.assertEqual((original in battle.field_effects, replacement.cell, archer.position,
                          archer.current_mana, anchor.uses_this_battle),
                         (False, core.Position(12, 5), core.Position(10, 5), mana, 2))
        self.assertEqual(rope.preview(battle, archer)['cells'], [dict(x=12, y=5)])
        self.play(battle, self.cast(archer, 'rope_return', 12, 5))
        self.assertEqual((archer.position, replacement.cell, anchor.uses_this_turn,
                          rope.uses_this_battle), (core.Position(12, 5), core.Position(12, 5), 1, 2))
        atomic_json(Path('outcome.json'), dict(initial_anchor=first, occupied_return=occupied_return,
            available_around_occupied_anchor=sorted(landings), replaced=second, current_range=archer.targeting_range(),
            final_position=archer.position.to_dict()))

    def standard_returns_through_a_lethal_attack_window(self):
        archer, pursuer = create_hero('excel_r167', 1), create_hero('bard', 2)
        battle = self.make_board([(archer, 5, 5), (pursuer, 9, 5)], (archer, pursuer))
        anchor = self.cast(archer, 'rope_anchor', 2, 4)
        self.play(battle, anchor)
        self.play(battle, dict(type='move', unit_id=archer.unit_id,
                               path=[dict(x=x, y=5) for x in (6, 7, 8)]))
        self.assertEqual(archer.position, core.Position(8, 5))
        archer.current_hp, archer.current_mana = 0.25, 0
        pursuer.base_stats.attack = 10
        self.end(battle, archer)
        attack = dict(type='attack', unit_id=pursuer.unit_id, target_unit_id=archer.unit_id)
        battle.perform_action(attack)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual((battle.pending_chain.current_unit_id(), battle.pending_chain.queued_action.speed),
                         (archer.unit_id, 1))
        options = battle.reaction_snapshot_for(archer)['actions']
        rope_options = [item for item in options if item['action_code'] == 'rope_return']
        self.assertEqual(len(rope_options), 1)
        self.assertEqual(rope_options[0]['chain_speed'], 3)
        self.assertNotIn('evasion', {item['action_code'] for item in options})
        self.save_board(battle, archer, '本人已放点并远离点，作为实际敌方致命普攻的速度3回位窗口',
                        incoming=attack, option='rope_return')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertNotIn(archer.unit_id, skipped.units)
        manual = dict(type='chain_react', unit_id=archer.unit_id, action_code='rope_return', x=2, y=4)
        before_moves = archer.normal_move_actions_used

        def resolve(world, payload):
            self.play(world, payload)
            source = world.get_unit(archer.unit_id)
            (mark,) = self.marks(world, source)
            self.assertEqual((source.position, source.current_hp, source.current_mana), (core.Position(2, 4), 0.25, 0))
            self.assertEqual((mark.cell, source.normal_move_actions_used,
                              source.get_skill('rope_anchor').uses_this_battle,
                              source.get_skill('rope_return').uses_this_battle),
                             (core.Position(2, 4), before_moves, 1, 1))
            return dict(position=source.position.to_dict(), hp=source.current_hp, mana=source.current_mana)

        record = dict(attack=attack, anchor=anchor, skip_loses_archer=True, manual=manual,
                      manual_result=resolve(battle, manual), offered=rope_options[0])
        standard = CatChoiceAudit.restore(raw)
        source = standard.get_unit(archer.unit_id)
        options = standard.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(standard, source, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        record['standard_choice'] = chosen
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(rope_options[0]['preview']['cells'], [dict(x=2, y=4)])
        self.assertTrue(rope_options[0]['preview']['requires_target'])
        self.assertIsNotNone(chosen)
        self.assertEqual((chosen.get('action_code'), chosen.get('x'), chosen.get('y')), ('rope_return', 2, 4))
        record['standard_result'] = resolve(standard, chosen)
        self.assertEqual(record['standard_result'], record['manual_result'])
        atomic_json(Path('outcome.json'), record)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
            verified_components=['rope_return'], candidates=len(options), candidate_count_kind='reaction_options',
            samples_wall_cpu_ms=[elapsed], seed=self.audit_spec['seed'], choice=chosen, selection='真实致命普攻前返回'))

        invalid = CatChoiceAudit.restore(raw)
        with self.assertRaises(core.ActionError):
            invalid.perform_action(dict(manual, x=1))
        self.assertIsNotNone(invalid.pending_chain)
        self.assertEqual(invalid.get_unit(archer.unit_id).get_skill('rope_return').uses_this_battle, 0)
