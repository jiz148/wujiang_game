"""An absent caster cannot leave an owner-clock rain field behind forever."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.heroes.arrow_king import ArrowRainField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ArrowRainSource(MirrorCommonAudit):
    def the_destroyed_casters_old_rain_no_longer_ticks(self):
        actor, friendly, killer, witness = (create_hero(code, side) for code, side in (
            ('excel_r167', 1), ('elite_soldier', 1), ('bard', 2), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 3, 5), (friendly, 3, 8), (killer, 6, 5), (witness, 9, 6)],
                                 (actor, killer, friendly))
        actor.current_hp = 0.25
        killer.base_stats.attack = 10
        witness.current_hp = witness.max_health = 8
        witness.base_stats.defense = 4
        cast = self.skill(actor, 'arrow_rain', cells=[dict(x=x, y=y) for x in (8, 9, 10) for y in (5, 6, 7)])
        self.play(battle, cast)
        self.assertEqual(witness.current_hp, 7.5)
        (field,) = (effect for effect in battle.field_effects if isinstance(effect, ArrowRainField))
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), killer)
        attack = dict(type='attack', unit_id=killer.unit_id, target_unit_id=actor.unit_id)
        self.play(battle, attack)
        self.assertNotIn(actor.unit_id, battle.units)
        self.assertIsNone(battle.winner)
        self.assertNotIn(field, battle.field_effects)
        self.play(battle, {'type': 'end_turn'})
        self.assertEqual(witness.current_hp, 7.5)
        atomic_json(Path('outcome.json'), dict(cast=cast, finishing_attack=attack,
                    witness_hp_after_enemy_turn=witness.current_hp, field_remaining=field in battle.field_effects,
                    winner=battle.winner))
