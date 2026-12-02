"""R185 carrier and three signed dry-to-sea summon opportunities."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class OrcaSummonAudit(MirrorCommonAudit):
    craft_stats = {
        'orca_shell': (2, 5, 3, 1),
        'orca_water_fish': (3, 4, 4, 3),
        'orca_mk2': (4, 4, 4, 4),
    }
    stat_names = ('attack', 'defense', 'speed', 'attack_range')

    def cast_at(self, actor, code, cell):
        return self.skill(actor, code, **cell.to_dict())

    def craft(self, battle, actor, code):
        return [unit for unit in battle.all_units()
                if unit.hero_code == code and unit.summoner_id == actor.unit_id and unit.alive]

    def placement_opportunity(self, code):
        ship, mage, enemy, blocker = (create_hero(kind, side) for kind, side in (
            ('excel_r185', 1), ('excel_r272', 1), ('bard', 2), ('bard', 1)))
        random.seed(self.audit_spec['seed'])
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(self.audit_spec['seed'])
        battle.blocked_cells.add((8, 4))
        for unit, x, y in ((ship, 5, 5), (mage, 10, 3), (enemy, 9, 6), (blocker, 6, 4)):
            battle.add_unit(unit, core.Position(x, y))
        for i in range(24):
            battle.add_unit(create_hero('bard', 1), core.Position(1 + i % 13, 12 + i // 13))
        battle.configure_turn_order([mage.unit_id, ship.unit_id, enemy.unit_id])
        battle.start_battle()
        enemy.current_mana = 0
        wet_cells = [core.Position(x, y) for x in range(7, 12) for y in range(3, 8)]
        self.play(battle, self.skill(mage, 'water_home', cells=[cell.to_dict() for cell in wet_cells]))
        self.advance(battle, ship)
        dry_body = {core.Position(x, y) for x in (5, 6) for y in (5, 6, 7)}
        self.assertEqual(set(battle.unit_cells(ship)), dry_body)
        self.assertTrue(battle.has_weather('大海'))
        self.assertFalse(battle.unit_in_weather('大海', ship))
        self.assertEqual(tuple(ship.stat(key) for key in self.stat_names), (2, 6, 3, 1))
        self.assertEqual((ship.footprint_width, ship.footprint_height, ship.current_mana), (2, 3, 0))
        reserves = {}
        for other, y in zip((kind for kind in self.craft_stats if kind != code), (4, 6)):
            cell = core.Position(4, y)
            self.play(battle, self.cast_at(ship, other, cell))
            children = self.craft(battle, ship, other)
            self.assertEqual([craft.position for craft in children], [cell])
            self.assertEqual(ship.get_skill(other).uses_this_turn, 1)
            reserves[other] = children[0].unit_id
        shallow = core.Position(6, 5)
        impossible_hull_anchor = core.Position(7, 4)
        self.assertFalse(battle.is_occupied(impossible_hull_anchor))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=ship.unit_id, **impossible_hull_anchor.to_dict()))
        self.assertEqual((ship.position, ship.normal_move_actions_used), (core.Position(5, 5), 0))
        self.play(battle, dict(type='move', unit_id=ship.unit_id, **shallow.to_dict()))
        self.assertEqual(set(battle.unit_cells(ship)),
                         {core.Position(x, y) for x in (6, 7) for y in (5, 6, 7)})
        self.assertEqual({cell for cell in battle.unit_cells(ship) if battle.cell_has_weather('大海', cell)},
                         {core.Position(7, y) for y in (5, 6, 7)})
        self.assertFalse(battle.cell_has_weather('大海', ship.position))
        self.assertTrue(battle.unit_in_weather('大海', ship))
        self.assertEqual((ship.stat('speed'), ship.normal_move_actions_used), (4, 1))
        self.assertFalse(ship.get_skill('orca_mk2_plus').can_use(battle, ship)[0])
        return battle, ship, enemy, reserves

    def settle_double(self, battle, actor_id, enemy_id, code, cast, *, standard, observed):
        ship, enemy = battle.get_unit(actor_id), battle.get_unit(enemy_id)
        skill = ship.get_skill(code)
        self.assertEqual((cast.get('type'), cast.get('unit_id'), cast.get('skill_code')), ('skill', actor_id, code))
        first = core.Position(cast['x'], cast['y'])
        available = set(skill.destinations(battle, ship))
        self.assertIn(first, available)
        self.assertEqual(battle.unit_distance_to_cell(enemy, first), 1)
        self.assertEqual((ship.current_mana, skill.uses_this_turn), (0, 0))
        battle.perform_action(cast)
        while battle.pending_chain is not None and battle.pending_damage_choice is None:
            battle.perform_action(dict(type='chain_skip'))
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['choice_context']['craft']),
                         ('required_placement', actor_id, code))
        self.assertCountEqual(prompt['options'], [f'{cell.x},{cell.y}' for cell in available - {first}])
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='damage_choice', unit_id=actor_id, target_unit_id='decline'))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='damage_choice', unit_id=actor_id, target_unit_id=f'{first.x},{first.y}'))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='damage_choice', unit_id=enemy_id, target_unit_id=prompt['options'][0]))
        choice = (ai.choose_damage_choice_action(battle) if standard else
                  dict(type='damage_choice', unit_id=actor_id, target_unit_id='8,7'))
        observed['second_choice'] = choice
        observed['second_options'] = prompt['options']
        self.assertEqual(choice['unit_id'], actor_id)
        self.assertIn(choice['target_unit_id'], prompt['options'])
        second = core.Position(*(int(value) for value in choice['target_unit_id'].split(',')))
        self.assertEqual(battle.unit_distance_to_cell(enemy, second), 1)
        self.play(battle, choice)
        spawned = self.craft(battle, ship, code)
        self.assertCountEqual([craft.position for craft in spawned], [first, second])
        for craft in spawned:
            self.assertEqual((craft.player_id, craft.summoner_id, craft.is_summon), (ship.player_id, actor_id, True))
            self.assertEqual(tuple(getattr(craft.base_stats, key) for key in self.stat_names), self.craft_stats[code])
            self.assertTrue(battle.unit_in_weather('大海', craft))
            self.assertEqual(craft.stat('speed'), self.craft_stats[code][2] + 1)
        self.assertEqual((ship.current_mana, skill.uses_this_turn, skill.uses_this_battle), (0, 1, 1))
        legal_other = next(cell for cell in available if cell not in (first, second))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.cast_at(ship, code, legal_other))
        self.assertEqual(len(self.craft(battle, ship, code)), 2)
        observed.update(landings=[first.to_dict(), second.to_dict()], uses=skill.uses_this_turn, mana=ship.current_mana)

    def compare_summon(self, code, *, refresh=False):
        battle, ship, enemy, reserves = self.placement_opportunity(code)
        skill = ship.get_skill(code)
        illegal_cells = [(7, 7), (6, 4), (8, 4), (9, 9), (-1, 6)]
        for x, y in illegal_cells:
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.cast_at(ship, code, core.Position(x, y)))
        self.assertEqual((ship.current_mana, skill.uses_this_turn, self.craft(battle, ship, code)), (0, 0, []))
        self.save_board(battle, ship, '两种其他舰载单位已经在干地各召一次；本舰移至仅船体前缘触海，敌将尚差一格。',
                        summon=code, enemy=enemy.unit_id, reserves=reserves, base_footprint=[2, 3])
        manual = self.cast_at(ship, code, core.Position(8, 6))
        evidence = dict(manual=dict(cast=manual), invalid_first_cells=illegal_cells, dry_reserves=reserves)
        try:
            self.settle_double(battle, ship.unit_id, enemy.unit_id, code, manual, standard=False,
                               observed=evidence['manual'])
            trial = self.restore()
            selected, _ = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')
            evidence['standard'] = dict(cast=selected)
            self.settle_double(trial, ship.unit_id, enemy.unit_id, code, selected, standard=True,
                               observed=evidence['standard'])
            for world in (battle, trial):
                self.assertEqual({kind: self.craft(world, world.get_unit(ship.unit_id), kind)[0].unit_id
                                  for kind in reserves}, reserves)
            if refresh:
                self.advance(battle, enemy)
                with self.assertRaises(core.ActionError):
                    battle.perform_action(self.cast_at(ship, code, core.Position(5, 8)))
                self.advance(battle, ship)
                self.play(battle, dict(type='move', unit_id=ship.unit_id, x=5, y=5))
                self.assertTrue(battle.has_weather('大海'))
                self.assertFalse(battle.unit_in_weather('大海', ship))
                self.assertEqual(ship.stat('speed'), 3)
                before = {craft.unit_id for craft in self.craft(battle, ship, code)}
                dry = self.cast_at(ship, code, core.Position(5, 8))
                self.play(battle, dry)
                newcomers = [craft for craft in self.craft(battle, ship, code) if craft.unit_id not in before]
                self.assertEqual([craft.position for craft in newcomers], [core.Position(5, 8)])
                self.assertEqual((skill.uses_this_battle, skill.uses_this_turn, ship.current_mana), (2, 1, 0))
                evidence.update(dry_recast=dry, dry_spawn_count=len(newcomers), sea_still_active=True)
        finally:
            atomic_json(Path('outcome.json'), evidence)

    def shell_summon_standard_doubles_and_refreshes(self):
        self.compare_summon('orca_shell', refresh=True)

    def water_fish_summon_standard_doubles(self):
        self.compare_summon('orca_water_fish')

    def mk2_summon_standard_doubles(self):
        self.compare_summon('orca_mk2')
