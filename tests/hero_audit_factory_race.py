"""Cross R380's permanent race change with R222's real postmortem repair decision."""
from pathlib import Path

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class Race(Factory):
    def changed_before_death(self):
        observations = []
        for code, expected in (('bard', True), ('excel_r221', False)):
            battle = core.Battle(width=12, height=10)
            penitent, target, factory = create_hero('excel_r380', 1), create_hero(code, 1), create_hero('excel_r222', 2)
            for unit, x in ((penitent, 2), (target, 3), (factory, 5)):
                battle.add_unit(unit, core.Position(x, 3))
            battle.configure_turn_order([penitent.unit_id, factory.unit_id, target.unit_id])
            battle.start_battle()
            original = target.race
            new = penitent.race if original == '机甲' else '机甲'
            self.assertNotEqual(original, new)
            battle.perform_action(dict(type='skill', unit_id=penitent.unit_id, skill_code='moon_dark_side',
                                       target_unit_id=target.unit_id, option_code=new))
            self.settle(battle)
            self.assertEqual(target.race, new)
            battle.resolve_damage(core.DamageContext(source=None, target=target, attack_power=0, raw_damage=99,
                                  is_skill=False, from_field_effect=True, action_name='改种族后实际破坏'))
            self.assertFalse(target.alive)
            battle.perform_action(dict(type='end_turn', unit_id=penitent.unit_id))
            self.assertIs(battle.current_turn_unit(), factory)
            repair = factory.get_skill('electronic_repair')
            location = core.Position(4, 3)
            action = dict(type='skill', unit_id=factory.unit_id, skill_code=repair.code,
                          revive_unit_id=target.unit_id, **location.to_dict())
            offered = target in repair.destroyed_candidates(battle)
            self.assertEqual(offered, expected)
            if offered:
                battle.perform_action(action)
                self.settle(battle)
                self.assertIs(battle.get_unit(target.unit_id), target)
            else:
                with self.assertRaises(core.ActionError):
                    battle.perform_action(action)
                self.assertNotIn(target.unit_id, battle.units)
            observations.append(dict(hero=code, original=original, at_death=new, offered=offered, revived=target.alive))
        atomic_json(Path('race.json'), observations)
        self.assertEqual([o['revived'] for o in observations], [True, False])
