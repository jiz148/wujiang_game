"""R169 summons, mounted-bundle upkeep and a standard-AI feeding line."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.sacred_magus_king import MagusBeast, MagusIceWall
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class SacredMagusBeastAudit(MirrorCommonAudit):
    @staticmethod
    def beasts(board, owner):
        return [unit for unit in board.player_units(owner.player_id)
                if isinstance(unit, MagusBeast) and unit.summoner_id == owner.unit_id]

    def summon(self, board, owner, cell):
        prior = {unit.unit_id for unit in self.beasts(board, owner)}
        self.play(board, self.skill(owner, 'magic_beast', **cell.to_dict()))
        (beast,) = [unit for unit in self.beasts(board, owner) if unit.unit_id not in prior]
        self.assertEqual((beast.position, beast.summoner_id, beast.player_id),
                         (cell, owner.unit_id, owner.player_id))
        return beast

    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    def owner_ice_accepts_a_real_summon_but_foreign_ice_does_not(self):
        actor = create_hero('excel_r169', 1)
        enemy = create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 6, 5)], (actor, enemy))
        own, foreign, occupied = core.Position(5, 4), core.Position(4, 5), core.Position(6, 5)
        board.add_field_effect(MagusIceWall(enemy.unit_id, [foreign]), source=enemy)
        wall = self.skill(actor, 'ice_wall_summon', cells=[dict(x=5, y=y) for y in range(4, -1, -1)])
        board.perform_action(wall)
        self.assertEqual(board.pending_damage_choice['kind'], 'optional_placement')
        board.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='decline'))
        self.settle(board)
        terrain = next(effect for effect in board.field_effects if isinstance(effect, MagusIceWall)
                       and effect.owner_id == actor.unit_id)
        self.assertIn(own, terrain.cells)
        skill = actor.get_skill('magic_beast')
        targets = {(cell['x'], cell['y']) for cell in skill.preview(board, actor)['cells']}
        self.assertIn((own.x, own.y), targets)
        for cell in (foreign, occupied, actor.position, core.Position(5, 2)):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(actor, 'magic_beast', **cell.to_dict()))
        self.assertEqual((skill.uses_this_battle, actor.current_mana), (0, actor.stat('mana')))
        beast = self.summon(board, actor, own)
        self.assertEqual((skill.uses_this_battle, actor.current_mana), (1, actor.stat('mana')))
        atomic_json(Path('outcome.json'), dict(own=own.to_dict(), foreign=foreign.to_dict(),
                    occupied=occupied.to_dict(), landing=beast.position.to_dict(), mana=actor.current_mana))

    def two_owner_turns_reset_free_use_without_waiving_paid_casts(self):
        actor, enemy = create_hero('excel_r169', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 9, 5)], (actor, enemy))
        actor.current_mana = 1.5
        skill = actor.get_skill('magic_beast')
        self.assertIsNone(board.mounted_unit_for(actor))
        self.assertFalse(self.beasts(board, actor))
        self.assertEqual(set(actor.skill_map()), {'magic_shield', 'magic_beast', 'sacred_blink', 'magic_attraction',
                                                 'ice_wall_summon', 'dimension_burst', 'astrasa_mage_wall'})
        first = self.summon(board, actor, core.Position(6, 5))
        self.assertEqual(actor.current_mana, 1.5)
        self.assertEqual(tuple(first.stat(key) for key in ('attack', 'defense', 'speed', 'attack_range')),
                         (4, 4, 4, 2))
        self.assertFalse(first.skill_map())
        self.summon(board, actor, core.Position(4, 5))
        self.assertEqual((actor.current_mana, skill.uses_this_battle), (0, 2))
        self.advance(board, actor)
        self.assertEqual((skill.mana_cost_for_payload(board, actor), actor.current_mana), (1.5, 0))
        free_later = core.Position(5, 4)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(actor, 'magic_beast', **free_later.to_dict()))
        self.assertEqual(skill.uses_this_battle, 2)
        self.advance(board, actor)
        self.summon(board, actor, free_later)
        self.assertEqual((actor.current_mana, skill.uses_this_battle), (0, 3))
        atomic_json(Path('outcome.json'), dict(first_mana=1.5, after_paid=0, second_round='rejected',
                    third_round='free', uses=3, stats=[4, 4, 4, 2]))

    def entry_turn_beast_can_attack_and_standard_places_it_to_feed_mana(self):
        actor, enemy = create_hero('excel_r169', 1), create_hero('bard', 2)
        blockers = [create_hero('elite_soldier', 1) for _ in range(2)]
        board = self.make_board([(actor, 5, 5), (enemy, 8, 6), (blockers[0], 6, 4), (blockers[1], 6, 5)],
                                (actor, enemy))
        actor.current_mana, enemy.current_mana = 6, 2
        enemy.magic_immunity = True
        best, weak = core.Position(6, 6), core.Position(4, 4)
        self.save_board(board, actor, '敌法师在非直线位置且有魔免，向前召兽可当回合普攻吸魔', target=enemy.unit_id)

        alternate = self.restore()
        alternate_source, alternate_enemy = alternate.get_unit(actor.unit_id), alternate.get_unit(enemy.unit_id)
        alternate_beast = self.summon(alternate, alternate_source, weak)
        with self.assertRaises(core.ActionError):
            alternate.perform_action(self.attack(alternate_beast, alternate_enemy))
        self.assertEqual((alternate_source.current_mana, alternate_enemy.current_mana), (6, 2))

        def feed(world, source, target, beast, action):
            self.assertIs(world.current_turn_unit(), source)
            self.assertTrue(beast.can_take_turn_actions(world))
            health = target.current_hp
            self.play(world, action)
            self.assertLess(target.current_hp, health)
            self.assertEqual((source.current_mana, target.current_mana, beast.current_mana, beast.attacks_used),
                             (7, 1, 0, 1))
            return dict(landing=beast.position.to_dict(), received=7, victim_mana=1, beast_attacks=1)

        manual_beast = self.summon(board, actor, best)
        manual = feed(board, actor, enemy, manual_beast, self.attack(manual_beast, enemy))
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, summon=chosen))
        self.assertEqual((chosen.get('skill_code'), chosen.get('x'), chosen.get('y')),
                         ('magic_beast', best.x, best.y))
        self.play(standard, chosen)
        source, target = standard.get_unit(actor.unit_id), standard.get_unit(enemy.unit_id)
        (beast,) = self.beasts(standard, source)
        chosen_attack, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, summon=chosen, standard_attack=chosen_attack))
        self.assertEqual((chosen_attack.get('type'), chosen_attack.get('unit_id'), chosen_attack.get('target_unit_id')),
                         ('attack', beast.unit_id, target.unit_id))
        result = feed(standard, source, target, beast, chosen_attack)
        self.assertEqual(result, manual)
        atomic_json(Path('outcome.json'), dict(manual=manual, summon=chosen, standard_attack=chosen_attack,
                    standard_result=result))

    def only_owner_start_prunes_a_mounted_choice_and_owner_death_removes_it(self):
        actor, outsider, other, enemy = (create_hero(code, side) for code, side in (
            ('excel_r169', 1), ('elite_soldier', 1), ('excel_r169', 1), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (outsider, 3, 5), (other, 9, 7), (enemy, 7, 5)],
                                (actor, outsider, other, enemy))
        padding = [unit for unit in board.all_units() if unit.position.y >= 12]
        for unit in padding[:3]:
            board.remove_unit(unit)
        mounted = self.summon(board, actor, core.Position(6, 5))
        reserve = self.summon(board, actor, core.Position(4, 4))
        self.play(board, dict(type='move', unit_id=actor.unit_id, **mounted.position.to_dict()))
        self.assertIs(board.mounted_unit_for(actor), mounted)

        board.perform_action({'type': 'end_turn'})
        self.assertIsNone(board.pending_damage_choice)
        self.assertIs(board.current_turn_unit(), outsider)
        with self.assertRaises(core.ActionError):
            board.perform_action(dict(type='move', unit_id=outsider.unit_id, **reserve.position.to_dict()))
        self.assertIsNone(board.mounted_unit_for(outsider))
        self.assertCountEqual(self.beasts(board, actor), (mounted, reserve))

        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), other)
        foreign = self.summon(board, other, core.Position(9, 8))
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), enemy)
        self.assertCountEqual(self.beasts(board, actor), (mounted, reserve))
        board.perform_action({'type': 'end_turn'})
        prompt = board.pending_damage_choice
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_unit_selection', actor.unit_id))
        self.assertCountEqual(prompt['options'], [mounted.unit_id, reserve.unit_id])

        manual = snapshots.loads(snapshots.dumps(board))
        manual.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=reserve.unit_id))
        self.settle(manual)
        self.assertNotIn(mounted.unit_id, manual.units)
        self.assertIn(reserve.unit_id, manual.units)
        self.assertIsNone(manual.mounted_unit_for(manual.get_unit(actor.unit_id)))

        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_damage_choice_action(board)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual(chosen['target_unit_id'], mounted.unit_id)
        self.play(board, chosen)
        self.assertIs(board.mounted_unit_for(actor), mounted)
        self.assertNotIn(reserve.unit_id, board.units)
        self.assertIs(board.get_unit(foreign.unit_id), foreign)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=2, choice=chosen, verified_components=['MagusBeastUpkeep'],
                    samples_wall_cpu_ms=[elapsed], selection='本人轮初强制保留已乘骑的同源兽'))

        self.play(board, dict(type='move', unit_id=actor.unit_id, x=6, y=6))
        self.assertIsNone(board.mounted_unit_for(actor))
        actor.current_hp = 0.25
        self.advance(board, enemy)
        self.play(board, self.attack(enemy, actor))
        self.assertNotIn(actor.unit_id, board.units)
        self.assertNotIn(mounted.unit_id, board.units)
        self.assertIs(board.get_unit(foreign.unit_id), foreign)
        atomic_json(Path('outcome.json'), dict(keeper=chosen, reserve_removed=reserve.unit_id,
                    foreign_preserved=foreign.unit_id, owner_removed=actor.unit_id, owned_removed=mounted.unit_id))
