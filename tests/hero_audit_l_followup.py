"""Follow-up decisions and destruction controls for R151."""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_l_shared import LShared
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class LFollowup(LShared):
    def no_growth_from_ally_or_summon(self):
        actor = create_hero('excel_r151', 1)
        ally, summoner, summon = (create_hero('bard', side) for side in (1, 2, 2))
        summon.is_summon = True
        summon.summoner_id = summoner.unit_id
        battle = self.make_board([(actor, 4, 4), (ally, 5, 4), (summon, 4, 5), (summoner, 8, 4)],
                                 (actor, ally, summoner))
        speed = actor.stat('speed')
        actor.current_mana = actor.max_mana() - 0.5
        for target in (summon, ally):
            target.current_hp = 0.125
            battle.perform_action({'type': 'attack', 'unit_id': actor.unit_id, 'target_unit_id': target.unit_id})
            self.settle(battle)
            self.assertNotIn(target.unit_id, battle.units)
            self.assertEqual(actor.stat('speed'), speed)
            self.assertEqual(actor.current_mana, actor.max_mana())

    def second_attack_after_bonus_move(self):
        actor = create_hero('excel_r151', 1)
        decoy, target = (create_hero('bard', 2) for _ in range(2))
        decoy.is_summon = True
        decoy.is_clone = True
        decoy.current_hp = target.current_hp = 0.125
        battle = self.make_board([(actor, 3, 4), (decoy, 5, 4), (target, 7, 4)], (actor, target))
        battle.add_unit(create_hero('elite_soldier', 2), core.Position(14, 15))
        actor.current_mana = 0
        speed = actor.stat('speed')
        first_move = {'type': 'move', 'unit_id': actor.unit_id, 'x': 4, 'y': 4}
        followup_move = {'type': 'move', 'unit_id': actor.unit_id, 'x': 6, 'y': 4}
        battle.perform_action(first_move)
        self.settle(battle)
        with self.assertRaises(core.ActionError):
            battle.perform_action(followup_move)
        battle.perform_action({'type': 'attack', 'unit_id': actor.unit_id, 'target_unit_id': decoy.unit_id})
        self.settle(battle)
        self.assertNotIn(decoy.unit_id, battle.units)
        self.assertEqual((actor.current_mana, actor.stat('speed')), (0, speed))
        self.save_board(battle, actor, '普攻打破分身没有实伤或击破收益，但可用连击机动走到下一残血敌人')

        outcome = {}
        for mode in ('manual', 'standard'):
            board = self.restore_board()
            source = board.get_unit(actor.unit_id)
            movement = followup_move if mode == 'manual' else self.free_turn_choice(board)
            outcome[mode] = {'move': movement}
            atomic_json(Path('outcome.json'), outcome)
            self.assertEqual(movement.get('type'), 'move')
            board.perform_action(movement)
            self.settle(board)
            self.assertEqual(source.normal_move_actions_used, 2)
            self.assertIn(target.unit_id, board.basic_attack_target_ids_for_payload(source))
            second = {'type': 'attack', 'unit_id': source.unit_id, 'target_unit_id': target.unit_id}
            if mode == 'standard':
                second = self.free_turn_choice(board)
            outcome[mode]['attack'] = second
            atomic_json(Path('outcome.json'), outcome)
            self.assertEqual((second.get('type'), second.get('target_unit_id')), ('attack', target.unit_id))
            board.perform_action(second)
            self.settle(board)
            self.assertNotIn(target.unit_id, board.units)
            self.assertEqual((source.attacks_used, source.current_mana, source.stat('speed')), (2, 2, speed + 1))
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            self.assertEqual((source.stat('speed'), source.attacks_used), (speed + 1, 0))

    @staticmethod
    def free_turn_choice(battle):
        return ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')[0]

    def free_team_pierce(self):
        actor = create_hero('excel_r151', 1)
        first, second = (create_hero('bard', 2) for _ in range(2))
        sponsors = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        battle = self.make_board([(actor, 5, 5), (first, 6, 5), (second, 7, 5),
                                  *((unit, 2 + index * 3, 9) for index, unit in enumerate(sponsors))],
                                 (actor, first, second, *sponsors))
        details = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                   for unit in sponsors}
        roster = [SimpleNamespace(code=unit.hero_code) for unit in sponsors]

        def sword_tier(group):
            return next(entry for entry in synergy_counts(group, details)
                        if (entry['category'], entry['name']) == ('role', '剑士'))

        code = 'chess_synergy_pierce'
        self.assertEqual((sword_tier(roster[:2])['tier'], sword_tier(roster)['tier']), (0, 1))
        self.assertNotIn(code, actor.skill_map())
        field = SynergyField({1: [sword_tier(roster)]})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        self.assertIn(code, actor.skill_map())
        self.assertNotIn(code, first.skill_map())
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.get_skill('red_spear').cooldown_remaining = 1
        actor.get_skill('cursed_gold_spear').uses_this_battle = 1
        actor.current_mana = actor.max_mana()
        first.current_hp = second.current_hp = 0.125
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': code,
                'cells': [first.position.to_dict(), second.position.to_dict()]}

        def play(board, choice):
            source = board.get_unit(actor.unit_id)
            self.assertEqual(source.get_skill(code).mana_cost, 0)
            board.perform_action(choice)
            self.settle(board)
            self.assertNotIn(first.unit_id, board.units)
            self.assertNotIn(second.unit_id, board.units)
            self.assertEqual((source.current_mana, source.get_skill(code).uses_this_turn), (source.max_mana(), 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            self.assertTrue(source.get_skill(code).can_use(board, source, cast)[0])
            return dict(removed=[first.unit_id, second.unit_id], mana=source.current_mana)

        self.compare(battle, actor, '剑士羁绊提供免费穿刺，双枪不可用且普攻已用，线上有两名残血', cast, play)
