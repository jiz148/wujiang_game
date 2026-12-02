"""R166 active Electric Wind through formal commands and standard choice."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ElectricActiveAudit(GreatGodChoices):
    @staticmethod
    def cast(actor, columns, rows):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='electric_wind',
                    cells=[dict(x=x, y=y) for x in columns for y in rows])

    @staticmethod
    def cells(payload):
        return {(p['x'], p['y']) for p in payload.get('cells', [])}

    @staticmethod
    def duration(unit):
        status = unit.get_status('电风')
        return status.duration if status else 0

    def perform(self, board, action):
        board.perform_action(action)
        self.settle(board)

    def move(self, board, unit, *steps):
        self.perform(board, dict(type='move', unit_id=unit.unit_id,
                                 path=[dict(x=x, y=y) for x, y in steps]))

    def end(self, board, unit):
        self.assertIs(board.current_turn_unit(), unit)
        self.perform(board, {'type': 'end_turn'})

    def standard_chooses_enemy_rectangle_without_friendly_damage(self):
        caster = create_hero('excel_r166', 1)
        north = [create_hero('bard', 2) for _ in range(3)]
        east, ally, decoy = (create_hero('bard', side) for side in (2, 1, 2))
        targets = [*north, east, ally]
        board = self.make_board([(caster, 5, 6), (north[0], 6, 2), (north[1], 5, 3),
                                 (north[2], 7, 2), (east, 8, 4), (ally, 8, 3), (decoy, 2, 4)],
                                (caster, *north, east, ally, decoy))
        self.assertEqual(set(caster.skill_map()), {'electric_wind', 'remote_dragon_breath', 'shensu', 'protection'})
        caster.current_mana = 0
        ally.current_mana, ally.base_stats.speed = 0, 1
        for unit in targets:
            self.assertIsNone(unit.get_status('电风'))
            unit.current_hp = unit.max_health = 8
        self.move(board, caster, (5, 5), (6, 4))
        self.assertEqual(caster.position, core.Position(6, 4))
        self.perform(board, dict(type='attack', unit_id=caster.unit_id, target_unit_id=decoy.unit_id))
        self.assertEqual((caster.attacks_used, caster.normal_move_actions_used), (1, 1))

        north_cast, east_cast = self.cast(caster, (5, 6, 7), (2, 3)), self.cast(caster, (7, 8), (3, 4, 5))
        skill = caster.get_skill('electric_wind')
        patterns = {frozenset((p.x, p.y) for p in pattern) for pattern in skill.patterns(board, caster)}
        self.assertEqual(len(patterns), 4)
        self.assertIn(frozenset(self.cells(north_cast)), patterns)
        self.assertIn(frozenset(self.cells(east_cast)), patterns)
        with self.assertRaises(core.ActionError):
            self.perform(board, dict(north_cast, cells=north_cast['cells'][:-1]))
        self.assertEqual((skill.cooldown_remaining, skill.uses_this_battle), (0, 0))
        self.save_board(board, caster, '主动电风同盘：北向三敌，东向一敌一友，无普攻／移动额度及魔')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())

        def resolve(world, payload, expected):
            source = world.get_unit(caster.unit_id)
            power = source.stat('attack')
            expected_ids = {unit.unit_id for unit in expected}
            before = {unit.unit_id: world.get_unit(unit.unit_id).stat('speed') for unit in targets}
            self.perform(world, payload)
            self.assertEqual((source.current_mana, source.get_skill('electric_wind').cooldown_remaining,
                              source.get_skill('electric_wind').uses_this_battle, self.duration(source)), (0, 2, 1, 0))
            result = {}
            for original in targets:
                target = world.get_unit(original.unit_id)
                hit = target.unit_id in expected_ids
                damage = world.damage_rule.calculate_damage(power, target.stat('defense')) if hit else 0
                self.assertEqual((target.current_hp, self.duration(target), target.stat('speed')),
                    (8 - damage, 2 if hit else 0, max(1, before[target.unit_id] - int(hit))))
                result[target.unit_id] = dict(hp=target.current_hp, duration=self.duration(target),
                                              speed=target.stat('speed'))
            return result

        outcome_path = Path('outcome.json')
        record = dict(north=north_cast, east=east_cast,
                      manual_north=resolve(board, north_cast, north),
                      manual_east=resolve(CatChoiceAudit.restore(raw), east_cast, [east, ally]))
        standard = CatChoiceAudit.restore(raw)
        choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record['standard_choice'] = choice
        atomic_json(outcome_path, record)
        self.assertEqual(choice.get('skill_code'), 'electric_wind')
        self.assertEqual(self.cells(choice), self.cells(north_cast))
        record['standard_result'] = resolve(standard, choice, north)
        self.assertEqual(record['standard_result'], record['manual_north'])
        atomic_json(outcome_path, record)

    def active_cooldown_and_victim_two_turns(self):
        caster, target, witness = (create_hero(code, side) for code, side in
                                   (('excel_r166', 1), ('bard', 2), ('bard', 1)))
        board = self.make_board([(caster, 4, 6), (target, 5, 2), (witness, 5, 0)], (caster, target, witness))
        target.current_hp = target.max_health = 8
        witness.current_hp = witness.max_health = 8
        witness.base_stats.defense = 1
        self.move(board, caster, (4, 5), (5, 4))
        cast = self.cast(caster, (4, 5, 6), (2, 3))
        self.assertIsNone(target.get_status('电风'))
        self.perform(board, cast)
        skill = caster.get_skill('electric_wind')
        buff = next(skill for skill in target.skills if skill.name == '守*2')
        guard = dict(type='skill', unit_id=target.unit_id, skill_code=buff.code, target_unit_id=target.unit_id)

        def clock():
            return skill.cooldown_remaining, self.duration(target), target.stat('speed')

        self.assertEqual(clock(), (2, 2, 1))
        self.end(board, caster)
        self.assertEqual(clock(), (1, 2, 1))
        mana = target.current_mana
        with self.assertRaisesRegex(core.ActionError, '电风状态下不能使用技能'):
            self.perform(board, guard)
        self.assertEqual((target.current_mana, buff.uses_this_battle), (mana, 0))
        self.move(board, target, (5, 1))
        self.perform(board, dict(type='attack', unit_id=target.unit_id, target_unit_id=witness.unit_id))
        self.assertEqual(target.position, core.Position(5, 1))
        self.assertLess(witness.current_hp, 8)
        self.end(board, target)
        self.assertEqual(clock(), (1, 1, 1))
        self.end(board, witness)
        self.assertEqual(clock(), (1, 1, 1))
        with self.assertRaises(core.ActionError):
            self.perform(board, cast)
        self.assertEqual(skill.uses_this_battle, 1)
        self.end(board, caster)
        self.assertEqual(clock(), (0, 1, 1))
        with self.assertRaisesRegex(core.ActionError, '电风状态下不能使用技能'):
            self.perform(board, guard)
        self.end(board, target)
        self.assertEqual(clock(), (0, 0, 2))

        self.end(board, witness)
        self.end(board, caster)
        defense = target.stat('defense')
        self.perform(board, guard)
        self.assertEqual((target.stat('defense'), buff.uses_this_battle), (defense + 1, 1))
        self.end(board, target)
        self.end(board, witness)
        self.move(board, caster, (5, 3))
        recast = self.cast(caster, (4, 5, 6), (1, 2))
        self.perform(board, recast)
        self.assertEqual((clock(), skill.uses_this_battle), ((2, 2, 1), 2))
        atomic_json(Path('outcome.json'), dict(actual_units=len(board.all_units()), cast=cast, recast=recast,
            post_expiry_defense=defense + 1, skill_uses=skill.uses_this_battle, sealed_again=clock(),
            victim=target.position.to_dict(), basic_attack_witness_hp=witness.current_hp))
