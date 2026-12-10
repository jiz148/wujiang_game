"""Signed tactical choices for R197 and its two stone summons."""

from pathlib import Path
import random

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json

Position = core.Position


class BigStoneChoices(MirrorCommonAudit):
    attack = staticmethod(JeraTravelAudit.attack)
    walk = staticmethod(JeraTravelAudit.walk)

    def board(self, pieces, order, *, reserved=0, background_side=1):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            battle.add_unit(unit, Position(x, y))
        for index in range(30 - len(pieces) - reserved):
            filler = create_hero('bard', background_side)
            battle.add_unit(filler, Position(1 + index % 13, 12 + index // 13))
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        return battle

    def spawned(self, battle, parent, kind):
        return [child for child in battle.all_units()
                if child.alive and child.hero_code == kind and child.summoner_id == parent.unit_id]

    def cast_stone(self, actor, cell, *, small=False):
        code = 'summon_small_stone' if small else 'summon_medium_stone'
        return self.skill(actor, code, **cell.to_dict())

    def standard(self, board, actor):
        return JeraTravelAudit.standard_choice(board, actor)

    def outcome(self, **evidence):
        atomic_json(Path('outcome.json'), evidence)

    def medium_front_vs_rear(self):
        owner, enemy = create_hero('excel_r197', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (enemy, 10, 5)], (owner, enemy))
        owner.current_mana, owner.cannot_move = 0, True
        enemy.current_mana, enemy.current_hp, enemy.base_stats.defense = 0, 0.25, 2
        front, rear = Position(8, 4), Position(5, 8)
        open_cells = set(board.unit_cells(owner)) | {enemy.position}
        open_cells |= {anchor.offset(dx, dy) for anchor in (front, rear)
                       for dx in range(2) for dy in range(2)}
        board.blocked_cells.update((x, y) for x in range(2, 11) for y in range(2, 11)
                                   if Position(x, y) not in open_cells)
        skill = owner.get_skill('summon_medium_stone')
        self.assertCountEqual(skill.available_cells(board, owner), (front, rear))
        self.save_board(board, owner, '前方与后方都能完整落下2×2，只有前方中石下轮可原地击破残血敌将')

        def settle(world, command):
            source, foe = world.get_unit(owner.unit_id), world.get_unit(enemy.unit_id)
            self.assertEqual((command['type'], command['skill_code'], command['unit_id']),
                             ('skill', 'summon_medium_stone', source.unit_id))
            self.play(world, command)
            medium, = self.spawned(world, source, 'medium_stone')
            self.assertEqual((medium.turn_ready, source.current_mana), (False, 0))
            self.assertEqual(len(world.unit_cells(medium)), 4)
            self.advance(world, source)
            self.assertTrue(medium.turn_ready)
            capable = world.unit_target_in_range_and_line(medium, foe, medium.targeting_range())
            if capable:
                self.play(world, self.attack(medium, foe))
            return dict(landing=medium.position.to_dict(), reach=capable, destroyed=foe.unit_id not in world.units)

        hand = self.cast_stone(owner, front)
        rejected = self.cast_stone(owner, rear)
        expected = settle(board, hand)
        alternative = settle(self.restore(), rejected)
        self.assertEqual((expected['reach'], expected['destroyed']), (True, True))
        self.assertEqual((alternative['reach'], alternative['destroyed']), (False, False))
        trial = self.restore()
        choice, sample, count = self.standard(trial, trial.get_unit(owner.unit_id))
        self.outcome(manual=hand, manual_result=expected, inferior=rejected, inferior_result=alternative,
                     standard=choice, full_choice_wall_cpu_ms=sample, full_candidates=count)
        actual = settle(trial, choice)
        self.assertEqual(actual, expected)
        self.outcome(manual=hand, manual_result=expected, inferior=rejected, inferior_result=alternative,
                     standard=choice, standard_result=actual, full_choice_wall_cpu_ms=sample, full_candidates=count)

    def small_front_then_pursuit(self):
        owner, enemy = create_hero('excel_r197', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (enemy, 12, 5)], (owner, enemy), reserved=1)
        owner.cannot_move = owner.cannot_attack = True
        self.play(board, self.cast_stone(owner, Position(8, 5)))
        medium, = self.spawned(board, owner, 'medium_stone')
        self.advance(board, owner)
        owner.current_mana = enemy.current_mana = 0
        enemy.current_hp, enemy.base_stats.defense = 0.25, 1
        self.assertTrue(medium.turn_ready)
        self.assertFalse(owner.get_skill('summon_medium_stone').can_use(board, owner)[0])
        skill = medium.get_skill('summon_small_stone')
        hand = self.cast_stone(medium, Position(10, 5), small=True)
        self.assertIn(Position(10, 5), skill.available_cells(board, medium))
        self.assertIn(Position(8, 4), skill.available_cells(board, medium))
        self.save_board(board, medium, '已由本体实际召唤的中石进入下一个根回合，可把小石布置到敌方两格或更远处',
                        root=owner.unit_id)

        def settle(world, command, *, standard):
            parent, target, root = (world.get_unit(unit.unit_id) for unit in (medium, enemy, owner))
            self.assertEqual((command['type'], command['skill_code'], command['unit_id']),
                             ('skill', 'summon_small_stone', parent.unit_id))
            self.play(world, command)
            small, = self.spawned(world, parent, 'small_stone')
            before = world.distance_between_units(small, target)
            result = dict(landing=small.position.to_dict(), initial_distance=before, entry_ready=small.turn_ready)
            self.assertFalse(small.turn_ready)
            self.advance(world, root)
            self.assertTrue(small.turn_ready)
            self.assertFalse(world.unit_target_in_range_and_line(small, target, small.targeting_range()))
            if standard:
                move = ai.choose_turn_action(world, small, 'standard')
            else:
                reachable = world.reachable_positions(small, max_distance=1, use_movement_cost=True)
                best = min(reachable, key=lambda cell: (world.unit_distance_to_cell(target, cell), cell.y, cell.x))
                move = self.walk(small, best)
            self.assertEqual(move['type'], 'move')
            self.play(world, move)
            after = world.distance_between_units(small, target)
            self.assertLess(after, before)
            can_attack = world.unit_target_in_range_and_line(small, target, small.targeting_range())
            if can_attack:
                follow = ai.choose_turn_action(world, small, 'standard') if standard else self.attack(small, target)
                self.play(world, follow)
                result.update(attack=follow, destroyed=target.unit_id not in world.units)
            else:
                result['destroyed'] = False
            return result | dict(movement=move, final_distance=after)

        expected = settle(board, hand, standard=False)
        inferior = self.cast_stone(medium, Position(8, 4), small=True)
        alternative = settle(self.restore(), inferior, standard=False)
        self.assertTrue(expected['destroyed'])
        self.assertFalse(alternative['destroyed'])
        trial = self.restore()
        restored = trial.get_unit(medium.unit_id)
        choice, _, _ = self.standard(trial, restored)
        self.outcome(manual=hand, manual_result=expected, inferior=inferior, inferior_result=alternative,
                     standard=choice)
        actual = settle(trial, choice, standard=True)
        for key in ('initial_distance', 'entry_ready', 'final_distance', 'destroyed'):
            self.assertEqual(actual[key], expected[key])
        self.outcome(manual=hand, manual_result=expected, inferior=inferior, inferior_result=alternative,
                     standard=choice, standard_result=actual)

    def enemy_holds_nonlethal_feed_but_takes_lethal_root(self):
        owner, rival, alternate = (create_hero(kind, side) for kind, side in (
            ('excel_r197', 1), ('bard', 2), ('bard', 1)))
        board = self.board([(owner, 5, 5), (rival, 8, 6), (alternate, 9, 6)], (rival, owner, alternate),
                           background_side=2)
        rival.current_mana, rival.cannot_move = 0, True
        rival.base_stats.attack, rival.base_stats.attack_range = 3, 1
        rival.get_skill('great_holy_light').uses_this_battle = 1
        owner.current_mana = alternate.current_mana = 0
        owner.max_health = alternate.max_health = owner.current_hp = alternate.current_hp = 4
        alternate.level = owner.level
        for stat in ('attack', 'defense', 'speed', 'attack_range'):
            setattr(alternate.base_stats, stat, getattr(owner.base_stats, stat))
        self.assertTrue(owner.get_skill('summon_medium_stone').available_cells(board, owner))
        feed, safe = self.attack(rival, owner), self.attack(rival, alternate)
        self.save_board(board, rival, '同一邻格距离的高守目标，非致命普攻击中大石会添一名中石，另一目标不会裂变')

        def settle(world, command):
            self.assertEqual(command['type'], 'attack')
            self.play(world, command)
            giant = world.units.get(owner.unit_id)
            other = world.get_unit(alternate.unit_id)
            return dict(target=command['target_unit_id'], root_hp=giant.current_hp if giant is not None else 0,
                        other_hp=other.current_hp,
                        mediums=len([unit for unit in world.all_units() if unit.hero_code == 'medium_stone']))

        contrast = settle(board, feed)
        expected = settle(self.restore(), safe)
        self.assertEqual((contrast['mediums'], expected['mediums']), (1, 0))
        trial = self.restore()
        actual = settle(trial, self.standard(trial, trial.get_unit(rival.unit_id))[0])
        manual_lethal = self.restore()
        manual_lethal.get_unit(owner.unit_id).current_hp = 0.0625
        lethal_expected = settle(manual_lethal, feed)
        self.assertEqual((lethal_expected['root_hp'], lethal_expected['mediums']), (0, 0))
        lethal = self.restore()
        victim = lethal.get_unit(owner.unit_id)
        victim.current_hp = 0.0625
        lethal_command = self.standard(lethal, lethal.get_unit(rival.unit_id))[0]
        lethal_result = settle(lethal, lethal_command)
        self.outcome(manual_feed=contrast, manual_safe=expected, standard=actual,
                     manual_lethal=lethal_expected, standard_lethal=lethal_result)
        self.assertEqual(actual, expected)
        self.assertEqual(lethal_result, lethal_expected)

    def harden_preserves_the_root_through_two_actual_hits(self):
        owner, upper, lower = (create_hero(kind, side) for kind, side in (
            ('excel_r197', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 5, 5), (upper, 8, 5), (lower, 8, 7)], (owner, upper, lower))
        owner.current_hp, owner.current_mana = 0.75, 1
        owner.cannot_move = owner.cannot_attack = True
        for attacker in (upper, lower):
            attacker.base_stats.attack = 5
        open_cells = set(board.unit_cells(owner)) | {upper.position, lower.position}
        board.blocked_cells.update((x, y) for x in range(2, 11) for y in range(2, 11)
                                   if Position(x, y) not in open_cells)
        self.assertFalse(owner.get_skill('summon_medium_stone').can_use(board, owner)[0])
        self.assertFalse(owner.get_skill('pierce').can_use(board, owner)[0])
        self.assertEqual(owner.stat('defense'), 5)
        self.save_board(board, owner, '本体仅余0.75血与1魔，附近无完整中石落点，两名敌方各有一次攻5真实普攻')

        def settle(world, command):
            source = world.get_unit(owner.unit_id)
            if command is not None:
                self.assertEqual((command.get('type'), command.get('unit_id'), command.get('skill_code')),
                                 ('skill', source.unit_id, 'harden'))
                self.play(world, command)
                self.assertEqual((source.stat('defense'), source.current_mana,
                                  source.get_status('变硬').duration), (6, 0, 2))
            hp = []
            for original in (upper, lower):
                foe = world.get_unit(original.unit_id)
                self.advance(world, foe)
                self.play(world, self.attack(foe, source))
                hp.append(source.current_hp)
            if source.alive:
                self.advance(world, source)
                self.assertEqual((source.stat('defense'), source.get_status('变硬').duration), (6, 1))
                self.advance(world, source)
                self.assertEqual((source.stat('defense'), source.get_status('变硬')), (5, None))
            return dict(hp=hp, alive=source.alive)

        hand = self.skill(owner, 'harden')
        expected = settle(board, hand)
        skipped = settle(self.restore(), None)
        self.assertEqual(expected, dict(hp=[0.5, 0.25], alive=True))
        self.assertEqual(skipped, dict(hp=[0.25, 0], alive=False))
        trial = self.restore()
        choice, _, _ = self.standard(trial, trial.get_unit(owner.unit_id))
        self.outcome(manual=hand, manual_result=expected, no_harden=skipped, standard=choice)
        actual = settle(trial, choice)
        self.assertEqual(actual, expected)
        self.outcome(manual=hand, manual_result=expected, no_harden=skipped,
                     standard=choice, standard_result=actual)

    def knockback_shields_and_opens_a_real_split_landing(self):
        owner, rival = create_hero('excel_r197', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (rival, 8, 4)], (rival, owner))
        owner.current_hp, owner.current_mana = 0.25, 1
        rival.base_stats.attack, rival.base_stats.attack_range = 8, 1
        anchor, pushed = Position(8, 4), Position(9, 3)
        open_cells = set(board.unit_cells(owner)) | {pushed}
        open_cells |= {anchor.offset(dx, dy) for dx in range(2) for dy in range(2)}
        board.blocked_cells.update((x, y) for x in range(2, 11) for y in range(2, 11)
                                   if Position(x, y) not in open_cells)
        self.assertEqual(owner.total_shields(), 0)
        self.assertFalse(owner.get_skill('summon_medium_stone').available_cells(board, owner))
        incoming = self.attack(rival, owner)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        reactions = board.reaction_snapshot_for(owner)['actions']
        self.assertIn('knockback', {option['action_code'] for option in reactions})
        self.assertEqual(owner.get_skill('knockback').chain_speed, 2)
        self.save_board(board, owner, '攻8普攻的真实连锁窗口。攻击者占据唯一中石锚点，震开可向外推走并让新盾挡伤')

        def settle(world, command):
            self.assertEqual((command.get('type'), command.get('action_code'), command.get('unit_id')),
                             ('chain_react', 'knockback', owner.unit_id))
            source, enemy = world.get_unit(owner.unit_id), world.get_unit(rival.unit_id)
            self.play(world, command)
            children = self.spawned(world, source, 'medium_stone')
            result = dict(hp=source.current_hp, mana=source.current_mana, shields=source.total_shields(),
                          attacker=enemy.position.to_dict(), children=[child.position.to_dict() for child in children])
            self.assertEqual(result, dict(hp=0.25, mana=0, shields=0, attacker=pushed.to_dict(),
                                          children=[anchor.to_dict()]))
            return result

        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(owner.unit_id, skipped.units)
        hand = dict(type='chain_react', unit_id=owner.unit_id, action_code='knockback')
        expected = settle(board, hand)
        trial = self.restore()
        restored = trial.get_unit(owner.unit_id)
        choice = ai.choose_chain_reaction(trial, restored, trial.reaction_snapshot_for(restored)['actions'], 'standard')
        self.outcome(incoming=incoming, manual=hand, manual_result=expected,
                     skip_survived=False, standard=choice)
        self.assertIsNotNone(choice)
        actual = settle(trial, choice)
        self.assertEqual(actual, expected)
        self.outcome(incoming=incoming, manual=hand, manual_result=expected, skip_survived=False,
                     standard=choice, standard_result=actual)

    def pierce_uses_the_outer_body_edge_for_two_kills(self):
        owner, near, far, witness = (create_hero(kind, side) for kind, side in (
            ('excel_r197', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 5, 5), (near, 8, 6), (far, 9, 6), (witness, 8, 8)],
                           (owner, near, far, witness))
        owner.current_mana = 1.5
        for foe in (near, far, witness):
            foe.current_mana = 0
            foe.base_stats.defense = 2
        near.current_hp = far.current_hp = 0.25
        self.assertEqual(len(board.unit_cells(owner)), 9)
        self.assertGreater(owner.position.distance_to(near.position), 1)
        self.assertTrue(board.unit_target_in_range_and_line(owner, near, owner.targeting_range()))
        self.assertFalse(board.unit_target_in_range_and_line(owner, far, owner.targeting_range()))
        hand = self.skill(owner, 'pierce', cells=[near.position.to_dict(), far.position.to_dict()])
        self.assertIsNotNone(board.build_queued_action(self.attack(owner, near)))
        self.assertTrue(owner.get_skill('summon_medium_stone').available_cells(board, owner))
        self.assertGreater(len(board.reachable_positions(owner, max_distance=1, use_movement_cost=True)), 0)
        self.save_board(board, owner, '大石3×3身体外沿有两名同线残血敌将，单次普攻只能破坏一名，两格穿刺可同时破坏')

        def finish(world, command):
            source, observer = world.get_unit(owner.unit_id), world.get_unit(witness.unit_id)
            protected_hp = observer.current_hp
            self.assertEqual((command.get('type'), command.get('unit_id'), command.get('skill_code')),
                             ('skill', source.unit_id, 'pierce'))
            queued = world.build_queued_action(command)
            self.assertCountEqual(queued.target_unit_ids, (near.unit_id, far.unit_id))
            self.play(world, command)
            self.assertTrue(all(target.unit_id not in world.units for target in (near, far)))
            self.assertEqual((source.current_mana, source.get_skill('pierce').uses_this_turn, observer.current_hp),
                             (0, 1, protected_hp))
            return dict(destroyed=[near.unit_id, far.unit_id], witness_hp=observer.current_hp, mana=source.current_mana)

        expected = finish(board, hand)
        ordinary = self.restore()
        source, target = ordinary.get_unit(owner.unit_id), ordinary.get_unit(near.unit_id)
        self.play(ordinary, self.attack(source, target))
        self.assertNotIn(near.unit_id, ordinary.units)
        self.assertEqual(ordinary.get_unit(far.unit_id).current_hp, 0.25)
        trial = self.restore()
        choice, _, _ = self.standard(trial, trial.get_unit(owner.unit_id))
        self.outcome(manual=hand, manual_result=expected, ordinary_attack_destroyed=[near.unit_id], standard=choice)
        actual = finish(trial, choice)
        self.assertEqual(actual, expected)
        self.outcome(manual=hand, manual_result=expected, ordinary_attack_destroyed=[near.unit_id],
                     standard=choice, standard_result=actual)
