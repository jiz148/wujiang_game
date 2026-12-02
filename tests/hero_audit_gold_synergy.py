"""Check the historical shared pierce on 地狱的金角."""

from types import SimpleNamespace

from hero_audit_gold_choices import GoldHornChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class GoldHornSynergy(GoldHornChoices):
    def team_pierce_choice(self):
        gold = create_hero('excel_r148', 1)
        first, second, decoy = (create_hero('elite_soldier', 2) for _ in range(3))
        sponsors = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        for actor in (first, second, decoy):
            actor.max_health = actor.current_hp = 16
            actor.base_stats.defense = 1
        battle = self.make_board([(gold, 5, 5), (first, 6, 5), (second, 7, 5), (decoy, 4, 5),
                                 *((unit, 2 + index * 3, 9) for index, unit in enumerate(sponsors))],
                                 (gold, first, second, decoy, *sponsors))
        self.settle(battle)
        roster = [SimpleNamespace(code=unit.hero_code) for unit in sponsors]
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                for unit in sponsors}

        def swords(group):
            return next(entry for entry in synergy_counts(group, tags)
                        if (entry['category'], entry['name']) == ('role', '剑士'))

        self.assertEqual(swords(roster[:2])['tier'], 0)
        self.assertEqual(swords(roster)['tier'], 1)
        code = 'chess_synergy_pierce'
        self.assertNotIn(code, gold.skill_map())
        field = SynergyField({1: [swords(roster)]})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        self.assertIn(code, gold.skill_map())
        self.assertNotIn(code, first.skill_map())
        self.assertEqual(gold.role, '狂战')
        battle.perform_action(dict(type='attack', unit_id=gold.unit_id, target_unit_id=decoy.unit_id))
        self.settle(battle)
        self.assertEqual(gold.attacks_used, 1)
        first.current_hp = second.current_hp = 0.25
        gold.current_mana = 1
        cast = dict(type='skill', unit_id=gold.unit_id, skill_code=code,
                    cells=[first.position.to_dict(), second.position.to_dict()])

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            actor = board.get_unit(gold.unit_id)
            self.assertNotIn(first.unit_id, board.units)
            self.assertNotIn(second.unit_id, board.units)
            self.assertEqual(actor.current_mana, 1)
            self.assertEqual(actor.get_skill(code).uses_this_turn, 1)
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, actor)
            self.assertTrue(actor.get_skill(code).can_use(board, actor, cast)[0])
            return dict(defeated=[first.unit_id, second.unit_id], mana=actor.current_mana)

        self.compare(battle, gold, '狂战金角受同侧剑士羁绊授予穿刺，已普攻，可免费击破原线两敌', cast, play)
