"""Swordsman synergy grants Rose a real free Pierce in an eligible battle."""
from types import SimpleNamespace

from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class RoseSynergy(GoldHornAudit):
    compare = GreatGodChoices.compare

    def granted_pierce_free_choice(self):
        rose = create_hero('excel_r155', 1)
        sponsors = [create_hero(code, 1) for code in ('excel_r047', 'excel_r055')]
        enemies = [create_hero('bard', 2) for _ in range(2)]
        battle = self.make_board([(rose, 5, 5), (sponsors[0], 2, 9), (sponsors[1], 5, 9),
                                 (enemies[0], 6, 5), (enemies[1], 7, 5)],
                                 (rose, *enemies, *sponsors))
        swords = [rose, *sponsors]
        tags = {unit.hero_code: {'role': unit.role, 'race': unit.race, 'attribute': unit.attribute}
                for unit in swords}
        roster = [SimpleNamespace(code=unit.hero_code) for unit in swords]

        def sword_tier(group):
            return next(entry for entry in synergy_counts(group, tags)
                        if (entry['category'], entry['name']) == ('role', '剑士'))

        code = 'chess_synergy_pierce'
        self.assertEqual((sword_tier(roster[:2])['tier'], sword_tier(roster)['tier']), (0, 1))
        self.assertNotIn(code, rose.skill_map())
        field = SynergyField({1: [sword_tier(roster)]})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        self.assertIn(code, rose.skill_map())
        self.assertNotIn(code, enemies[0].skill_map())
        rose.current_mana = 0
        rose.attacks_used = rose.attack_actions_per_turn()
        rose.normal_move_actions_used = rose.normal_move_actions_per_turn()
        gun = rose.get_skill('machine_gun')
        gun.sync_turn_scope(battle)
        gun.uses_this_turn = 1
        rose.get_skill('chainsaw_storm').uses_this_battle = 1
        for enemy in enemies:
            enemy.current_hp = 0.125
        cast = dict(type='skill', unit_id=rose.unit_id, skill_code=code,
                    cells=[enemy.position.to_dict() for enemy in enemies])

        def play(board, action):
            actor = board.get_unit(rose.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertTrue(all(enemy.unit_id not in board.units for enemy in enemies))
            skill = actor.get_skill(code)
            self.assertEqual((actor.current_mana, skill.uses_this_turn), (0, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, actor)
            self.assertTrue(skill.can_use(board, actor, cast)[0])
            return dict(defeated=[enemy.unit_id for enemy in enemies], mana=actor.current_mana)

        self.compare(battle, rose, '三名己方剑士实际激活一级羁绊，玫瑰零魔时能用免费穿刺双杀', cast, play)
