"""Formal R169 five-cell ice wall, terrain ownership, and standard-AI movement."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.sacred_magus_king import MagusBeast, MagusIceWall
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SacredMagusIceAudit(MirrorCommonAudit):
    @staticmethod
    def ice(actor, cells):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='ice_wall_summon',
                    cells=[cell.to_dict() for cell in cells])

    @staticmethod
    def walls(board):
        return [effect for effect in board.field_effects if isinstance(effect, MagusIceWall)]

    def declare_ice(self, board, action):
        board.perform_action(action)
        for _ in range(60):
            if board.pending_chain is None:
                return board.pending_damage_choice
            board.perform_action({'type': 'chain_skip'})
        self.fail('冰墙连锁未完成')

    @staticmethod
    def optional_ice_choice(board, choice):
        return dict(type='damage_choice', unit_id=board.pending_damage_choice['unit_id'],
                    target_unit_id=choice)

    def shape_damage_new_terrain_and_own_turn_reset(self):
        actor, casualty, guard, ally, outside = (create_hero(code, side) for code, side in (
            ('excel_r169', 1), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 1), ('elite_soldier', 2),
        ))
        south = [(create_hero('elite_soldier', 2), 0, y) for y in range(6, 11)]
        battle = self.make_board([(actor, 0, 5), (casualty, 1, 5), (guard, 3, 5),
                                 (ally, 4, 5), (outside, 3, 6), *south], (actor, outside))
        casualty.current_hp = 0.25
        guard.shields = 1
        for unit in (casualty, guard, ally, outside):
            unit.current_mana = 0
        ally.base_stats.defense = 4
        for unit, _, _ in south:
            unit.base_stats.defense = 4
            unit.current_mana = 0
        mana, old_ally, old_guard, old_outside = (actor.current_mana, ally.current_hp,
                                                guard.current_hp, outside.current_hp)
        right = [core.Position(x, 5) for x in range(1, 6)]
        up = [core.Position(0, y) for y in range(4, -1, -1)]
        skill = actor.get_skill('ice_wall_summon')
        patterns = {frozenset(cells) for cells in skill.patterns(battle, actor)}
        self.assertEqual(patterns, {frozenset(right), frozenset(up),
                                    frozenset(core.Position(0, y) for y in range(6, 11))})
        bad_lines = (right[:-1], right[:-1] + [core.Position(5, 6)],
                     [core.Position(x, 5 + x) for x in range(1, 6)])
        for cells in bad_lines:
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.ice(actor, cells))
        self.assertEqual((skill.uses_this_battle, actor.current_mana), (0, mana))

        prompt = self.declare_ice(battle, self.ice(actor, right))
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('optional_placement', actor.unit_id))
        self.assertEqual(set(prompt['options']), {'1,5', '2,5', '5,5'})
        self.play(battle, self.optional_ice_choice(battle, 'decline'))
        expected = frozenset(core.Position(x, 5) for x in (1, 2, 5))
        wall, = self.walls(battle)
        self.assertEqual((wall.owner_id, wall.cells, actor.position), (actor.unit_id, expected, core.Position(0, 5)))
        self.assertNotIn(casualty.unit_id, battle.units)
        self.assertEqual((guard.current_hp, guard.total_shields(), outside.current_hp), (old_guard, 0, old_outside))
        self.assertEqual(ally.current_hp, old_ally - battle.damage_rule.calculate_damage(4, 4))
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (mana, 1))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.ice(actor, up))

        self.advance(battle, actor)
        vertical = self.declare_ice(battle, self.ice(actor, up))
        self.assertIsNotNone(vertical)
        self.play(battle, self.optional_ice_choice(battle, 'decline'))
        self.assertEqual({wall.cells for wall in self.walls(battle)}, {expected, frozenset(up)})
        self.assertEqual((skill.uses_this_turn, skill.uses_this_battle, actor.current_mana), (1, 2, mana))
        self.advance(battle, actor)
        filled = [core.Position(x, y) for _, x, y in south]
        filled_hp = [unit.current_hp for unit, _, _ in south]
        self.assertIsNone(self.declare_ice(battle, self.ice(actor, filled)))
        self.assertEqual([hp - unit.current_hp for hp, (unit, _, _) in zip(filled_hp, south)],
                         [battle.damage_rule.calculate_damage(4, 4)] * 5)
        self.assertEqual({wall.cells for wall in self.walls(battle)}, {expected, frozenset(up)})
        self.assertEqual((skill.uses_this_turn, skill.uses_this_battle), (1, 3))
        atomic_json(Path('outcome.json'), dict(casualty=casualty.unit_id, guard_hp=guard.current_hp,
                    ally_hp=ally.current_hp, actor=actor.position.to_dict(), filled_no_prompt=True,
                    walls=[[cell.to_dict() for cell in field.affected_cells(battle)] for field in self.walls(battle)]))

    def owner_and_summon_cross_terrain_and_others_cannot(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r169', 1), ('elite_soldier', 1), ('elite_soldier', 2),
        ))
        owned, foreign = MagusBeast(1), MagusBeast(1)
        owned.summoner_id, foreign.summoner_id = actor.unit_id, ally.unit_id
        battle = self.make_board([(actor, 3, 5), (ally, 4, 4), (enemy, 6, 4),
                                 (owned, 7, 4), (foreign, 7, 6)], (actor, ally, enemy))
        cells = [core.Position(x, 5) for x in range(4, 9)]
        self.assertEqual(len(battle.all_units()), 30)
        wall_start, cpu_start = perf_counter(), process_time()
        prompt = self.declare_ice(battle, self.ice(actor, cells))
        self.assertIsNotNone(prompt)
        self.play(battle, self.optional_ice_choice(battle, 'decline'))
        self.play(battle, dict(type='move', unit_id=actor.unit_id, path=[cell.to_dict() for cell in cells[:2]]))
        wall_ms, cpu_ms = (perf_counter() - wall_start) * 1000, (process_time() - cpu_start) * 1000
        self.assertEqual(actor.position, cells[1])
        self.play(battle, dict(type='move', unit_id=owned.unit_id, path=[cell.to_dict() for cell in cells[-2:]]))
        self.assertEqual((owned.position, owned.summoner_id), (cells[-1], actor.unit_id))

        self.advance(battle, ally)
        for unit in (ally, foreign, enemy):
            if unit is enemy:
                self.advance(battle, enemy)
            start = unit.position
            through = [core.Position(start.x, 5), core.Position(start.x, 10 - start.y)]
            self.assertFalse(battle.units_at(through[0]))
            with self.assertRaisesRegex(core.ActionError, '地形'):
                battle.perform_action(dict(type='move', unit_id=unit.unit_id, path=[through[0].to_dict()]))
            with self.assertRaisesRegex(core.ActionError, '地形'):
                battle.perform_action(dict(type='move', unit_id=unit.unit_id,
                                           path=[cell.to_dict() for cell in through]))
            self.assertEqual(unit.position, start)
        self.assertEqual(self.walls(battle)[0].cells, frozenset(cells))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()), candidates=1,
                    action=self.ice(actor, cells), seed=self.audit_spec['seed'], before={'x': 3, 'y': 5},
                    after=actor.position.to_dict(), verified_components=['MagusIceWallPassTrait'],
                    selection='正式造冰后本人用正常行动穿行并停留', samples_wall_cpu_ms=[[wall_ms, cpu_ms]]))

    def standard_casts_and_carries_mount_into_the_ice_opening(self):
        actor, first, second, followup = (create_hero(code, side) for code, side in (
            ('excel_r169', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('bard', 2),
        ))
        beast = MagusBeast(1)
        beast.summoner_id = actor.unit_id
        battle = self.make_board([(actor, 4, 5), (beast, 5, 5), (first, 9, 5),
                                 (second, 10, 5), (followup, 10, 6)], (actor, followup))
        for victim in (first, second):
            victim.current_hp, victim.current_mana = 0.25, 0
        followup.current_mana = 0
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=5, y=5))
        self.assertIs(battle.mounted_unit_for(actor), beast)
        actor.current_mana = 2.5
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.get_skill('sacred_blink').uses_this_battle = 1
        beast.normal_move_actions_used = beast.normal_move_actions_per_turn()
        beast.attacks_used = beast.attack_actions_per_turn()
        cells = [core.Position(x, 5) for x in range(6, 11)]
        east = self.ice(actor, cells)
        west = self.ice(actor, [core.Position(x, 5) for x in range(4, -1, -1)])
        self.save_board(battle, actor, '30单位，已乘兽且常规移动及普攻额度耗尽，东冰墙能击破两敌并追击区外敌')

        def after_cast(board, action):
            prompt = self.declare_ice(board, action)
            self.assertIsNotNone(prompt)
            self.assertEqual(prompt['action_name'], '冰墙瞬移')
            return prompt

        def result(board):
            rider, mount = (board.get_unit(unit_id) for unit_id in (actor.unit_id, beast.unit_id))
            self.assertIs(board.mounted_unit_for(rider), mount)
            self.assertEqual(rider.position, mount.position)
            self.assertEqual(rider.current_mana, 2.5)
            self.assertEqual(rider.get_skill('ice_wall_summon').uses_this_battle, 1)
            return dict(landing=rider.position.to_dict(),
                        casualties=[unit.unit_id for unit in (first, second) if unit.unit_id not in board.units],
                        terrain=[cell.to_dict() for cell in self.walls(board)[0].affected_cells(board)])

        missed = self.restore()
        after_cast(missed, west)
        self.play(missed, self.optional_ice_choice(missed, 'decline'))
        self.assertEqual(result(missed)['casualties'], [])
        prompt = after_cast(battle, east)
        self.assertTrue({'9,5', '10,5'} <= set(prompt['options']))
        manual_choice = self.optional_ice_choice(battle, '10,5')
        self.play(battle, manual_choice)
        expected = result(battle)
        self.assertEqual(expected['landing'], dict(x=10, y=5))
        self.assertEqual(expected['casualties'], [first.unit_id, second.unit_id])
        self.assertEqual(expected['terrain'], east['cells'])

        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(manual=east, manual_choice=manual_choice, manual_result=expected, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen, east)
        after_cast(standard, chosen)
        choice = ai.choose_damage_choice_action(standard)
        record['standard_choice'] = choice
        atomic_json(Path('outcome.json'), record)
        self.assertIn(choice['target_unit_id'], ('9,5', '10,5'))
        self.play(standard, choice)
        actual = result(standard)
        record['standard_result'] = actual
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((actual['casualties'], actual['terrain']), (expected['casualties'], expected['terrain']))
        self.assertEqual(standard.get_unit(followup.unit_id).current_hp, followup.current_hp)
