"""R170 declaration receipts for support, segmented damage and safe turns."""

from pathlib import Path

from hero_audit_tree_moss_common import TreeMossCommonAudit
from wujiang.tactical.heroes.moon_spirit import MoonSpiritAttackTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class TreeMossEdges(TreeMossCommonAudit):
    def a_second_allied_support_declaration_cannot_grant_an_effect(self):
        results = []
        for first in ('defend_twice', 'chant'):
            with self.subTest(first=first):
                actor, bard, enemy = [create_hero(code, side) for code, side in (
                    ('excel_r170', 1), ('bard', 1), ('elite_soldier', 2))]
                board = self.make_board([(actor, 5, 5), (bard, 4, 5), (enemy, 9, 5)], (bard, enemy, actor))
                points = actor.mana_points
                second = 'chant' if first == 'defend_twice' else 'defend_twice'
                self.play(board, self.skill(bard, first, target_unit_id=actor.unit_id))
                wanted_defense, wanted_points = (4, points) if first == 'defend_twice' else (3, points + 2)
                self.assertEqual((actor.stat('defense'), actor.mana_points), (wanted_defense, wanted_points))
                followup = self.skill(bard, second, target_unit_id=actor.unit_id)
                self.assertEqual(board.build_queued_action(followup).target_unit_ids, [actor.unit_id])
                self.play(board, followup)
                results.append(dict(first=first, second=second, actual_guard=actor.stat('defense'),
                                    actual_points=actor.mana_points, expected_guard=wanted_defense,
                                    expected_points=wanted_points))
                atomic_json(Path('outcome.json'), dict(cases=results))
                self.assertEqual((actor.stat('defense'), actor.mana_points), (wanted_defense, wanted_points))
                self.assertEqual(bard.get_skill(second).uses_this_turn, 1)

    def multipart_arcana_uses_the_same_declaration_as_its_parent(self):
        results = []
        for arcana_first in (False, True):
            with self.subTest(arcana_first=arcana_first):
                actor, enemy = create_hero('excel_r170', 1), create_hero('excel_r168', 2)
                board = self.make_board([(actor, 5, 5), (enemy, 8, 5)], (enemy, actor))
                actor.current_hp = actor.max_health = 8
                actor.current_mana = 0
                enemy.base_stats.attack = 3
                next(t for t in enemy.traits if isinstance(t, MoonSpiritAttackTrait)).arcana_points = 3
                arcana = self.skill(enemy, 'moon_arcana', target_unit_id=actor.unit_id)
                attack = self.attack(enemy, actor)
                first, second = (arcana, attack) if arcana_first else (attack, arcana)
                self.play(board, first)
                first_hp = 6.5 if arcana_first else 7.5
                self.assertEqual((actor.current_hp, actor.stat('defense')), (first_hp, 3))
                self.play(board, second)
                self.assertEqual((actor.current_hp, actor.stat('defense')), (first_hp, 3))
                self.assertEqual((enemy.attacks_used, enemy.get_skill('moon_arcana').uses_this_battle), (1, 1))
                results.append(dict(first=first, second=second, health=first_hp, defense=3))
        atomic_json(Path('outcome.json'), dict(cases=results))

    def standard_keeps_harden_when_no_enemy_can_reach(self):
        actor, enemy = create_hero('excel_r170', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 15, 0)], (actor, enemy))
        actor.cannot_move = True
        actor.current_hp = 0.5
        actor.get_skill('world_tree').uses_this_battle = 1
        for background in battle.enemy_units(actor.player_id):
            if background is not enemy:
                background.base_stats.attack_range = 1
                background.cannot_attack = background.cannot_use_skills = True
        self.assertTrue(all(battle.distance_between_units(actor, foe) > foe.targeting_range() + foe.normal_move_distance()
                            for foe in battle.enemy_units(actor.player_id)))
        self.save_board(battle, actor, '当前友方已经召过树且本人不能移动，敌人在两次短途移动后仍无法威胁到光藓')
        cast = self.skill(actor, 'super_harden')
        self.play(battle, cast)
        self.assertEqual((actor.stat('defense'), actor.get_skill('super_harden').cooldown_remaining), (6, 4))
        standard = self.restore()
        owner = standard.get_unit(actor.unit_id)
        action, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=cast, standard=action))
        self.assertEqual(action.get('type'), 'end_turn')
        self.play(standard, action)
        self.assertEqual(owner.get_skill('super_harden').uses_this_battle, 0)
