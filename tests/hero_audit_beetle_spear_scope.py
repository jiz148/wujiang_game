"""R172 exact spear settlement and the opt-in displacement-score boundary."""

from contextlib import nullcontext
from pathlib import Path
import random
from unittest.mock import patch

from hero_audit_beetle_spear import BeetleSpearAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.beetle import BeetleSpearSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_acceleration import _id_state, position_value_diagnostic_scope
from wujiang.tools.ai_stress import atomic_json


class DirectedDisplacement(core.Trait):
    """A deterministic recipient movement through the public damage callback."""

    def __init__(self):
        super().__init__('兵刺伤后受体位移测试')

    def on_battle_damage(self, battle, context):
        if context.target is self.owner and context.actual_damage > 0 and 'beetle_spear' in context.tags:
            battle.move_unit(self.owner, core.Position(9, 6), via_skill=True, forced=True,
                             straight_only=True, exact_distance=1)


class BeetleSpearScopeAudit(BeetleSpearAudit):
    @staticmethod
    def relevant_state(world, actor, units):
        rows = [(world.units.get(unit.unit_id) is unit, unit.position, unit.current_hp, unit.total_shields())
                for unit in units]
        spear = actor.get_skill('beetle_spear')
        return rows, actor.current_mana, spear.cooldown_remaining, spear.uses_this_battle

    def position_score_only_observes_live_physical_displacement(self):
        records = {}
        normal_position = getattr(BeetleSpearSkill, 'ai_displaced_unit_position_value', None)
        for displaced in (False, True):
            actor, friend, doomed, shielded, moved, nearby = (create_hero(code, side) for code, side in (
                ('excel_r172', 1), ('elite_soldier', 1), ('elite_soldier', 2), ('elite_soldier', 2),
                ('elite_soldier', 2), ('elite_soldier', 1)))
            world = self.make_board([(actor, 5, 5), (friend, 6, 5), (doomed, 7, 5),
                                     (shielded, 8, 5), (moved, 9, 5), (nearby, 10, 7)], (actor, doomed))
            actor.current_mana = friend.current_mana = 0
            for ally in world.all_units():
                if ally.player_id == actor.player_id and ally not in (actor, nearby):
                    ally.cannot_attack = True
            for unit in (friend, doomed, shielded, moved):
                unit.base_stats.defense = 3
                unit.current_mana = 0
            doomed.current_hp = 0.125
            shielded.shields = 1
            moved.cannot_attack = True
            nearby.base_stats.attack_range = 1
            if displaced:
                moved.traits.append(DirectedDisplacement().bind(moved))
            units = (friend, doomed, shielded, moved, nearby)
            payload = self.spear(actor)
            skill = actor.get_skill('beetle_spear')
            before = self.relevant_state(world, actor, units), random.getstate(), _id_state()
            position_calls, legacy_calls = [], []

            def track_position(skill, battle, unit):
                value = normal_position(skill, battle, unit)
                position_calls.append((unit.unit_id, unit.position.to_dict(), value))
                return value

            tracker = (patch.object(BeetleSpearSkill, 'ai_displaced_unit_position_value', track_position)
                       if normal_position is not None else nullcontext())
            with tracker, position_value_diagnostic_scope(legacy_calls.append), ai.ai_enemy_view(world, actor.player_id):
                score = ai.reviewed_r18_effect_score(world, actor, skill, payload, ai.difficulty_profile('standard'))
            restored = (self.relevant_state(world, actor, units), random.getstate(), _id_state()) == before
            self.play(world, payload)
            records[displaced] = dict(score=score, local_position_calls=position_calls,
                                      legacy_position_reads=legacy_calls, restored=restored,
                                      moved_id=moved.unit_id, moved_position=moved.position.to_dict(),
                                      damage_receipt=[friend.current_hp, shielded.current_hp, moved.current_hp],
                                      shield_remaining=shielded.total_shields(), doomed_id=doomed.unit_id,
                                      destroyed=doomed.unit_id not in world.units, outside_hp=nearby.current_hp,
                                      mana=actor.current_mana, cooldown=skill.cooldown_remaining,
                                      uses=skill.uses_this_battle)
            atomic_json(Path('outcome.json'), dict(held=records.get(False), displaced=records.get(True)))

        for displaced, evidence in records.items():
            self.assertTrue(evidence['restored'])
            self.assertTrue(evidence['destroyed'])
            self.assertEqual((evidence['damage_receipt'][1], evidence['shield_remaining']), (1, 0))
            self.assertEqual(evidence['moved_position'], {'x': 9, 'y': 6 if displaced else 5})
            self.assertLess(evidence['damage_receipt'][0], 1)
            self.assertLess(evidence['damage_receipt'][2], 1)
            self.assertEqual(evidence['outside_hp'], 1)
            self.assertEqual((evidence['mana'], evidence['cooldown'], evidence['uses']), (0, 2, 1))
        self.assertEqual(records[False]['damage_receipt'], records[True]['damage_receipt'])
        self.assertEqual([evidence['legacy_position_reads'] for evidence in records.values()], [[], []])
        self.assertEqual(records[False]['local_position_calls'], [])
        moved_id = records[True]['moved_id']
        self.assertEqual(records[True]['local_position_calls'], [(moved_id, {'x': 9, 'y': 6}, -30.0),
                                                               (moved_id, {'x': 9, 'y': 5}, 0.0)])
        self.assertEqual(records[True]['score'] - records[False]['score'], 30.0)
