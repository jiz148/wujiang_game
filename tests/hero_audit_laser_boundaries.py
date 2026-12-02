"""Check standard AI restraint and defenses on actual laser-dragon lines."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LaserDragonBoundaries(GoldHornAudit):
    def does_not_fire_only_at_allies(self):
        dragon = create_hero('excel_r224', 1)
        friend = create_hero('elite_soldier', 1)
        enemy = create_hero('elite_soldier', 2)
        battle = self.make_board([(dragon, 5, 4), (friend, 5, 5), (enemy, 14, 8)], (dragon, enemy))
        friend.current_hp = friend.max_health = 12
        friend.base_stats.attack = 5
        friend.base_stats.defense = 4
        self.save_board(battle, dragon, '两种免费线技都可以伤友，当前没有敌方受体')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        codes = ('machine_gun', 'electronic_laser')
        manual_hp = {}
        for code in codes:
            board = CatChoiceAudit.restore(raw)
            actor, ally = board.get_unit(dragon.unit_id), board.get_unit(friend.unit_id)
            width = 3 if code == 'machine_gun' else 7
            payload = dict(type='skill', unit_id=actor.unit_id, skill_code=code,
                           cells=[core.Position(5, y).to_dict() for y in range(5, 5 + width)])
            board.perform_action(payload)
            self.settle(board)
            self.assertEqual(ally.current_hp, 11.5)
            manual_hp[code] = ally.current_hp
        choice, _ = ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
        self.assertNotIn(choice.get('skill_code'), codes)
        battle.perform_action(choice)
        self.settle(battle)
        self.assertEqual(friend.current_hp, 12)
        atomic_json(Path('outcome.json'), dict(manual_hp=manual_hp, standard_choice=choice, standard_hp=friend.current_hp))

    def defensive_and_field_boundaries(self):
        dragon = create_hero('excel_r224', 1)
        shielded, immune, neutral = (create_hero('elite_soldier', 2) for _ in range(3))
        battle = self.make_board([(dragon, 5, 5), (shielded, 6, 5), (immune, 7, 5), (neutral, 8, 5)],
                                 (dragon, shielded, immune, neutral))
        for enemy in (shielded, immune, neutral):
            enemy.current_hp = enemy.max_health = 12
            enemy.base_stats.attack = 3
            enemy.base_stats.defense = 4
        shielded.shields = immune.shields = 1
        immune.magic_immunity = True
        results = {}
        for code, length in (('machine_gun', 3), ('electronic_laser', 7)):
            shielded.shields = 1
            neutral.current_hp = 12
            request = dict(type='skill', unit_id=dragon.unit_id, skill_code=code,
                           cells=[core.Position(x, 5).to_dict() for x in range(6, 6 + length)])
            battle.perform_action(request)
            self.settle(battle)
            self.assertEqual((shielded.current_hp, shielded.total_shields()), (12, 0))
            self.assertEqual((immune.current_hp, immune.total_shields()), (12, 1))
            self.assertEqual(neutral.current_hp, 11)
            results[code] = [shielded.current_hp, shielded.total_shields(), immune.current_hp,
                             immune.total_shields(), neutral.current_hp]
        battle.resolve_damage(core.DamageContext(source=dragon, target=neutral, raw_damage=0.25,
                                                attack_power=0, action_name='场地伤害对照',
                                                is_skill=True, from_field_effect=True))
        self.assertEqual(neutral.current_hp, 10.75)
        atomic_json(Path('outcome.json'), dict(lines=results, field_damage_hp=neutral.current_hp))
