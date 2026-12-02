"""R187's actual favorable and adverse standard-AI weather opportunities."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class PandemoniumChoiceAudit(MirrorCommonAudit):
    weather = '万魔殿'
    code = 'pandemonium'

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def standard_action(self, battle, owner):
        rng = random.getstate(), battle.chess_rng.getstate()
        action, _ = ai.choose_turn_bundle_action(battle, battle.current_turn_bundle_units(), 'standard')
        self.assertEqual((random.getstate(), battle.chess_rng.getstate()), rng)
        self.assertFalse(battle.has_weather(self.weather))
        self.assertEqual(owner.get_skill(self.code).uses_this_battle, 0)
        return action

    def cast_and_check(self, battle, owner, action):
        self.play(battle, action)
        fields = [field for field in battle.field_effects
                  if getattr(field, 'weather_name', None) == self.weather]
        self.assertEqual(len(fields), 1)
        field = fields[0]
        self.assertEqual((field.global_weather, field.weather_owner_player_ids, field.duration),
                         (True, {owner.player_id}, None))
        self.assertEqual((owner.stat('attack'), owner.stat('speed'), owner.current_mana,
                          owner.get_skill(self.code).uses_this_battle), (4, 6, 0, 1))
        with self.assertRaises(core.ActionError):
            battle.perform_action(action)

    def standard_casts_to_reach_a_real_lethal_attack(self):
        actor, target, next_target = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 3, 5), (target, 9, 5), (next_target, 10, 5)], (actor, target, next_target))
        actor.current_mana = target.current_mana = next_target.current_mana = 0
        target.current_hp, target.base_stats.defense = 0.75, 3
        next_target.max_health = next_target.current_hp = 2
        next_target.base_stats.defense = 3
        landing = core.Position(8, 5)
        move = dict(type='move', unit_id=actor.unit_id, **landing.to_dict())
        incoming = self.attack(actor, target)
        cast = self.skill(actor, self.code)
        self.assertIs(board.current_turn_unit(), actor)
        self.assertEqual((actor.stat('attack'), actor.stat('speed'), actor.normal_move_distance()), (3, 3, 3))
        self.assertFalse(board.attack_target_allowed(actor, target)[0])
        self.save_board(board, actor, '30单位、零魔。没有天气，首领不能走到五步外；万魔殿后能实际走五步并击破低血敌方。')

        dry = self.restore()
        with self.assertRaises(core.ActionError):
            dry.perform_action(move)
        self.assertEqual((dry.get_unit(actor.unit_id).position, dry.get_unit(target.unit_id).current_hp),
                         (core.Position(3, 5), 0.75))

        def finish(world, action):
            leader, victim, witness = (world.get_unit(unit.unit_id) for unit in (actor, target, next_target))
            self.cast_and_check(world, leader, action)
            self.assertTrue(world.unit_in_weather(self.weather, victim))
            self.assertEqual(victim.stat('attack'), victim.base_stats.attack)
            self.play(world, move)
            self.assertEqual((leader.position, leader.normal_move_steps_used), (landing, 5))
            self.play(world, incoming)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual(witness.current_hp, 2)
            return dict(weather=world.has_weather(self.weather), move=move, attack=incoming,
                        destroyed=victim.unit_id, witness_hp=witness.current_hp, mana=leader.current_mana)

        manual = finish(board, cast)
        standard = self.restore()
        selected = self.standard_action(standard, standard.get_unit(actor.unit_id))
        result = dict(manual_cast=cast, manual_result=manual, standard_choice=selected)
        atomic_json(Path('outcome.json'), result)
        self.assertEqual({key: (selected or {}).get(key) for key in cast}, cast)
        result['standard_result'] = finish(standard, selected)
        self.assertEqual(result['standard_result'], manual)
        atomic_json(Path('outcome.json'), result)

    def standard_holds_when_the_enemy_demon_gains_a_lethal_attack(self):
        actor, enemy, target = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('excel_r132', 2), ('elite_soldier', 1)))
        board = self.make_board([(actor, 2, 1), (enemy, 14, 5), (target, 12, 5)], (actor, enemy, target))
        actor.current_mana = enemy.current_mana = target.current_mana = 0
        target.current_hp, target.base_stats.defense = 0.75, 3
        self.assertEqual((enemy.race, enemy.stat('attack'), target.current_hp), ('恶魔', 3, 0.75))
        self.assertGreater(board.distance_between_units(actor, enemy), 6 + actor.targeting_range())
        cast = self.skill(actor, self.code)
        incoming = self.attack(enemy, target)
        self.save_board(board, actor, '30单位、首领远离接战。敌方双子恶魔可正式普攻己方守3的0.75血单位，开万魔殿使同一击致命。')

        def enemy_attack(world):
            rival, victim = (world.get_unit(unit.unit_id) for unit in (enemy, target))
            if world.current_turn_unit() is not rival:
                self.advance(world, rival)
            self.assertTrue(world.attack_target_allowed(rival, victim)[0])
            power = rival.stat('attack')
            self.play(world, incoming)
            live = world.units.get(victim.unit_id)
            return dict(action=incoming, power=power, target_hp=live.current_hp if live is not None else 0,
                        destroyed=live is None)

        dry = enemy_attack(self.restore())
        self.assertEqual((dry['power'], dry['target_hp'], dry['destroyed']), (3, 0.25, False))
        self.cast_and_check(board, actor, cast)
        self.assertTrue(board.unit_in_weather(self.weather, enemy))
        self.assertEqual((enemy.stat('attack'), enemy.stat('speed')), (4, enemy.base_stats.speed))
        wet = enemy_attack(board)
        self.assertEqual((wet['power'], wet['target_hp'], wet['destroyed']), (4, 0, True))

        standard = self.restore()
        owner = standard.get_unit(actor.unit_id)
        selected = self.standard_action(standard, owner)
        result = dict(manual_cast=cast, enemy_without_weather=dry, enemy_with_weather=wet, standard_choice=selected)
        atomic_json(Path('outcome.json'), result)
        self.assertIsNotNone(selected)
        self.assertNotEqual(selected.get('skill_code'), self.code)
        self.play(standard, selected)
        self.assertFalse(standard.has_weather(self.weather))
        self.assertEqual(owner.get_skill(self.code).uses_this_battle, 0)
        result['standard_result'] = enemy_attack(standard)
        self.assertEqual(result['standard_result'], dry)
        atomic_json(Path('outcome.json'), result)
