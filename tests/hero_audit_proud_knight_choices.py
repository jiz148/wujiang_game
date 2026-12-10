"""R200 signed 30-unit comparisons using actual mounts, rolls and pulls."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.proud_knight import HolyWarhorse, SteelHorse
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json

Position = core.Position


class ProudKnightChoices(MirrorCommonAudit):
    def board(self, pieces, order, *, initial_units=30):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.chess_rng = random.Random(seed)
        battle.fast_ai_simulation = False
        battle.record_live_visual_events = False
        for unit, x, y in pieces:
            battle.add_unit(unit, Position(x, y))
        for index in range(initial_units - len(battle.all_units())):
            battle.add_unit(create_hero('bard', 1), Position(1 + index % 13, 12 + index // 13))
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        self.assertEqual(len(battle.all_units()), initial_units)
        return battle

    @staticmethod
    def chosen(world):
        action, _ = ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), 'standard')
        return action

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(actor, cell):
        return dict(type='move', unit_id=actor.unit_id, **cell.to_dict())

    @staticmethod
    def horses(world, owner, hero_code):
        return [unit for unit in world.all_units() if unit.hero_code == hero_code and unit.summoner_id == owner.unit_id]

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def assert_cast(self, payload, actor, code):
        self.assertEqual((payload.get('type'), payload.get('unit_id'), payload.get('skill_code')),
                         ('skill', actor.unit_id, code))

    def standard_remounts_after_a_real_destroyed_steel_horse(self):
        owner, hostile = create_hero('excel_r200', 1), create_hero('bard', 2)
        board = self.board([(owner, 4, 4), (hostile, 8, 4)], (hostile, owner), initial_units=31)
        original = board.mounted_unit_for(owner)
        self.assertIsNotNone(original)
        self.assertEqual(original.hero_code, SteelHorse.hero_code)
        self.assertEqual(len(board.unit_cells(original)), 2)
        original.current_hp = owner.current_hp = 0.125
        hostile.base_stats.attack = 8
        hostile.current_mana = owner.current_mana = 0
        self.play(board, self.attack(hostile, original))
        self.assertNotIn(original.unit_id, board.units)
        self.assertIsNone(board.mounted_unit_for(owner))
        self.assertEqual((owner.current_hp, len(board.all_units())), (0.125, 30))
        self.advance(board, owner)
        owner.current_mana = 0
        self.assertFalse(owner.get_skill('proud_steel_horse').can_use(board, owner)[0])
        self.advance(board, owner)
        owner.current_mana = 0
        self.assertTrue(owner.get_skill('proud_steel_horse').can_use(board, owner)[0])
        self.save_board(board, owner, '开局钢铁马在正式敌方普攻中被击破。骑士尚剩0.125血，可0魔召回并重新挡住下一次同方向敌袭。')
        hand = self.skill(owner, 'proud_steel_horse')

        def finish(world, payload):
            rider, attacker = world.get_unit(owner.unit_id), world.get_unit(hostile.unit_id)
            self.assert_cast(payload, rider, 'proud_steel_horse')
            self.play(world, payload)
            replacement, = self.horses(world, rider, SteelHorse.hero_code)
            self.assertNotEqual(replacement.unit_id, original.unit_id)
            self.assertIs(world.mounted_unit_for(rider), replacement)
            self.assertIs(world.rider_for(replacement), rider)
            self.assertEqual((rider.current_mana, len(world.unit_cells(replacement))), (0, 2))
            self.assertFalse(rider.get_skill('proud_steel_horse').can_use(world, rider)[0])
            self.advance(world, attacker)
            self.play(world, self.attack(attacker, rider))
            self.assertEqual(rider.current_hp, 0.125)
            self.assertIn(rider.unit_id, world.units)
            return dict(steel_horse=replacement.unit_id, owner_hp=rider.current_hp, mana_paid=0,
                        steel_horse_survived=replacement.unit_id in world.units)

        expected = finish(board, hand)
        unmounted = self.restore()
        rider, attacker = unmounted.get_unit(owner.unit_id), unmounted.get_unit(hostile.unit_id)
        self.advance(unmounted, attacker)
        self.play(unmounted, self.attack(attacker, rider))
        self.assertNotIn(owner.unit_id, unmounted.units)
        trial = self.restore()
        choice = self.chosen(trial)
        self.evidence(manual=hand, manual_result=expected, standard=choice, hold_survived=False)
        actual = finish(trial, choice)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=choice,
                      standard_result=actual, hold_survived=False)

    def conquest_selects_the_real_pull_over_a_longer_blocked_line(self):
        owner, open_foe, blocked_foe = (create_hero(code, side) for code, side in (
            ('excel_r200', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 4, 4), (open_foe, 0, 4), (blocked_foe, 12, 4)],
                           (owner, open_foe, blocked_foe))
        owner.current_mana = open_foe.current_mana = blocked_foe.current_mana = 0
        horse_call = owner.get_skill('proud_holy_warhorse')
        random.seed(0)
        self.play(board, self.skill(owner, horse_call.code, choice_code='mana', x=4, y=3))
        self.assertFalse(self.horses(board, owner, HolyWarhorse.hero_code))
        self.assertEqual(horse_call.uses_this_turn, 1)
        self.assertFalse(horse_call.can_use(board, owner)[0])
        open_foe.current_hp, open_foe.base_stats.defense, open_foe.shields = 0.125, 1, 1
        board.blocked_cells.add((11, 4))
        code = 'proud_heaven_conquest'
        self.assertCountEqual(owner.get_skill(code).preview(board, owner)['target_unit_ids'],
                              [open_foe.unit_id, blocked_foe.unit_id])
        self.assertLess(board.distance_between_units(owner, open_foe), board.distance_between_units(owner, blocked_foe))
        self.save_board(board, owner, '神圣战骑已实际施放且首币反面。左侧近敌可穿盾拉至本体范1后收割，右侧远敌只隔一格硬墙便无法移动。')
        preferred = self.skill(owner, code, target_unit_id=open_foe.unit_id)
        wasted = self.skill(owner, code, target_unit_id=blocked_foe.unit_id)

        def pull_and_finish(world, command):
            source, victim = world.get_unit(owner.unit_id), world.get_unit(open_foe.unit_id)
            self.assert_cast(command, source, code)
            self.assertEqual(command.get('target_unit_id'), victim.unit_id)
            self.play(world, command)
            self.assertEqual((victim.position, victim.total_shields(), victim.current_hp), (Position(3, 4), 0, 0.125))
            self.assertEqual(source.get_skill(code).uses_this_battle, 1)
            self.assertIn(victim.unit_id, world.basic_attack_target_ids_for_payload(source))
            landing = victim.position.to_dict()
            self.play(world, self.attack(source, victim))
            self.assertNotIn(victim.unit_id, world.units)
            return dict(victim=victim.unit_id, pulled_to=landing, hp=source.current_hp, mana=source.current_mana,
                        defense=source.stat('defense'), conquest_uses_after_kill=source.get_skill(code).uses_this_battle)

        expected = pull_and_finish(board, preferred)
        obstruction = self.restore()
        self.play(obstruction, wasted)
        stopped = obstruction.get_unit(blocked_foe.unit_id)
        self.assertEqual(stopped.position, Position(12, 4))
        self.assertEqual(obstruction.get_unit(owner.unit_id).get_skill(code).uses_this_battle, 1)
        trial = self.restore()
        choice = self.chosen(trial)
        self.evidence(manual=preferred, manual_result=expected, blocked_control=wasted,
                      blocked_result=stopped.position.to_dict(), standard=choice)
        actual = pull_and_finish(trial, choice)
        self.assertEqual(actual, expected)
        self.evidence(manual=preferred, manual_result=expected, blocked_control=wasted,
                      blocked_result=stopped.position.to_dict(), standard=choice, standard_result=actual)

    def warhorse_pays_for_a_live_forward_route_and_holds_when_boxed(self):
        owner, foe = create_hero('excel_r200', 1), create_hero('bard', 2)
        board = self.board([(owner, 4, 4), (foe, 11, 5)], (owner, foe))
        owner.current_mana = foe.current_mana = 0
        foe.current_hp, foe.base_stats.defense = 0.125, 1
        front, rear = Position(5, 4), Position(3, 4)
        initial_mount = board.mounted_unit_for(owner)
        fixed = set(board.unit_cells(initial_mount)) | {front, rear}
        board.blocked_cells.update((x, y) for x in range(3, 6) for y in range(3, 6)
                                   if Position(x, y) not in fixed)
        summons = owner.get_skill('proud_holy_warhorse')
        self.assertCountEqual(summons.positions(board, owner), [front, rear])
        self.assertFalse(owner.get_skill('proud_heaven_conquest').can_use(board, owner)[0])
        random.seed(1)
        self.save_board(board, owner, '两个不同战骑落点。后格下轮仍不能接敌，前格实际可用速5追上。固定合法公开硬币一正一反。')
        code = 'proud_holy_warhorse'
        win_front = self.skill(owner, code, choice_code='mana', cells=[front.to_dict()])
        wrong_rear = self.skill(owner, code, choice_code='mana', cells=[rear.to_dict()])

        def finish(world, action):
            source, target = world.get_unit(owner.unit_id), world.get_unit(foe.unit_id)
            self.assert_cast(action, source, code)
            self.assertEqual(action.get('choice_code'), 'mana')
            previous_cap, previous_defense = source.max_mana(), source.stat('defense')
            self.play(world, action)
            horse, = self.horses(world, source, HolyWarhorse.hero_code)
            location = horse.position.to_dict()
            self.assertFalse(horse.turn_ready)
            self.assertEqual((source.max_mana(), source.current_mana,
                              source.get_skill(code).uses_this_turn), (previous_cap - 1, 0, 1))
            self.assertIsNot(world.mounted_unit_for(source), horse)
            self.assertTrue(any('神圣战骑正面' in msg for msg in world.logs))
            self.advance(world, source)
            self.assertTrue(horse.turn_ready)
            options = world.reachable_positions(horse, max_distance=horse.normal_move_distance(), use_movement_cost=True)
            reachable = sorted((cell for cell in options if cell.distance_to(target.position) == 1),
                               key=lambda cell: (cell.y, cell.x))
            follow = None
            if reachable:
                move = self.move(horse, reachable[0])
                self.play(world, move)
                strike = self.attack(horse, target)
                self.play(world, strike)
                follow = [move, strike]
            self.assertEqual(source.stat('defense'), previous_defense)
            return dict(landing=location, mana_cap=source.max_mana(), follow=follow,
                        enemy_defeated=target.unit_id not in world.units, horse=horse.unit_id,
                        legal_endings=len(options))

        def box_both_landing_cells(world):
            for pocket in (front, rear):
                world.blocked_cells.update((cell.x, cell.y) for cell in world.neighbors(pocket)
                                           if cell not in fixed)

        expected = finish(board, win_front)
        inferior = finish(self.restore(), wrong_rear)
        self.assertEqual((expected['enemy_defeated'], inferior['enemy_defeated']), (True, False))
        trial = self.restore()
        before_roll = random.getstate()
        preferred = self.chosen(trial)
        self.assertEqual(random.getstate(), before_roll)
        self.evidence(hand=expected, inferior_landing=inferior, standard=preferred)
        actual = finish(trial, preferred)

        wasted = self.restore()
        box_both_landing_cells(wasted)
        source = wasted.get_unit(owner.unit_id)
        self.assertCountEqual(source.get_skill(code).positions(wasted, source), [front, rear])
        trapped = finish(wasted, win_front)
        self.assertEqual((trapped['enemy_defeated'], trapped['legal_endings']), (False, 0))
        hold = self.restore()
        box_both_landing_cells(hold)
        source = hold.get_unit(owner.unit_id)
        before_cap = source.max_mana()
        preserved = self.chosen(hold)
        self.evidence(hand=expected, inferior_landing=inferior, standard=preferred, standard_result=actual,
                      boxed_paid=trapped, boxed_standard=preserved)
        self.assertEqual(actual, expected)
        self.assertNotEqual(preserved.get('skill_code'), code)
        self.play(hold, preserved)
        self.assertEqual((source.max_mana(), self.horses(hold, source, HolyWarhorse.hero_code)), (before_cap, []))
        self.evidence(hand=expected, inferior_landing=inferior, standard=preferred, standard_result=actual,
                      boxed_paid=trapped, boxed_standard=preserved, boxed_mana_cap=source.max_mana())
