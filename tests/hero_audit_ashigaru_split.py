"""R184 ordinary six-way split through formal play, random exchange, and clan interactions."""

import random
from pathlib import Path

from hero_audit_yaichi_fence import YaichiFenceAudit
from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AshigaruSplitAudit(YaichiFenceAudit):
    split = 'ashigaru_six_clones'
    cells = staticmethod(ZiyanCommonAudit.cells)

    @staticmethod
    def clones(board, owner):
        return [unit for unit in board.player_units(owner.player_id)
                if unit.is_clone and unit.summoner_id == owner.unit_id]

    def advance_to_choice(self, battle, incoming):
        battle.perform_action(incoming)
        while battle.pending_chain is not None and battle.pending_damage_choice is None:
            battle.perform_action(dict(type='chain_skip'))
        self.assertIsNotNone(battle.pending_damage_choice)
        return battle.pending_damage_choice

    def standard_splits_six_legal_decoys_that_save_a_clan_ally(self):
        owner, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r184', 1), ('excel_r181', 1), ('bard', 2)))
        board = self.board([(owner, 4, 4), (ally, 0, 3), (enemy, 0, 0)],
                           (owner, enemy, ally), width=10, height=10, thirty=True)
        board.blocked_cells.add((6, 4))
        owner.current_mana, owner.cannot_move = 3, True
        owner.get_skill('ashigaru_gather').cooldown_remaining = 2
        owner.get_skill('ashigaru_cheer').cooldown_remaining = 2
        ally.current_hp, ally.current_mana = 0.25, 0
        enemy.base_stats.attack, enemy.base_stats.attack_range = 12, 3
        cast = self.skill(owner, self.split, cells=self.cells((3, 3), (4, 3), (5, 3), (3, 4), (5, 4), (4, 5)))
        incoming = self.attack(enemy, ally)
        skill = owner.get_skill(self.split)
        preview = next(row['preview'] for row in board.action_snapshot_for(owner)['actions'] if row['code'] == self.split)
        self.assertEqual((len(board.all_units()), preview['selection']['mode'], preview['selection']['required_cells']),
                         (30, 'pattern_cells', 6))
        for bad in (cast['cells'][:5], cast['cells'] + self.cells((2, 4)), cast['cells'][:5] + cast['cells'][:1],
                    cast['cells'][:5] + self.cells((4, 4)), cast['cells'][:5] + self.cells((6, 4)),
                    cast['cells'][:5] + self.cells((7, 4))):
            with self.assertRaises(core.ActionError):
                board.perform_action(cast | {'cells': bad})
        owner.current_mana = 1
        with self.assertRaises(core.ActionError):
            board.perform_action(cast)
        self.assertEqual((owner.current_mana, skill.uses_this_turn, self.clones(board, owner)), (1, 0, []))
        owner.current_mana = 3
        self.save_board(board, owner, '30单位，未能进攻的足轻可先造六分身，使濒死同族多出可真实替死的资源。')

        skipped = self.restore()
        self.advance(skipped, skipped.get_unit(enemy.unit_id))
        no_clone_prompt = self.advance_to_choice(skipped, incoming)
        self.assertEqual(set(no_clone_prompt['options']) - {'protect'}, set())
        skipped.perform_action(dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id='decline'))
        self.assertNotIn(ally.unit_id, skipped.units)

        def resolve(world, action, *, autonomous):
            actor, friend, foe = (world.get_unit(unit.unit_id) for unit in (owner, ally, enemy))
            self.assertEqual(action.get('skill_code'), self.split)
            where = [core.Position(**cell) for cell in action['cells']]
            start, health = actor.position, actor.current_hp
            self.assertEqual(len(set(where)), 6)
            self.assertTrue(all(world.in_bounds(cell) and start.distance_to(cell) <= actor.targeting_range()
                                for cell in where))
            self.play(world, action)
            clones = self.clones(world, actor)
            self.assertCountEqual([actor.position, *(clone.position for clone in clones)], [start, *where])
            self.assertEqual((actor.current_mana, actor.get_skill(self.split).uses_this_turn, actor.turn_ready), (1.5, 1, False))
            self.assertTrue(all((clone.player_id, clone.summoner_id, clone.name, clone.current_hp, clone.turn_ready,
                                 clone.cannot_attack, clone.cannot_use_skills, len(clone.skill_map()))
                                == (actor.player_id, actor.unit_id, actor.name, health, False, True, True, 0)
                                for clone in clones))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.walk(actor, 2, 4))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.walk(clones[0], 3, 2))

            self.advance(world, foe)
            prompt = self.advance_to_choice(world, incoming)
            self.assertEqual((prompt['unit_id'], prompt['choice_context']['target_unit_id']), (actor.unit_id, friend.unit_id))
            clone_ids = {clone.unit_id for clone in clones}
            self.assertEqual(set(prompt['options']) - {'protect'}, clone_ids)
            sacrifice = (ai.choose_damage_choice_action(world) if autonomous else
                         dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=clones[0].unit_id))
            self.assertIn(sacrifice['target_unit_id'], clone_ids)
            self.play(world, sacrifice)
            self.assertNotIn(sacrifice['target_unit_id'], world.units)
            self.assertEqual((actor.current_hp, friend.current_hp, len(self.clones(world, actor))), (health, 0.25, 5))
            return dict(created=6, saved_hp=friend.current_hp, surviving_decoys=5, sacrifice=sacrifice)

        manual = resolve(board, cast, autonomous=False)
        automatic = self.restore()
        selected, _ = ai.choose_turn_bundle_action(automatic, automatic.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=cast, control=manual, standard_choice=selected))
        standard = resolve(automatic, selected, autonomous=True)
        self.assertEqual({k: v for k, v in manual.items() if k != 'sacrifice'},
                         {k: v for k, v in standard.items() if k != 'sacrifice'})
        atomic_json(Path('outcome.json'), dict(manual=cast, control=manual, standard_choice=selected, standard=standard))

    def six_clone_random_exchange_can_use_a_previous_allied_same_name_decoy(self):
        from hero_audit_cat_choice import CatChoiceAudit
        from wujiang.tools import ai_stress_state as snapshots
        enemy, donor, actor = (create_hero('excel_r184', side) for side in (2, 1, 1))
        board = self.board([(enemy, 9, 1), (donor, 8, 6), (actor, 3, 3)], (enemy, donor, actor), width=12, height=10)
        opponent_cells = self.cells((8, 0), (9, 0), (10, 0), (8, 1), (10, 1), (9, 2))
        donor_cells = self.cells((7, 5), (8, 5), (9, 5), (7, 6), (9, 6), (8, 7))
        own_cells = self.cells((2, 2), (3, 2), (4, 2), (2, 3), (4, 3), (3, 4))

        for source, cells in ((enemy, opponent_cells), (donor, donor_cells)):
            original = source.position
            random.seed(2)
            expected = random.Random(2)
            self.assertGreaterEqual(expected.random(), 0.5)
            self.play(board, self.skill(source, self.split, cells=cells))
            self.assertEqual((source.position, random.getstate()), (original, expected.getstate()))
            self.assertCountEqual([unit.position for unit in self.clones(board, source)],
                                  [core.Position(**cell) for cell in cells])
            self.advance(board, donor if source is enemy else actor)

        previous = {clone.unit_id: clone.position for clone in self.clones(board, donor)}
        foreigners = {clone.unit_id: clone.position for clone in self.clones(board, enemy)}
        snapshot = snapshots.dumps((board, actor.unit_id, {}, random.getstate(),
                                    (core._id_counter.peek(), base._unit_counter.peek())))
        cast, original = self.skill(actor, self.split, cells=own_cells), actor.position
        random.seed(2)
        self.play(board, cast)
        next_ids = {clone.unit_id for clone in self.clones(board, actor)}
        possible = sorted(set(previous) | next_ids)
        seed, exchange, expected = self.old_clone_exchange_seed(possible, previous)
        board = CatChoiceAudit.restore(snapshot)
        actor = board.get_unit(actor.unit_id)
        random.seed(seed)
        self.play(board, cast)
        new_clones = self.clones(board, actor)
        self.assertEqual({clone.unit_id for clone in new_clones}, next_ids)
        self.assertEqual((actor.position, board.get_unit(exchange).position), (previous[exchange], original))
        self.assertEqual({clone.unit_id: clone.position for clone in self.clones(board, enemy)}, foreigners)
        self.assertEqual(random.getstate(), expected.getstate())
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(actor, self.split, cells=own_cells))
        self.assertEqual(actor.get_skill(self.split).uses_this_turn, 1)
        self.advance(board, actor)
        self.assertEqual(actor.get_skill(self.split).uses_this_turn, 0)
        self.assertTrue(actor.turn_ready and all(clone.can_take_turn_actions(board) for clone in new_clones))
        for index, clone in enumerate(new_clones[:2], 1):
            reachable = board.reachable_positions(clone, max_distance=clone.normal_move_distance(), use_movement_cost=True)
            next_cell = next(cell for cell in reachable if cell != clone.position)
            self.play(board, self.walk(clone, next_cell.x, next_cell.y))
            self.assertEqual((clone.position, clone.normal_move_actions_used), (next_cell, 1))
            self.assertEqual(sum(body.normal_move_actions_used for body in new_clones), index)
        atomic_json(Path('outcome.json'), dict(seed=seed, moved_source_to=actor.position.to_dict(),
                    exchanged_previous_clone=exchange, opponent_clones_unchanged=len(foreigners), new_decoys=6))

    def gather_resolves_normal_clone_defenses_and_dissolution(self):
        actor, enemy = create_hero('excel_r184', 1), create_hero('excel_r184', 2)
        board = self.board([(actor, 4, 4), (enemy, 9, 3)], (actor, enemy), width=12, height=10)
        own = self.cells((6, 4), (4, 6), (3, 3), (4, 3), (5, 3), (3, 5))
        other = self.cells((8, 2), (9, 2), (10, 2), (8, 3), (10, 3), (9, 4))
        for source, cells in ((actor, own), (enemy, other)):
            random.seed(2)
            self.play(board, self.skill(source, self.split, cells=cells))
            self.advance(board, enemy if source is actor else actor)
        open_clone = next(unit for unit in self.clones(board, actor) if unit.position == core.Position(6, 4))
        defended = next(unit for unit in self.clones(board, enemy) if unit.position == core.Position(8, 3))
        defended.shields = 1
        payload = self.skill(actor, 'ashigaru_gather',
                             placements=[dict(id=open_clone.unit_id, x=5, y=4), dict(id=defended.unit_id, x=3, y=4)])
        queued = board.build_queued_action(payload)
        self.assertCountEqual(queued.target_unit_ids, [open_clone.unit_id, defended.unit_id])
        self.assertCountEqual(queued.target_cells, [core.Position(5, 4), core.Position(3, 4)])
        board.perform_action(payload)
        while board.pending_chain is not None or board.pending_damage_choice is not None:
            prompt = board.pending_damage_choice
            if prompt is not None:
                board.perform_action(dict(type='damage_choice', unit_id=prompt['unit_id'], target_unit_id='decline'))
            else:
                board.perform_action(dict(type='chain_skip'))
        self.assertNotIn(open_clone.unit_id, board.units)
        self.assertEqual((defended.position, defended.total_shields(), defended.unit_id in board.units),
                         (core.Position(8, 3), 0, True))
        self.assertEqual((actor.current_mana, len(self.clones(board, actor)), len(self.clones(board, enemy))), (1.5, 5, 6))
        atomic_json(Path('outcome.json'), dict(gather=payload, clone_dissolved=open_clone.unit_id,
                    opposing_clone_protected=defended.unit_id, consumed_shield=True))


    def old_clone_exchange_seed(self, possible, previous):
        for seed in range(100):
            expected = random.Random(seed)
            if expected.random() < 0.5 and (exchange := expected.choice(possible)) in previous:
                return seed, exchange, expected
        self.fail('找不到落在旧己方同名分身的可重现种子')
