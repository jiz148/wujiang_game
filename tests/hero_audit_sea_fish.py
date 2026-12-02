"""R176 summoned fish and the two independent ways to pay zero mana."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.sea_emperor import SeaEmperorFreeSkillTrait
from wujiang.tools.ai_stress import atomic_json


class SeaFishAudit(MirrorCommonAudit):
    fish_code = 'sea_spine_fish'

    def cast_fish(self, actor, x, y):
        return self.skill(actor, self.fish_code, x=x, y=y)

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def fish_at(self, battle, point):
        fish, = [unit for unit in battle.all_units() if unit.hero_code == self.fish_code and unit.position == point]
        return fish

    def standard_summons_on_the_near_side_and_fish_fights_next_owner_turn(self):
        actor, friend, enemy = [create_hero(code, side) for code, side in (
            ('excel_r176', 1), ('elite_soldier', 1), ('bard', 2))]
        battle = self.make_board([(actor, 5, 5), (friend, 5, 4), (enemy, 9, 5)], (actor, enemy))
        actor.current_mana, actor.cannot_move = 0, True
        actor.get_skill('atlantis').uses_this_battle = 1
        actor.get_skill('water_dragon_bomb').uses_this_battle = 1
        enemy.current_hp = enemy.max_health = 2
        enemy.current_mana = 0
        enemy.base_stats.attack, enemy.base_stats.defense = 5, 3
        battle.blocked_cells.update({(6, 4), (6, 6)})
        skill = actor.get_skill(self.fish_code)
        edge = core.Position(6, 5)
        cast = self.cast_fish(actor, edge.x, edge.y)
        self.assertIn(core.Position(4, 5).to_dict(), skill.preview(battle, actor)['cells'])
        self.assertIn(edge.to_dict(), skill.preview(battle, actor)['cells'])
        for invalid in ((5, 5), (5, 4), (6, 4), (7, 5)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.cast_fish(actor, *invalid))
        self.assertEqual((actor.current_mana, skill.free_wait, skill.uses_this_battle), (0, 0, 0))

        def resolve(world, action):
            owner, rival = (world.get_unit(unit.unit_id) for unit in (actor, enemy))
            self.assertEqual((action.get('x'), action.get('y')), (edge.x, edge.y))
            self.play(world, action)
            child = self.fish_at(world, edge)
            stats = tuple(child.stat(stat) for stat in ('attack', 'defense', 'speed', 'attack_range'))
            self.assertEqual(stats, (3, 4, 4, 2))
            self.assertEqual((child.current_hp, child.max_health, child.current_mana, child.max_mana()), (1, 1, 0, 0))
            self.assertEqual((child.is_summon, child.player_id, child.summoner_id), (True, owner.player_id, owner.unit_id))
            self.assertEqual((child.attribute, world.unit_turn_slot_id(child), world.unit_cells(child)),
                             ('水', owner.unit_id, [edge]))
            self.assertEqual(child.skill_map(), {})
            self.assertEqual((owner.current_mana, owner.get_skill(self.fish_code).free_wait), (0, 2))
            move = dict(type='move', unit_id=child.unit_id, x=7, y=5)
            self.assertFalse(child.can_take_turn_actions(world))
            with self.assertRaises(core.ActionError):
                world.perform_action(move)
            self.advance(world, owner)
            self.assertTrue(child.can_take_turn_actions(world))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.attack(child, rival))
            self.play(world, move)
            self.assertEqual((child.position, child.normal_move_actions_used), (core.Position(7, 5), 1))
            self.play(world, self.attack(child, rival))
            self.assertEqual((rival.current_hp, child.attacks_used, owner.attacks_used), (1.5, 1, 0))
            self.advance(world, rival)
            self.play(world, self.attack(rival, child))
            self.assertNotIn(child.unit_id, world.units)
            self.assertTrue(owner.alive)
            self.assertEqual((child.current_hp, child.last_position), (0, core.Position(7, 5)))
            return dict(landing=edge.to_dict(), stats=stats, attack_range=2, enemy_hp=rival.current_hp,
                        next_owner_turn_move=True, destroyed_after_enemy_attack=True)

        self.compare(battle, actor, '零魔而自身进攻大招已用，东侧外邻最接近敌人，海刺鱼下一海皇轮取得范2普攻', cast, resolve)

    def intrinsic_free_charge_and_sea_slot_are_spent_independently(self):
        actor, friend, enemy = [create_hero(code, side) for code, side in (
            ('excel_r176', 1), ('elite_soldier', 1), ('bard', 2))]
        world = self.make_board([(actor, 5, 5), (friend, 8, 6), (enemy, 11, 5)], (actor, friend, enemy))
        actor.current_mana = 1
        skill = actor.get_skill(self.fish_code)
        sea = next(trait for trait in actor.traits if isinstance(trait, SeaEmperorFreeSkillTrait))
        self.play(world, self.skill(actor, 'atlantis'))
        self.assertTrue(world.unit_in_weather('大海', actor))

        self.play(world, self.cast_fish(actor, 6, 5))
        first = self.fish_at(world, core.Position(6, 5))
        self.assertEqual((actor.current_mana, skill.free_wait, skill.uses_this_turn, first.stat('speed')), (1, 2, 1, 5))
        self.assertNotEqual(sea.used_turn_number, world.turn_number)
        self.play(world, self.cast_fish(actor, 5, 6))
        self.assertEqual((actor.current_mana, skill.free_wait, skill.uses_this_turn), (1, 2, 1))
        self.assertEqual(sea.used_turn_number, world.turn_number)
        self.play(world, self.cast_fish(actor, 5, 4))
        self.assertEqual((actor.current_mana, skill.free_wait, skill.uses_this_turn), (0, 2, 2))
        with self.assertRaises(core.ActionError):
            world.perform_action(self.cast_fish(actor, 4, 5))
        self.assertEqual(skill.uses_this_battle, 3)

        self.advance(world, friend)
        self.assertEqual(skill.free_wait, 1)
        with self.assertRaises(core.ActionError):
            world.perform_action(self.cast_fish(actor, 4, 5))
        self.advance(world, enemy)
        self.assertEqual(skill.free_wait, 1)
        self.advance(world, actor)
        self.assertEqual((actor.current_mana, skill.free_wait, skill.preview(world, actor)['free_uses_remaining']), (1, 1, 0))
        self.play(world, self.cast_fish(actor, 4, 5))
        self.assertEqual((actor.current_mana, skill.free_wait, skill.uses_this_turn), (1, 1, 0))
        self.assertEqual(sea.used_turn_number, world.turn_number)
        self.play(world, self.cast_fish(actor, 4, 4))
        self.assertEqual((actor.current_mana, skill.free_wait, skill.uses_this_turn), (0, 1, 1))

        self.advance(world, actor)
        self.assertEqual((actor.current_mana, skill.free_wait, skill.preview(world, actor)['free_uses_remaining']), (1, 0, 1))
        self.play(world, self.cast_fish(actor, 4, 6))
        self.assertEqual((actor.current_mana, skill.free_wait, skill.uses_this_battle), (1, 2, 6))
        self.assertNotEqual(sea.used_turn_number, world.turn_number)
        children = [unit for unit in world.player_units(actor.player_id) if unit.hero_code == self.fish_code]
        self.assertEqual(len(children), 6)
        self.assertIn(first, children)
        self.assertTrue(all(unit.summoner_id == actor.unit_id and unit.alive for unit in children))
        atomic_json(Path('outcome.json'), dict(own_first_turn_mana=[1, 1, 0], own_second_turn_mana=[1, 0],
                    own_third_turn_mana=actor.current_mana, fish_count=len(children), first_fish_alive=first.alive))
