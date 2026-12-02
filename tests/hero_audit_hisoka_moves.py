"""Hisoka's inherited movement and answered Thread rule in formal battles."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class HisokaMoves(GoldHornAudit):
    compare = GreatGodChoices.compare

    @staticmethod
    def spend_prior_controls(battle, actor, *, keep_thread=False):
        # These pressure boards start after the other single-use controls were spent.
        codes = ('hisoka_stick', 'hisoka_poker_bomb', 'hisoka_naraka')
        for code in codes if keep_thread else (*codes, 'hisoka_thread'):
            skill = actor.get_skill(code)
            skill.sync_turn_scope(battle)
            skill.uses_this_turn = 1
        actor.get_skill('hisoka_circus_mirage').cooldown_remaining = 1

    def haste_free_choice(self):
        actor, enemy = create_hero('excel_r156', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 4, 5), (enemy, 13, 5)], (actor, enemy))
        self.assertIn('shensu', {skill.code for skill in actor.skills})
        self.spend_prior_controls(battle, actor)
        actor.current_mana, enemy.current_hp = 2, 0.25
        enemy.base_stats.defense = 1
        origin, speed = actor.position, actor.normal_move_distance()
        # Every straight 3-cell landing is unavailable, but a bent walking path remains.
        battle.blocked_cells.update((4 + dx, 5 + dy) for dx in (-3, 0, 3) for dy in (-3, 0, 3) if dx or dy)
        self.assertFalse(actor.get_skill('fly_leap').preview(battle, actor)['cells'])
        landing = core.Position(10, 5)
        self.assertGreater(origin.distance_to(enemy.position), speed + actor.targeting_range())
        self.assertEqual(origin.distance_to(landing), speed + 3)
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'shensu'}
        move = {'type': 'move', 'unit_id': actor.unit_id, **landing.to_dict()}
        with self.assertRaises(core.ActionError):
            battle.perform_action(move)

        def play(board, choice):
            source = board.get_unit(actor.unit_id)
            board.perform_action(choice)
            self.settle(board)
            skill = source.get_skill('shensu')
            self.assertEqual((source.current_mana, source.position, source.normal_move_actions_used), (1, origin, 0))
            self.assertEqual(source.normal_move_distance(), speed + 3)
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1, 1))
            board.perform_action(move)
            self.settle(board)
            self.assertEqual((source.position, source.normal_move_distance()), (landing, speed))
            self.assertFalse(source.has_status('神速'))
            board.perform_action({'type': 'attack', 'unit_id': source.unit_id, 'target_unit_id': enemy.unit_id})
            self.settle(board)
            self.assertNotIn(enemy.unit_id, board.units)
            return dict(landing=landing.to_dict(), defeated=enemy.unit_id, mana=source.current_mana)

        self.compare(battle, actor, '九格外残血敌将；直飞落格受阻，神速可借弯路走六格后普攻击破', cast, play)

    def fly_leap_free_choice(self):
        actor = create_hero('excel_r156', 1)
        ally, enemy = create_hero('elite_soldier', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 5, 5), (ally, 6, 5), (enemy, 11, 5)], (actor, enemy, ally))
        self.assertIn('fly_leap', {skill.code for skill in actor.skills})
        self.spend_prior_controls(battle, actor)
        actor.current_mana, enemy.current_hp = 1, 0.25
        enemy.base_stats.defense = 1
        battle.blocked_cells.add((4, 5))
        battle.blocked_cells.update((x, y) for x in range(4, 10) for y in (4, 6))
        ordinary = battle.reachable_positions(actor, max_distance=actor.normal_move_distance() + 3, use_movement_cost=True)
        self.assertTrue(all(cell.distance_to(enemy.position) > actor.targeting_range() for cell in ordinary))
        landing = core.Position(8, 5)
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'fly_leap', **landing.to_dict()}
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast | {'x': 7})
        self.assertEqual((actor.position, actor.current_mana), (core.Position(5, 5), 1))

        def play(board, choice):
            source = board.get_unit(actor.unit_id)
            board.perform_action(choice)
            self.settle(board)
            skill = source.get_skill('fly_leap')
            self.assertEqual((source.position, source.current_mana, skill.uses_this_turn), (landing, 0, 1))
            self.assertEqual(board.get_unit(ally.unit_id).position, core.Position(6, 5))
            source.current_mana = 1
            with self.assertRaises(core.ActionError):
                board.perform_action(cast | {'x': 11})
            self.assertEqual((source.position, source.current_mana, skill.uses_this_turn), (landing, 1, 1))
            board.perform_action({'type': 'attack', 'unit_id': source.unit_id, 'target_unit_id': enemy.unit_id})
            self.settle(board)
            self.assertNotIn(enemy.unit_id, board.units)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            board.perform_action(cast | {'x': 11})
            self.settle(board)
            self.assertEqual((source.position, source.current_mana, skill.uses_this_turn), (core.Position(11, 5), 0, 1))
            return dict(landing=landing.to_dict(), defeated=enemy.unit_id, second_landing=source.position.to_dict())

        self.compare(battle, actor, '友军堵住窄道，神速也走不过；飞跃三格越友军后可在范3击破', cast, play)

    @staticmethod
    def thread(actor, target, steps):
        return {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'hisoka_thread',
                'target_unit_id': target.unit_id, 'path': [cell.to_dict() for cell in steps]}

    def thread_free_choice(self):
        actor, enemy = create_hero('excel_r156', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 3, 5), (enemy, 6, 5)], (actor, enemy))
        actor.current_mana = 0
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        self.spend_prior_controls(battle, actor, keep_thread=True)
        start, hp = enemy.position, enemy.current_hp
        steps = [core.Position(5, 5), core.Position(4, 4), core.Position(4, 5)]
        floor = {actor.position, start, *steps}
        battle.blocked_cells.update((x, y) for x in range(3, 8) for y in range(3, 8) if core.Position(x, y) not in floor)
        cast = self.thread(actor, enemy, steps)
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.thread(actor, enemy, steps[:2]))
        self.assertEqual((enemy.position, enemy.current_hp, actor.current_mana), (start, hp, 0))

        def play(board, choice):
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            skill = source.get_skill('hisoka_thread')
            chosen_steps = [core.Position(cell['x'], cell['y']) for cell in choice['path']]
            self.assertEqual((choice['target_unit_id'], len(chosen_steps)), (target.unit_id, 3))
            self.assertTrue(all(a.distance_to(b) == 1 for a, b in zip([start, *chosen_steps], chosen_steps)))
            board.perform_action(choice)
            self.settle(board)
            self.assertEqual((target.position, target.current_hp, source.current_mana, skill.uses_this_turn),
                             (chosen_steps[-1], hp, 0, 1))
            self.assertEqual(source.position.distance_to(target.position), 1)
            back = self.thread(source, target, list(reversed([start, *chosen_steps[:-1]])))
            with self.assertRaises(core.ActionError):
                board.perform_action(back)
            self.assertEqual((target.position, source.current_mana), (chosen_steps[-1], 0))
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            board.perform_action(back)
            self.settle(board)
            self.assertEqual((target.position, target.current_hp, source.current_mana, skill.uses_this_turn), (start, hp, 0, 1))
            return dict(target=target.unit_id, distance_after_first=1, returned=start.to_dict(), mana=source.current_mana)

        self.compare(battle, actor, '攻动已用且零魔，两个等价的三步弯路线均可把敌将拉到身旁', cast, play)
        trapped = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        sealed = trapped.get_unit(enemy.unit_id)
        source = trapped.get_unit(actor.unit_id)
        trapped.blocked_cells.update((cell.x, cell.y) for cell in trapped.neighbors(sealed.position))
        self.assertFalse(trapped.reachable_positions(sealed, max_distance=3, use_movement_cost=True))
        with self.assertRaises(core.ActionError):
            trapped.perform_action(cast)
        self.assertEqual((sealed.position, sealed.current_hp, source.current_mana, source.get_skill('hisoka_thread').uses_this_turn),
                         (start, hp, 0, 0))

    def thread_rechecks_after_reaction(self):
        actor, reactor = create_hero('excel_r156', 1), create_hero('excel_r156', 2)
        battle = self.make_board([(actor, 5, 5), (reactor, 7, 5)], (actor, reactor))
        mana, hp = actor.current_mana, reactor.current_hp
        path = [core.Position(x, 5) for x in (8, 9, 10)]
        cast = self.thread(actor, reactor, path)
        skill = actor.get_skill('hisoka_thread')
        self.assertTrue(skill.can_use(battle, actor, cast)[0])
        battle.perform_action(cast)
        self.assertEqual(battle.pending_chain.current_unit_id(), reactor.unit_id)
        battle.perform_action({'type': 'chain_react', 'unit_id': reactor.unit_id,
                               'action_code': 'hisoka_reactive_move', 'x': 6, 'y': 5})
        self.settle(battle)
        self.assertEqual((reactor.position, reactor.current_hp, actor.current_mana, skill.uses_this_turn),
                         (core.Position(6, 5), hp, mana, 1))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.thread(actor, reactor, [core.Position(x, 5) for x in (7, 8, 9)]))
