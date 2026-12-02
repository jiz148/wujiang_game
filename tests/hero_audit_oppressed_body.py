"""R171 body cell declarations, immunity, equipment and standard AI choices."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.oppressed_people import CellularPeopleTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class OppressedBodyAudit(MirrorCommonAudit):
    @staticmethod
    def body(unit):
        return next(trait for trait in unit.traits if isinstance(trait, CellularPeopleTrait))

    def cells(self, battle, unit):
        return [(cell['x'], cell['y'], cell['hp'], cell['max_hp'])
                for cell in self.body(unit).public_cell_health(battle)]

    @staticmethod
    def square(x, y):
        return [dict(x=column, y=row) for row in (y, y + 1) for column in (x, x + 1)]

    @staticmethod
    def attack(actor, target, x, y, origin=None):
        action = dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id, x=x, y=y)
        if origin is not None:
            action['cell_origin_offset'] = list(origin)
        return action

    def trigger(self, actual, started, components, action, selection, **detail):
        wall, cpu = started
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=actual, seed=self.audit_spec['seed'],
            samples_wall_cpu_ms=[[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]],
            verified_components=components, choice=action, selection=selection, **detail))

    def area_and_targeted_damage_keep_disconnected_survivors(self):
        people, bomber, marksman = (create_hero(code, side) for code, side in (
            ('excel_r171', 1), ('excel_r171', 2), ('elite_soldier', 2)))
        people.base_stats.defense = 5
        marksman.base_stats.attack = 6
        marksman.base_attack_actions_per_turn = 3
        battle = self.make_board([(people, 5, 5), (bomber, 8, 7), (marksman, 6, 4)],
                                 (bomber, marksman, people))
        self.body(people).add_cell(core.Position(6, 5))
        self.body(people).add_cell(core.Position(7, 5))
        self.body(bomber).add_cell(core.Position(9, 7))
        action = self.skill(bomber, 'oppressed_redemption', choice_code='9,7', cells=self.square(5, 5))
        self.save_board(battle, people, '无视魔免的2×2只盖西侧两格，北侧射手可直射中格、斜射两端')
        actual_units = len(battle.all_units())
        started = perf_counter(), process_time()
        self.play(battle, action)
        self.trigger(actual_units, started, ['CellularPeopleTrait'], action, '正式范围伤害按实际命中身体格分别结算')
        after_area = self.cells(battle, people)
        self.assertEqual(after_area, [(5, 5, 0.75, 1), (6, 5, 0.75, 1), (7, 5, 1, 1)])
        self.assertEqual((people.current_hp, people.max_health), (2.5, 3))

        self.advance(battle, marksman)
        middle = self.attack(marksman, people, 6, 5)
        self.play(battle, middle)
        disconnected = self.cells(battle, people)
        self.assertTrue(people.alive)
        self.assertEqual(disconnected, [(5, 5, 0.75, 1), (7, 5, 1, 1)])
        self.assertCountEqual(battle.unit_cells(people), [core.Position(5, 5), core.Position(7, 5)])
        self.assertEqual((people.current_hp, people.max_health), (1.75, 2))
        west, east = self.attack(marksman, people, 5, 5), self.attack(marksman, people, 7, 5)
        self.play(battle, west)
        last = self.cells(battle, people)
        self.assertTrue(people.alive)
        self.assertEqual(last, [(7, 5, 1, 1)])
        self.assertEqual((people.current_hp, people.max_health), (1, 1))
        self.play(battle, east)
        self.assertFalse(people.alive)
        self.assertNotIn(people.unit_id, battle.units)
        atomic_json(Path('outcome.json'), dict(action=action, after_area=after_area, targeted_actions=[middle, west, east],
                    disconnected=disconnected, last=last, defeated=not people.alive))

    def regular_magic_is_blocked_and_equipment_cannot_attach(self):
        people, bomber, puppet, host = (create_hero(code, side) for code, side in (
            ('excel_r171', 1), ('excel_r171', 2), ('excel_r341', 1), ('elite_soldier', 1)))
        battle = self.make_board([(people, 5, 5), (bomber, 9, 5), (puppet, 4, 6), (host, 5, 6)],
                                 (bomber, puppet, people))
        self.body(people).add_cell(core.Position(6, 5))
        host.current_mana = 0
        blast = self.skill(bomber, 'oppressed_catapult', cells=self.square(5, 5))
        self.save_board(battle, people, '投石器覆盖两格魔免人民及非魔免见证；傀儡可触及两种宿主')
        self.assertTrue(people.magic_immunity)
        self.assertCountEqual(battle.build_queued_action(blast).target_unit_ids, (people.unit_id, host.unit_id))
        queue_size = len(battle.all_units())
        started = perf_counter(), process_time()
        self.play(battle, blast)
        self.trigger(queue_size, started, ['PermanentMagicImmunityTrait'], blast,
                     '正式敌方投石器同时命中魔免身体和非魔免见证')
        after_blast = self.cells(battle, people)
        self.assertEqual(after_blast, [(5, 5, 1, 1), (6, 5, 1, 1)])
        self.assertEqual(host.current_hp, 0.5)
        self.assertFalse(people.has_status('受伤后易伤'))

        self.advance(battle, puppet)
        self.assertTrue(battle.unit_target_in_range_and_line(puppet, people, puppet.targeting_range()))
        self.assertFalse(battle.unit_can_host_equipment(people, puppet))
        invalid = self.skill(puppet, 'puppet_equip', target_unit_id=people.unit_id)
        valid = self.skill(puppet, 'puppet_equip', target_unit_id=host.unit_id)
        with self.assertRaises(core.ActionError):
            self.play(battle, invalid)
        self.assertIsNone(getattr(puppet, 'equipped_to_id', None))
        self.play(battle, valid)
        self.assertEqual(puppet.equipped_to_id, host.unit_id)
        self.assertIsNone(puppet.position)
        atomic_json(Path('outcome.json'), dict(blast=blast, after_blast=after_blast, witness_hp=host.current_hp,
                    rejected=invalid, accepted=valid, equipped_host=puppet.equipped_to_id))

    def healer_selects_one_wounded_cell(self):
        people, healer, enemy = (create_hero(code, side) for code, side in (
            ('excel_r171', 1), ('bard', 1), ('elite_soldier', 2)))
        battle = self.make_board([(people, 5, 5), (healer, 4, 5), (enemy, 11, 5)], (healer, people, enemy))
        body = self.body(people)
        body.add_cell(core.Position(6, 5))
        body.cell_hp.update({(0, 0): 0.75, (1, 0): 0.25})
        body.sync_total()
        action = self.skill(healer, 'heal', target_unit_id=people.unit_id)
        self.save_board(battle, people, '同队吟游诗人回血，两格分别缺1/4和3/4，只能治一格')

        def declare(board):
            board.perform_action(action)
            while board.pending_chain is not None:
                board.perform_action({'type': 'chain_skip'})
            prompt = board.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_option_selection', healer.unit_id))
            self.assertCountEqual(prompt['options'], ('5,5', '6,5'))

        def resolve(board, choice):
            self.play(board, choice)
            resident = board.get_unit(people.unit_id)
            self.assertEqual((resident.current_hp, resident.max_health), (1.25, 2))
            return self.cells(board, resident)

        declare(battle)
        manual = dict(type='damage_choice', unit_id=healer.unit_id, target_unit_id='5,5')
        manual_result = resolve(battle, manual)
        self.assertEqual(manual_result, [(5, 5, 1, 1), (6, 5, 0.25, 1)])

        standard = self.restore()
        declare(standard)
        started = perf_counter(), process_time()
        chosen = ai.choose_damage_choice_action(standard)
        self.assertEqual(chosen['target_unit_id'], '6,5')
        standard_result = resolve(standard, chosen)
        self.trigger(len(standard.all_units()), started, ['CellularPeopleTrait'], chosen,
                     '正式标准AI选择较缺血的格，治疗只作用于该格', candidates=2)
        self.assertEqual(standard_result, [(5, 5, 0.75, 1), (6, 5, 0.5, 1)])
        atomic_json(Path('outcome.json'), dict(skill=action, manual=manual, manual_result=manual_result,
                    standard=chosen, standard_result=standard_result))

    def standard_uses_each_legal_attack_origin_once(self):
        people, west, east, witness = (create_hero(code, side) for code, side in (
            ('excel_r171', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        people.cannot_move = people.cannot_use_skills = True
        west.cannot_use_skills = east.cannot_use_skills = True
        battle = self.make_board([(people, 5, 5), (west, 3, 5), (east, 8, 5), (witness, 11, 9)], (people, witness))
        self.body(people).add_cell(core.Position(6, 5))
        west_attack = self.attack(people, west, 3, 5, (0, 0))
        east_attack = self.attack(people, east, 8, 5, (1, 0))
        self.save_board(battle, people, '限制移动和技能，两个身体格各有一个只有自身能攻击的敌人')
        with self.assertRaises(core.ActionError):
            self.play(battle, self.attack(people, west, 3, 5, (1, 0)))
        self.play(battle, west_attack)
        self.assertNotIn(west.unit_id, battle.units)
        self.assertEqual(self.body(people).used_attack_offsets, {(0, 0)})
        with self.assertRaises(core.ActionError):
            self.play(battle, self.attack(people, east, 8, 5, (0, 0)))
        self.play(battle, east_attack)
        self.assertNotIn(east.unit_id, battle.units)
        self.assertEqual(self.body(people).used_attack_offsets, {(0, 0), (1, 0)})

        standard = self.restore()
        resident = standard.get_unit(people.unit_id)
        cases = {(west.unit_id, (0, 0)), (east.unit_id, (1, 0))}
        chosen = []
        for _ in cases:
            decision, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
            self.assertEqual(decision.get('type'), 'attack')
            chosen.append(decision)
            self.play(standard, decision)
            self.assertNotIn(decision['target_unit_id'], standard.units)
        self.assertCountEqual([(entry['target_unit_id'], tuple(entry['cell_origin_offset'])) for entry in chosen], cases)
        self.assertEqual(self.body(resident).used_attack_offsets, {(0, 0), (1, 0)})
        self.advance(standard, resident)
        self.assertEqual((resident.attacks_used, self.body(resident).used_attack_offsets), (0, set()))
        atomic_json(Path('outcome.json'), dict(manual=[west_attack, east_attack], standard=chosen,
                    defeated=[west.unit_id, east.unit_id], refreshed_slots=[(0, 0), (1, 0)]))
