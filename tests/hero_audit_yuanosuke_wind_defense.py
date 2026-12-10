"""R214's actual attack-class contrast for ordinary arc and Wind."""
from pathlib import Path

from hero_audit_yuanosuke_wind import YuanosukeWindAudit
from wujiang.tactical.engine.core import Position, Trait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class WindDamageClassReceipt(Trait):
    def __init__(self):
        super().__init__('风魔伤害类别现场见证')
        self.damage = []

    def on_battle_damage(self, battle, context):
        if context.source is self.owner:
            self.damage.append(dict(target_id=context.target.unit_id, skill=context.is_skill,
                                    attack_power=context.attack_power, actual=context.actual_damage,
                                    tags=sorted(context.tags)))


class YuanosukeWindDefense(YuanosukeWindAudit):
    def compare_wind_and_ordinary_arc_against_true_physical_and_magic_immunity(self):
        results = {}
        for mode in ('ordinary', 'wind'):
            for immunity in ('magic', 'physical', 'shield'):
                target = create_hero('bard', 2)
                battle, actor = self.wind_board((target, 8, 4))
                target.magic_immunity = immunity == 'magic'
                target.physical_immunity = immunity == 'physical'
                if immunity == 'shield':
                    target.shields = 2
                witness = WindDamageClassReceipt().bind(actor)
                actor.traits.append(witness)
                if mode == 'ordinary':
                    self.play(battle, dict(type='move', unit_id=actor.unit_id, x=7, y=4))
                    action = dict(type='attack', unit_id=actor.unit_id, choice_code='right')
                else:
                    action = self.skill(actor, self.code, x=7, y=4)
                self.play(battle, action)
                self.assertEqual(actor.position, Position(7, 4))
                results[f'{mode}_{immunity}'] = dict(
                    hp=target.current_hp, shields=target.shields, attacks=actor.attacks_used,
                    damage=witness.damage,
                )
        atomic_json(Path('outcome.json'), dict(
            results=results,
            literal='「所有技能无视魔免」与「对1个方向攻击2次」的正式免疫类别对照。',
            ordinary_source='通用规则§3第107、109行及§9魔免/物免分流。',
        ))
        self.assertLess(results['ordinary_magic']['hp'], 8)
        self.assertEqual(results['ordinary_physical']['hp'], 8)
        self.assertEqual(results['ordinary_shield']['hp'], 8)
        self.assertEqual(results['ordinary_shield']['shields'], 1)
        self.assertEqual(results['wind_shield']['hp'], 8)
        self.assertEqual(results['wind_shield']['shields'], 0)
        self.assertLess(results['wind_magic']['hp'], 8)
        self.assertEqual(results['wind_physical']['hp'], 8)
        self.assertEqual(results['wind_physical']['damage'], [])
        self.assertEqual(len(results['wind_magic']['damage']), 2)
        self.assertTrue(all(not hit['skill'] for hit in results['wind_magic']['damage']))
