"""Separate ordinary attacks from the transformed directional skill."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class GreatGodControls(GreatGodChoices):
    def normal_attack_does_not_gain_area(self):
        battle, god, (target, bystander) = self.active_board([(6, 5), (6, 6)], blocked=True)
        target.max_health = target.current_hp = bystander.max_health = bystander.current_hp = 12
        battle.perform_action(dict(type='attack', unit_id=god.unit_id, target_unit_id=target.unit_id))
        self.settle(battle)
        self.assertLess(target.current_hp, 12)
        self.assertEqual(bystander.current_hp, 12)
        self.assertEqual(god.attacks_used, 1)

    def front_holds_near_allies(self):
        god = create_hero('excel_r147', 1)
        allies = [create_hero('excel_r031', 1) for _ in range(2)]
        enemy = create_hero('elite_soldier', 2)
        battle = self.make_board([(god, 5, 5), (allies[0], 7, 5), (allies[1], 7, 6),
                                  (enemy, 11, 5)], (god, enemy))
        self.form(battle, god)
        for ally in allies:
            ally.max_health = ally.current_hp = 12
        front = god.get_skill('god_front')
        cells = next(cells for cells in front.patterns(battle, god) if allies[0].position in cells)
        self.save_board(battle, god, '神化前击各方向无敌方受体，东边两名友军')
        control = dict(type='skill', unit_id=god.unit_id, skill_code=front.code,
                       cells=[cell.to_dict() for cell in cells])
        battle.perform_action(control)
        self.settle(battle)
        self.assertTrue(all(ally.current_hp < 12 for ally in allies))
        manual_hp = [ally.current_hp for ally in allies]
        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        choice, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        self.assertNotEqual(choice.get('skill_code'), front.code)
        restored.perform_action(choice)
        self.settle(restored)
        actual_hp = [restored.get_unit(ally.unit_id).current_hp for ally in allies]
        self.assertEqual(actual_hp, [12, 12])
        atomic_json(Path('outcome.json'), dict(manual=control, manual_hp=manual_hp,
                                              standard_choice=choice, standard_hp=actual_hp))
