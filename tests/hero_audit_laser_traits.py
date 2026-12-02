"""Check the laser dragon's actual entry alias, damage, and borrowed skill."""

import time
from pathlib import Path
from types import SimpleNamespace

from hero_audit_laser_attack import LaserAttackAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class LaserDragonTraits(LaserAttackAudit):
    def direct_attack_uses_live_attacks(self):
        dragon = create_hero('excel_r224', 1)
        victim = create_hero('elite_soldier', 2)
        battle = self.make_board([(dragon, 5, 5), (victim, 6, 5)], (dragon, victim))
        victim.current_hp = victim.max_health = 12
        victim.base_stats.defense = dragon.stat('attack')
        victim.base_stats.attack = dragon.stat('attack') - 1
        attack = dict(type='attack', unit_id=dragon.unit_id, target_unit_id=victim.unit_id)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(attack)
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        lower_hp = victim.current_hp
        self.assertEqual(lower_hp, 11)
        battle.perform_action({'type': 'end_turn'})
        self.advance(battle, dragon)
        victim.base_stats.attack = dragon.stat('attack')
        battle.perform_action(attack)
        self.settle(battle)
        self.assertEqual(victim.current_hp, 10.5)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            verified_components=['ElectronicLaserDamageBonusTrait'], samples_wall_cpu_ms=[sample],
            selection='正式普攻低攻敌将；推进本人轮后同攻同守反例', before=12,
            lower_attack_hp=lower_hp, equal_attack_hp=victim.current_hp, action=attack))

    def registry_entry_binds_rule_name(self):
        friend = create_hero('elite_soldier', 1)
        enemy = create_hero('elite_soldier', 2)
        battle = self.make_board([(friend, 5, 5), (enemy, 6, 5)], (friend, enemy))
        background = battle.unit_at(core.Position(1, 12))
        battle.remove_unit(background)
        position = core.Position(4, 5)
        wall, cpu = time.perf_counter(), time.process_time()
        dragon = create_hero('excel_r224', 1)
        battle.add_unit(dragon, position)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertIs(battle.unit_at(position), dragon)
        self.assertTrue(dragon.alive)
        self.assertIn('电子龙', dragon.rule_name_aliases)
        self.assertNotIn('电子龙', getattr(friend, 'rule_name_aliases', set()))
        self.assertEqual(dragon.name, '电子镭射龙')
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            verified_components=['ElectronicDragonNameTrait'], samples_wall_cpu_ms=[sample],
            selection='正式注册工厂创建并加入战场，自动绑定规则别名',
            display=dragon.name, aliases=sorted(dragon.rule_name_aliases), position=position.to_dict()))

    def team_pierce_choice(self):
        dragon = create_hero('excel_r224', 1)
        first, second, decoy = (create_hero('elite_soldier', 2) for _ in range(3))
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        battle = self.make_board([(dragon, 5, 5), (first, 6, 5), (second, 7, 5), (decoy, 4, 5),
                                 *((unit, 2 + index * 3, 9) for index, unit in enumerate(swords))],
                                 (dragon, first, second, decoy, *swords))
        self.settle(battle)
        for enemy in (first, second):
            enemy.current_hp = enemy.max_health = 16
        for ability in ('machine_gun', 'electronic_laser'):
            skill = dragon.get_skill(ability)
            cells = (next(line for line in skill.patterns(battle, dragon)
                          if all(cell.x == 5 and cell.y < 5 for cell in line))
                     if ability == 'machine_gun' else
                     next(line for line in skill.patterns(battle, dragon)
                          if all(cell.y == 5 and cell.x > 5 for cell in line)))
            cast = dict(type='skill', unit_id=dragon.unit_id, skill_code=ability,
                        cells=[cell.to_dict() for cell in cells])
            battle.perform_action(cast)
            self.settle(battle)
            self.assertEqual(skill.uses_this_turn, 1)
            with self.assertRaises(core.ActionError):
                battle.perform_action(cast)
        decoy.current_hp = decoy.max_health = 16
        battle.perform_action(dict(type='attack', unit_id=dragon.unit_id, target_unit_id=decoy.unit_id))
        self.settle(battle)
        self.assertEqual(dragon.attacks_used, 1)
        self.assertEqual(dragon.current_mana, 0)
        roster = [SimpleNamespace(code=unit.hero_code) for unit in swords]
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                for unit in swords}
        inactive, active = (
            next(entry for entry in synergy_counts(group, tags)
                 if (entry['category'], entry['name']) == ('role', '剑士'))
            for group in (roster[:2], roster))
        self.assertEqual((inactive['tier'], active['tier']), (0, 1))
        code = 'chess_synergy_pierce'
        self.assertNotIn(code, dragon.skill_map())
        self.assertNotEqual(dragon.role, '剑士')
        field = SynergyField({1: [active]})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        self.assertIn(code, dragon.skill_map())
        self.assertNotIn(code, first.skill_map())
        for enemy in (first, second):
            enemy.current_hp = 0.25
            enemy.base_stats.defense = 1
        control = dict(type='skill', unit_id=dragon.unit_id, skill_code=code,
                       cells=[first.position.to_dict(), second.position.to_dict()])

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            actor = board.get_unit(dragon.unit_id)
            self.assertNotIn(first.unit_id, board.units)
            self.assertNotIn(second.unit_id, board.units)
            self.assertEqual(actor.current_mana, 0)
            self.assertEqual(actor.get_skill(code).uses_this_turn, 1)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            board.perform_action({'type': 'end_turn'})
            self.advance(board, actor)
            self.assertTrue(actor.get_skill(code).can_use(board, actor, control)[0])
            for native_code in ('machine_gun', 'electronic_laser'):
                self.assertEqual(actor.get_skill(native_code).uses_this_turn, 0)
            return dict(defeated=[first.unit_id, second.unit_id], mana=actor.current_mana)

        self.compare(battle, dragon, '机枪、镭射及普攻均已用，标准AI可用剑士羁绊穿刺击破两敌', control, play)
