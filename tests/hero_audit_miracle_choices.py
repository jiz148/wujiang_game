"""Ready 30-unit boards for the Miracle Mage's three exclusive skills."""

import gzip
from pathlib import Path
import random

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.heroes.mechanics.foundation import PermanentMagicImmunityTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class TemporaryAttack(core.StatusEffect):
    def __init__(self):
        super().__init__('定向临时攻击', duration=1)

    def modify_stat(self, name, value):
        return value + 2 if name == 'attack' else value


class MiracleChoices(Factory):
    def board(self, *, enemy_code, clustered=False):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        mage, enemy = create_hero('excel_r146', 1), create_hero(enemy_code, 2)
        battle.add_unit(mage, core.Position(4, 4))
        battle.add_unit(enemy, core.Position(13, 4) if clustered else core.Position(5, 4))
        allies = []
        if clustered:
            for cell in (core.Position(6, 4), core.Position(6, 6), core.Position(7, 5)):
                ally = create_hero('excel_r145', 1)
                battle.add_unit(ally, cell)
                allies.append(ally)
        for i in range(30 - len(battle.all_units())):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            if not clustered:
                unit.traits.append(FlyingTrait().bind(unit))
            battle.add_unit(unit, core.Position(1 + i % 12, 12 + i // 12))
        battle.configure_turn_order([mage.unit_id, enemy.unit_id, *(ally.unit_id for ally in allies)])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), mage)
        return battle, mage, enemy, allies

    @staticmethod
    def restore():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    @staticmethod
    def free_action(battle):
        return ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')[0]

    def favorable_wavelength(self):
        battle, mage, enemy, _ = self.board(enemy_code='excel_r145')
        enemy.max_health = enemy.current_hp = 16
        enemy.base_stats.attack, enemy.base_stats.defense = 8, 6
        enemy.base_stats.speed, enemy.base_stats.attack_range = 2, 3
        enemy.shields = 2
        battle.perform_action(dict(type='attack', unit_id=mage.unit_id, target_unit_id=enemy.unit_id))
        self.settle(battle)
        self.assertEqual((mage.attacks_used, enemy.total_shields()), (1, 1))
        enemy.add_status(TemporaryAttack(), source=enemy)
        code = 'wavelength_conversion'
        invalid = dict(type='skill', unit_id=mage.unit_id, skill_code=code,
                       option_code='attack:mana', target_unit_id=enemy.unit_id)
        with self.assertRaises(core.ActionError):
            battle.perform_action(invalid)
        self.assertEqual(enemy.stat('attack'), 10)
        self.save_board(battle, mage, '已用普攻。敌将有效攻10、范3且仍有一层盾，互换攻范收益最大')
        cast = invalid | {'option_code': 'attack:attack_range'}
        manual = self.play_wavelength(battle, mage, enemy, cast)
        restored = self.restore()
        chosen = self.free_action(restored)
        record = dict(manual=cast, manual_result=manual, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((chosen.get('skill_code'), chosen.get('target_unit_id'), chosen.get('option_code')),
                         (code, enemy.unit_id, 'attack:attack_range'))
        actual = self.play_wavelength(restored, restored.get_unit(mage.unit_id), restored.get_unit(enemy.unit_id), chosen)
        self.assertEqual(actual, manual)
        atomic_json(Path('outcome.json'), record | dict(standard_result=actual))

    def play_wavelength(self, battle, mage, target, cast):
        mana = mage.current_mana
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual((target.stat('attack'), target.stat('attack_range'), target.total_shields()), (3, 10, 0))
        self.assertEqual(mage.current_mana, mana)
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        self.assertEqual(mage.get_skill('wavelength_conversion').uses_this_turn, 1)
        for _ in range(2):
            battle.perform_action(dict(type='end_turn'))
            self.settle(battle)
        self.assertFalse(target.has_status('定向临时攻击'))
        self.assertEqual((target.stat('attack'), target.stat('attack_range')), (1, 10))
        return [target.stat('attack'), target.stat('attack_range'), target.total_shields()]

    def favorable_purification(self):
        battle, mage, enemy, _ = self.board(enemy_code='excel_r031')
        enemy.max_health = enemy.current_hp = 8
        mage.current_mana = 4
        enemy.traits.append(PermanentMagicImmunityTrait().bind(enemy))
        enemy.shields = 2
        battle.perform_action(dict(type='attack', unit_id=mage.unit_id, target_unit_id=enemy.unit_id))
        self.settle(battle)
        self.assertEqual((mage.attacks_used, enemy.total_shields()), (1, 1))
        traits = [type(trait) for trait in enemy.traits]
        self.assertTrue(enemy.magic_immunity)
        cast = dict(type='skill', unit_id=mage.unit_id, skill_code='miracle_purification', target_unit_id=enemy.unit_id)
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual([type(trait) for trait in enemy.traits], traits)
        self.assertEqual(enemy.total_shields(), 0)
        flight = mage.get_skill('flying_king_magic')
        cells = next(cells for cells in flight.patterns(battle, mage)
                     if mage.position in cells and enemy.position not in cells)
        battle.perform_action(dict(type='skill', unit_id=mage.unit_id, skill_code=flight.code,
                                   cells=[cell.to_dict() for cell in cells]))
        self.settle(battle)
        self.assertTrue(mage.has_flying)
        self.assertEqual(flight.uses_this_battle, 1)
        self.save_board(battle, mage, '具有魔免特性的敌将已被净化消耗护盾，保有全部原特性，允许再次净化')
        expected = self.play_purification(battle, mage, enemy, cast)
        restored = self.restore()
        chosen = self.free_action(restored)
        record = dict(manual=cast, manual_result=expected, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((chosen.get('skill_code'), chosen.get('target_unit_id')), ('miracle_purification', enemy.unit_id))
        actual = self.play_purification(restored, restored.get_unit(mage.unit_id), restored.get_unit(enemy.unit_id), chosen)
        self.assertEqual(actual, expected)
        next_action = self.free_action(restored)
        self.assertNotEqual(next_action.get('skill_code'), 'miracle_purification')
        atomic_json(Path('outcome.json'), record | dict(standard_result=actual, next_standard=next_action))

    def play_purification(self, battle, mage, target, cast):
        hp, mana = target.current_hp, mage.current_mana
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual([type(trait) for trait in target.traits], [FlyingTrait])
        self.assertFalse(target.magic_immunity)
        self.assertTrue(target.has_flying)
        self.assertEqual(target.current_hp, hp)
        self.assertEqual(mage.current_mana, mana - 1)
        return dict(hp=target.current_hp, mana=mage.current_mana, traits=[trait.name for trait in target.traits])

    def favorable_flight(self):
        battle, mage, enemy, allies = self.board(enemy_code='excel_r031', clustered=True)
        mage.current_mana = 0
        friends = [mage, *allies]
        ids = [unit.unit_id for unit in friends]
        skill = mage.get_skill('flying_king_magic')
        cells = next(cells for cells in skill.patterns(battle, mage)
                     if all(unit.position in cells for unit in friends) and enemy.position not in cells)
        self.assertEqual(len(set(cells)), 36)
        self.save_board(battle, mage, '6×6能覆盖四名接近的友方且排除远处敌军')
        cast = dict(type='skill', unit_id=mage.unit_id, skill_code=skill.code,
                    cells=[cell.to_dict() for cell in cells])
        self.play_flight(battle, mage, ids, cast)
        restored = self.restore()
        chosen = self.free_action(restored)
        record = dict(manual=cast, manual_recipients=ids, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), skill.code)
        self.play_flight(restored, restored.get_unit(mage.unit_id), ids, chosen)
        atomic_json(Path('outcome.json'), record | dict(standard_recipients=ids))

    def play_flight(self, battle, mage, ids, cast):
        originals = {unit.unit_id: [type(trait) for trait in unit.traits] for unit in battle.all_units()}
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual({unit.unit_id for unit in battle.all_units() if unit.has_flying}, set(ids))
        for uid in ids:
            unit = battle.get_unit(uid)
            self.assertEqual([type(trait) for trait in unit.traits], [*originals[uid], FlyingTrait])
        self.assertEqual(mage.get_skill('flying_king_magic').uses_this_battle, 1)
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        battle.resolve_damage(core.DamageContext(source=None, target=mage, attack_power=0, raw_damage=99,
            is_skill=False, from_field_effect=True, action_name='飞行持续：来源正式离场'))
        self.assertFalse(mage.alive)
        self.assertTrue(all(battle.get_unit(uid).has_flying for uid in ids if uid != mage.unit_id))
