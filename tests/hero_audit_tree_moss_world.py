"""R170 independent World Tree and actual magic protection on signed boards."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_forms import identity
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class TreeMossWorldAudit(MirrorCommonAudit):
    def tree(self, battle, source):
        (tree,) = [unit for unit in battle.all_units() if unit.summoner_id == source.unit_id
                  and unit.hero_code == 'world_tree_summon']
        return tree

    def summon(self, battle, source, left, top):
        self.play(battle, self.skill(source, 'world_tree', option_code=f'{left},{top}'))
        return self.tree(battle, source)

    def breach(self, enemy):
        return self.skill(enemy, 'remote_dragon_breath',
                          cells=[dict(x=x, y=y) for x in (9, 10) for y in (5, 6)])

    def world_tree_is_an_independent_delayed_summon(self):
        actor = create_hero('excel_r170', 1)
        ally = create_hero('elite_soldier', 1)
        enemy = create_hero('elite_soldier', 2)
        touch = create_hero('elite_soldier', 2)
        blocker = create_hero('elite_soldier', 2)
        world = self.make_board([(actor, 5, 5), (ally, 3, 5), (enemy, 11, 5),
                                 (touch, 9, 5), (blocker, 7, 2)], (actor, ally, enemy))
        before = identity(actor)
        options = actor.get_skill('world_tree').preview(world, actor)['selection']
        self.assertIn('6,4', options['cells_by_option'])
        self.assertNotIn('6,2', options['cells_by_option'])
        for invalid in ('6,2', '5,4', '12,5'):
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(actor, 'world_tree', option_code=invalid))
        with self.assertRaises(core.ActionError):
            world.perform_action(self.skill(actor, 'world_tree'))
        self.assertEqual(actor.get_skill('world_tree').uses_this_battle, 0)
        mana, health = actor.current_mana, actor.current_hp
        tree = self.summon(world, actor, 6, 4)
        self.assertEqual(identity(actor), before)
        self.assertEqual((actor.stat('defense'), actor.current_hp, actor.current_mana), (4, health, mana))
        self.assertEqual(world.unit_cells(actor), [core.Position(5, 5)])
        self.assertEqual(set(actor.skill_map()), {'world_tree', 'super_harden', 'protection'})
        self.assertCountEqual(world.unit_cells(tree), [core.Position(x, y) for x in range(6, 9) for y in range(4, 7)])
        self.assertEqual((tree.is_summon, tree.summoner_id, tree.stat('defense')), (True, actor.unit_id, 7))
        self.assertEqual(set(tree.skill_map()), {'tree_vine'})
        self.assertFalse(tree.can_take_turn_actions(world))
        with self.assertRaises(core.ActionError):
            world.perform_action(self.skill(tree, 'tree_vine', target_unit_id=enemy.unit_id))
        self.advance(world, ally)
        self.assertFalse(tree.can_take_turn_actions(world))
        self.advance(world, actor)
        self.assertTrue(tree.can_take_turn_actions(world))
        self.assertTrue(tree.get_skill('tree_vine').can_use(world, tree)[0])
        self.assertEqual(world.distance_between_units(tree, touch), 1)
        with self.assertRaises(core.ActionError):
            world.perform_action(dict(type='attack', unit_id=tree.unit_id, target_unit_id=touch.unit_id))
        with self.assertRaises(core.ActionError):
            world.perform_action(dict(type='move', unit_id=tree.unit_id, x=6, y=5))
        with self.assertRaises(core.ActionError):
            world.perform_action(self.skill(actor, 'world_tree', option_code='2,4'))
        self.assertEqual((actor.get_skill('world_tree').uses_this_battle, tree.position, tree.attacks_used),
                         (1, core.Position(6, 4), 0))
        atomic_json(Path('form.json'), dict(action=self.skill(actor, 'world_tree', option_code='6,4'),
                    created={tree.unit_id: identity(tree)}, removed=[], gained=[], lost=[],
                    availability={'world_tree': [True, False]}, actor_before=before, actor_after=identity(actor)))

    def aura_follows_actual_ally_movement_and_ends_at_owner_death(self):
        actor = create_hero('excel_r170', 1)
        ally, witness, killer = [create_hero('elite_soldier', player) for player in (1, 2, 2)]
        caster = create_hero('excel_r165', 2)
        world = self.make_board([(actor, 5, 5), (ally, 9, 5), (witness, 9, 6), (caster, 11, 5),
                                 (killer, 4, 5)], (actor, caster, ally, killer))
        reference = next(unit for unit in world.all_units() if unit.position == core.Position(1, 12))
        world.remove_unit(reference)
        ally.current_hp = ally.max_health = witness.current_hp = witness.max_health = 3
        caster.base_stats.attack = 4
        killer.base_stats.attack = 8
        tree = self.summon(world, actor, 6, 4)
        self.assertTrue(ally.magic_immunity)
        self.assertTrue(actor.magic_immunity)
        self.assertFalse(witness.magic_immunity)
        self.assertEqual(len(world.all_units()), 30)
        self.advance(world, caster)
        caster.current_mana = 4
        spell = self.breach(caster)
        wall, cpu = perf_counter(), process_time()
        self.play(world, spell)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual(ally.current_hp, 3)
        self.assertLess(witness.current_hp, 3)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                    seed=self.audit_spec['seed'], candidates=2, choice=spell,
                    verified_components=['WorldTreeTrait'], samples_wall_cpu_ms=[sample],
                    selection='真实2×2敌方龙息命中同区内相邻友军和敌方见证，魔免仅保护友军'))
        self.advance(world, ally)
        self.play(world, dict(type='move', unit_id=ally.unit_id, x=10, y=5))
        self.assertEqual(ally.position, core.Position(10, 5))
        self.assertFalse(ally.magic_immunity)
        self.advance(world, caster)
        caster.current_mana = 4
        self.play(world, spell)
        damage_outside = ally.current_hp
        self.assertLess(damage_outside, 3)
        self.advance(world, ally)
        self.play(world, dict(type='move', unit_id=ally.unit_id, x=9, y=5))
        self.assertTrue(ally.magic_immunity)
        self.advance(world, killer)
        actor.current_hp = 0.25
        self.play(world, dict(type='attack', unit_id=killer.unit_id, target_unit_id=actor.unit_id))
        self.assertNotIn(actor.unit_id, world.units)
        self.assertNotIn(tree.unit_id, world.units)
        self.assertFalse(ally.magic_immunity)
        self.advance(world, caster)
        caster.current_mana = 4
        self.play(world, spell)
        self.assertLess(ally.current_hp, damage_outside)
        atomic_json(Path('outcome.json'), dict(spell=spell, protected_hp=3, outside_hp=damage_outside,
                    hp_after_summoner_death=ally.current_hp, caster_removed=actor.unit_id, tree_removed=tree.unit_id))

    def standard_places_tree_to_save_two_friends_from_real_magic(self):
        actor = create_hero('excel_r170', 1)
        friends = [create_hero('elite_soldier', 1) for _ in range(2)]
        caster = create_hero('excel_r165', 2)
        actor.cannot_move = True
        world = self.make_board([(actor, 5, 5), (friends[0], 9, 5), (friends[1], 9, 6),
                                 (caster, 11, 5)], (actor, caster))
        for friend in friends:
            friend.current_hp, friend.current_mana = 0.25, 0
        caster.current_mana = 4
        caster.base_stats.attack = 6
        self.save_board(world, actor, '30单位，东侧世界树可为两名紧邻残血友军挡真实龙息，西侧不能')
        outcomes = {}
        for mode in ('bad', 'manual', 'standard'):
            board = self.restore()
            source = board.get_unit(actor.unit_id)
            foe = board.get_unit(caster.unit_id)
            action = self.skill(source, 'world_tree', option_code='2,3' if mode == 'bad' else '6,4')
            if mode == 'standard':
                action, _ = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
            outcomes[mode] = dict(action=action)
            atomic_json(Path('outcome.json'), outcomes)
            self.assertEqual(action.get('skill_code'), 'world_tree')
            self.play(board, action)
            tree = self.tree(board, source)
            protected = [friend.unit_id for friend in friends if board.get_unit(friend.unit_id).magic_immunity]
            self.assertCountEqual(protected, [] if mode == 'bad' else [friend.unit_id for friend in friends])
            self.advance(board, foe)
            cast = self.breach(foe)
            self.play(board, cast)
            alive = {friend.unit_id: board.get_unit(friend.unit_id).current_hp for friend in friends
                     if friend.unit_id in board.units}
            self.assertEqual(alive, {} if mode == 'bad' else {friend.unit_id: 0.25 for friend in friends})
            self.assertEqual(board.unit_cells(source), [core.Position(5, 5)])
            outcomes[mode].update(landing=tree.position.to_dict(), enemy_action=cast, saved_health=alive)
            atomic_json(Path('outcome.json'), outcomes)
