"""Formal Vine and dynamic team Pierce checks for 天地的光藓."""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.tree_moss import WorldTreeSummon
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts
from wujiang.tools.ai_stress import atomic_json


class TreeMossVineAudit(MirrorCommonAudit):
    def summon_tree(self, board, moss, option):
        roster = set(board.units)
        self.play(board, self.skill(moss, 'world_tree', option_code=option))
        tree, = (unit for unit in board.all_units() if isinstance(unit, WorldTreeSummon)
                 and unit.unit_id not in roster and unit.summoner_id == moss.unit_id)
        padding = next(unit for unit in reversed(list(board.all_units()))
                       if unit.position.y >= 12 and unit is not tree)
        board.remove_unit(padding)
        return tree

    def vine(self, tree, target):
        return self.skill(tree, 'tree_vine', target_unit_id=target.unit_id)

    def vine_reaches_the_true_straight_edge_and_resets_only_on_the_next_owner_turn(self):
        moss, friend, far, blocked, immune, outside, off_line = [
            create_hero(code, side) for code, side in (('excel_r170', 1), ('bard', 1),
                ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 2))]
        board = self.make_board([(moss, 1, 4), (friend, 3, 10), (far, 14, 5), (blocked, 12, 6),
                                 (immune, 4, 1), (outside, 15, 5), (off_line, 9, 2)], (moss, far))
        board.blocked_cells.add((8, 6))
        tree = self.summon_tree(board, moss, '2,4')
        for target in (far, blocked, immune, outside, off_line):
            target.current_mana = 0
        self.assertNotIn('tree_vine', moss.skill_map())
        with self.assertRaises(core.ActionError):
            board.perform_action(self.vine(tree, far))

        self.advance(board, moss)
        far.shields = 1
        self.assertEqual((board.distance_between_units(tree, far), board.distance_between_units(tree, outside)), (10, 11))
        vine = tree.get_skill('tree_vine')
        targets = vine.preview(board, tree)['target_unit_ids']
        self.assertIn(far.unit_id, targets)
        self.assertNotIn(outside.unit_id, targets)
        self.assertNotIn(off_line.unit_id, targets)
        for target in (outside, off_line):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.vine(tree, target))
        incoming = self.vine(tree, far)
        self.assertTrue(board.build_queued_action(incoming).payload['ignore_shield'])
        self.play(board, incoming)
        atomic_json(Path('outcome.json'), dict(far=far.position.to_dict(), shields=far.total_shields()))
        self.assertEqual((far.position, far.current_hp, far.total_shields()), (core.Position(5, 5), far.max_health, 0))
        self.assertEqual((tree.current_mana, vine.uses_this_turn), (0, 1))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.vine(tree, blocked))
        self.assertEqual(blocked.position, core.Position(12, 6))

        self.advance(board, moss)
        self.assertEqual(vine.uses_this_turn, 0)
        self.play(board, self.vine(tree, blocked))
        self.assertEqual(blocked.position, core.Position(9, 6))
        self.advance(board, moss)
        immune.magic_immunity = True
        immune.shields = 1
        self.play(board, self.vine(tree, immune))
        self.assertEqual((immune.position, immune.total_shields()), (core.Position(4, 1), 1))
        self.assertEqual(vine.uses_this_turn, 1)

        self.advance(board, moss)
        self.assertFalse(friend.magic_immunity)
        self.play(board, self.vine(tree, friend))
        self.assertEqual(board.distance_between_units(tree, friend), 1)
        self.assertEqual(friend.position.y, 7)
        self.assertTrue(friend.magic_immunity)
        atomic_json(Path('outcome.json'), dict(far=far.position.to_dict(), blocked=blocked.position.to_dict(),
                    immune=immune.position.to_dict(), ally=friend.position.to_dict(), ally_has_aura=True))

    def vine_standard_uses_the_open_route_instead_of_wasting_the_pull_on_an_obstacle(self):
        moss, blocked, open_target = [create_hero(code, side) for code, side in (
            ('excel_r170', 1), ('bard', 2), ('bard', 2))]
        opposing_reserves = [(create_hero('elite_soldier', 2), 15, y) for y in range(13)]
        friendly_reserves = [(create_hero('elite_soldier', 1), x, 13) for x in range(1, 14)]
        board = self.make_board([(moss, 1, 4), (blocked, 14, 5), (open_target, 3, 10),
                                 *opposing_reserves, *friendly_reserves], (moss, blocked))
        board.blocked_cells.update((13, y) for y in (4, 5, 6))
        tree = self.summon_tree(board, moss, '2,4')
        self.advance(board, moss)
        moss.current_mana = blocked.current_mana = open_target.current_mana = 0
        moss.cannot_move = moss.cannot_attack = True
        self.assertEqual({target.unit_id for target in tree.get_skill('tree_vine').targets(board, tree)
                          if target.player_id != tree.player_id}, {blocked.unit_id, open_target.unit_id})
        old_open = open_target.position
        self.save_board(board, tree, '世界树所属轮中有两条合法指定线，较远敌军前面三格俱被地形挡住，另一方向能拉到树旁')

        bad = self.restore()
        self.play(bad, self.vine(bad.get_unit(tree.unit_id), bad.get_unit(blocked.unit_id)))
        self.assertEqual(bad.get_unit(blocked.unit_id).position, core.Position(14, 5))
        self.assertEqual(bad.get_unit(open_target.unit_id).position, old_open)

        def pull_open(world, payload):
            caster = world.get_unit(tree.unit_id)
            target = world.get_unit(open_target.unit_id)
            self.play(world, payload)
            self.assertEqual(payload['target_unit_id'], target.unit_id)
            self.assertEqual(world.distance_between_units(caster, target), 1)
            self.assertEqual(target.position.y, 7)
            self.assertEqual((target.current_hp, caster.current_mana), (target.max_health, 0))
            return target.position.to_dict()

        manual = self.vine(tree, open_target)
        manual_position = pull_open(board, manual)
        standard = self.restore()
        picked, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, manual_position=manual_position,
                    obstructed_target=blocked.unit_id, standard=picked))
        self.assertEqual((picked.get('skill_code'), picked.get('unit_id')), ('tree_vine', tree.unit_id))
        auto_position = pull_open(standard, picked)
        atomic_json(Path('outcome.json'), dict(manual=manual, manual_position=manual_position,
                    obstructed_target=blocked.unit_id, standard=picked, standard_position=auto_position))

    def actual_swordsman_bond_grants_only_real_moss_one_free_pierce_for_two_kills(self):
        moss = create_hero('excel_r170', 1)
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        first, second, outside = [create_hero('bard', 2) for _ in range(3)]
        placements = [(moss, 5, 5), (first, 6, 5), (second, 7, 5), (outside, 8, 5)]
        placements.extend((unit, 2 + index * 3, 9) for index, unit in enumerate(swords))
        board = self.make_board(placements, (moss, outside))
        code = 'chess_synergy_pierce'
        roster = [SimpleNamespace(code=unit.hero_code) for unit in (moss, *swords)]
        tags = {unit.hero_code: dict(role=unit.role, race=unit.race, attribute=unit.attribute)
                for unit in (moss, *swords)}

        def sword_tier(group):
            return next(entry for entry in synergy_counts(group, tags)
                        if (entry['category'], entry['name']) == ('role', '剑士'))

        self.assertEqual((sword_tier(roster[:-1])['tier'], sword_tier(roster)['tier']), (0, 1))
        self.assertNotIn(code, moss.skill_map())
        field = SynergyField({1: [sword_tier(roster)]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(code, moss.skill_map())
        self.assertNotIn(code, first.skill_map())
        tree = self.summon_tree(board, moss, '2,3')
        self.assertNotIn(code, tree.skill_map())
        moss.current_mana = 0
        moss.normal_move_actions_used = moss.normal_move_actions_per_turn()
        for target in (first, second):
            target.current_hp, target.current_mana = 0.25, 0
            target.base_stats.defense = 2
        cast = self.skill(moss, code, cells=[first.position.to_dict(), second.position.to_dict()])

        def resolve(world, action):
            caster = world.get_unit(moss.unit_id)
            witness = world.get_unit(outside.unit_id)
            self.assertEqual(caster.get_skill(code).mana_cost, 0)
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((caster.current_mana, caster.get_skill(code).uses_this_turn, witness.current_hp),
                             (0, 1, witness.max_health))
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.advance(world, caster)
            self.assertTrue(caster.get_skill(code).can_use(world, caster, cast)[0])
            return dict(defeated=[first.unit_id, second.unit_id], mana=caster.current_mana,
                        outside_hp=witness.current_hp)

        self.compare(board, moss, '队内实有三名剑士，零魔光藓能用羁绊穿刺同时击破两敌，树体未获该技能', cast, resolve)
