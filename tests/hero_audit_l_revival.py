"""SEM-R151-01 with a formal gold hit, destruction, repair, and healing."""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.special_battle import apply_bp_special_modes
from wujiang.tools.ai_stress import atomic_json


class LRevival(GreatGodChoices):
    def repair_is_new_life_not_healing(self):
        def exercise(no_recovery):
            actor, target, factory, healer = (create_hero(code, side) for code, side in (
                ('excel_r151', 1), ('excel_r221', 2), ('excel_r222', 2), ('bard', 2)))
            battle = core.Battle(width=9, height=9)
            for unit, x, y in ((actor, 4, 4), (target, 5, 4), (factory, 7, 4), (healer, 6, 5)):
                battle.add_unit(unit, core.Position(x, y))
            battle.configure_turn_order([unit.unit_id for unit in (actor, factory, healer, target)])
            battle.start_battle()
            actor.base_stats.attack = 4
            target.max_health = target.current_hp = 12
            target.base_stats.defense = 2
            target.base_stats.mana = 3
            target.current_mana = 0
            self.assertEqual(target.max_mana(), 3)
            healer.current_mana = 2
            if no_recovery:
                apply_bp_special_modes(battle, ('no_recovery',))

            def play(**action):
                battle.perform_action(action)
                self.settle(battle)

            play(type='skill', unit_id=actor.unit_id, target_unit_id=target.unit_id, skill_code='cursed_gold_spear')
            self.assertEqual((target.current_hp, target.cannot_heal, target.has_status('金枪禁疗')), (11, True, True))
            target.current_hp = 0.125
            attack = dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)
            play(**attack)
            self.assertNotIn(target.unit_id, battle.units)
            self.assertIn(target, battle.destroyed_units)
            lock_on_body = (target.has_status('金枪禁疗'), target.cannot_heal)
            self.advance(battle, factory)
            play(type='skill', unit_id=factory.unit_id, skill_code='electronic_repair',
                 revive_unit_id=target.unit_id, x=6, y=4)
            self.assertIs(battle.get_unit(target.unit_id), target)
            self.assertTrue(target.alive)
            entry = (target.current_hp, target.current_mana, target.has_status('金枪禁疗'), target.cannot_heal)
            after_hit = after_heal = heals_used = None
            if target.current_hp > 1:
                self.advance(battle, actor)
                play(type='move', unit_id=actor.unit_id, x=5, y=4)
                play(**attack)
                after_hit = target.current_hp
                self.advance(battle, healer)
                play(type='skill', unit_id=healer.unit_id, target_unit_id=target.unit_id, skill_code='heal')
                after_heal = target.current_hp
                heals_used = healer.get_skill('heal').uses_this_battle
            return dict(lock_on_body=lock_on_body, entry=entry, expected_mana=target.max_mana(),
                        after_hit=after_hit, after_heal=after_heal, heals_used=heals_used)

        regular, prohibited = exercise(False), exercise(True)
        atomic_json(Path('outcome.json'), dict(regular=regular, no_recovery=prohibited))
        for result in (regular, prohibited):
            self.assertEqual(result['lock_on_body'], (False, False))
            self.assertEqual(result['entry'], (12, result['expected_mana'], False, False))
            self.assertEqual((result['after_hit'], result['heals_used']), (11, 1))
        self.assertEqual(regular['after_heal'], 11.25)
        self.assertEqual(prohibited['after_heal'], 11)
