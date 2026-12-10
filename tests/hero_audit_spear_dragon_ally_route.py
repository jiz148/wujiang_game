"""R204 equally effective first steps differ only in lethal friendly fire."""

import random

from hero_audit_spear_dragon_choices import SpearDragonChoices, create_hero
from wujiang.tactical.rooms import ai


class SpearDragonAllyRoute(SpearDragonChoices):
    def standard_rush_takes_equal_two_kills_without_a_real_friendly_death(self):
        owner = create_hero('excel_r204', 1)
        ally = create_hero('bard', 1)
        inner, outer, reserve = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 5, 5), (inner, 6, 5), (outer, 7, 5), (ally, 7, 6), (reserve, 12, 5)]
        board = self.board(pieces, (owner, inner, outer, reserve, ally))
        owner.current_mana = 0
        inner.physical_immunity = True
        for unit in (inner, outer, ally, reserve):
            unit.current_mana = 0
            unit.base_stats.defense = 4
        for unit in (inner, outer, ally):
            unit.current_hp = 0.25
        action = self.skill(owner, 'drdush')
        self.save_board(board, owner, '真实骰点1，向右上和右下都能实际击破两敌，只有右下会同时击破残血友军。')

        ordinary = self.restore()
        self.play(ordinary, self.strike(owner, inner))
        self.assertEqual(ordinary.get_unit(inner.unit_id).current_hp, 0.25)
        self.assertEqual(ordinary.get_unit(outer.unit_id).current_hp, 0.25)

        def controls(world, steps):
            route = self.rush_path(world, action, face=1, manual=steps)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (inner, outer)))
            remaining = world.units.get(ally.unit_id)
            return dict(route=route, defeated=[inner.unit_id, outer.unit_id], ally_hp=None if remaining is None else remaining.current_hp)

        safe = controls(board, ['6,4'])
        dangerous = controls(self.restore(), ['6,6'])
        self.assertEqual((safe['ally_hp'], dangerous['ally_hp']), (0.25, None))

        trial = self.restore()
        chosen = self.choose(trial)
        record = dict(manual_safe=safe, manual_harm=dangerous, standard_opening=chosen)
        self.evidence(**record)
        self.assertEqual((chosen.get('type'), chosen.get('skill_code'), chosen.get('unit_id')),
                         ('skill', 'drdush', owner.unit_id))
        seed = next(value for value in range(64) if random.Random(value).randint(1, 6) == 1)
        random.seed(seed)
        trial.perform_action(chosen)
        prompt = trial.pending_damage_choice
        self.assertEqual(prompt['action_name'], 'DRDUSH第1/1步')
        source = trial.get_unit(owner.unit_id)
        skill = source.get_skill('drdush')
        scores = {choice: skill.ai_optional_choice_score(trial, source, prompt, choice)
                  for choice in ('6,4', '6,6')}
        selected = ai.choose_damage_choice_action(trial)
        record.update(standard_step=selected, signed_choice_scores=scores)
        self.evidence(**record)
        trial.perform_action(selected)
        self.settle(trial)
        self.assertTrue(all(unit.unit_id not in trial.units for unit in (inner, outer)))
        self.assertGreater(scores['6,4'], scores['6,6'])
        self.assertIn(ally.unit_id, trial.units)
        self.assertEqual(trial.get_unit(ally.unit_id).current_hp, 0.25)
        self.assertEqual(trial.get_unit(reserve.unit_id).current_hp, reserve.current_hp)
        self.evidence(**record, standard_ally_hp=trial.get_unit(ally.unit_id).current_hp)
