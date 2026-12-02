"""Thirty-unit boards for Lev's full selection and the allied Swordsman grant."""

from types import SimpleNamespace

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.battle_dance_lev import BattleDanceField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class LevOpportunity(GreatGodChoices):
    def competing_actions(self):
        lev, near, across, flank = (create_hero(code, side) for code, side in (
            ('excel_r157', 1), ('bard', 2), ('elite_soldier', 2), ('bard', 2)))
        battle = self.make_board([(lev, 6, 6), (near, 7, 6), (across, 9, 6), (flank, 6, 8)],
                                 (lev, near, across, flank))
        dance = lev.get_skill('battle_dance')
        area = [core.Position(x, y) for x in range(4, 10) for y in range(4, 10)]
        lev.current_mana = 5
        battle.perform_action(dict(type='skill', unit_id=lev.unit_id, skill_code=dance.code,
                                   cells=[cell.to_dict() for cell in area]))
        self.settle(battle)
        self.assertTrue(any(isinstance(effect, BattleDanceField) and effect.cells == frozenset(area)
                            for effect in battle.field_effects))
        self.assertIs(battle.current_turn_unit(), lev)
        self.assertIsNone(battle.pending_chain)
        self.assertIsNone(battle.pending_damage_choice)
        self.assertEqual(len(battle.all_units()), 30)
        expected = {'battle_dance', 'prelude', 'jupiter', 'remote_pierce',
                    'chain_pull', 'remote_dragon_breath'}
        self.assertEqual(set(lev.skill_map()), expected | {'protection'})
        self.assertLessEqual(expected, {entry['code'] for entry in battle.action_snapshot_for(lev)['actions']})
        self.save_board(battle, lev, '已真实释放舞曲且仍为列夫本人轮，六项主动可用，舞曲中有三名敌军')

    def free_team_pierce(self):
        lev = create_hero('excel_r157', 1)
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        targets = [create_hero('bard', 2) for _ in range(2)]
        placements = [(lev, 5, 5), (targets[0], 6, 5), (targets[1], 7, 5)]
        placements.extend((unit, 2 + index * 3, 9) for index, unit in enumerate(swords))
        battle = self.make_board(placements, (lev, *targets, *swords))
        code = 'chess_synergy_pierce'
        roster = [SimpleNamespace(code=unit.hero_code) for unit in swords]
        tags = {unit.hero_code: {'role': unit.role, 'race': unit.race, 'attribute': unit.attribute}
                for unit in swords}

        def tier(group):
            return next(entry for entry in synergy_counts(group, tags)
                        if (entry['category'], entry['name']) == ('role', '剑士'))

        self.assertEqual((tier(roster[:2])['tier'], tier(roster)['tier']), (0, 1))
        self.assertNotIn(code, lev.skill_map())
        field = SynergyField({1: [tier(roster)]})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        self.assertIn(code, lev.skill_map())
        self.assertNotIn(code, targets[0].skill_map())
        lev.current_mana = 0
        lev.attacks_used = lev.attack_actions_per_turn()
        lev.normal_move_actions_used = lev.normal_move_actions_per_turn()
        for target in targets:
            target.current_hp = 0.125
        cast = dict(type='skill', unit_id=lev.unit_id, skill_code=code,
                    cells=[unit.position.to_dict() for unit in targets])

        def play(board, action):
            source = board.get_unit(lev.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertTrue(all(target.unit_id not in board.units for target in targets))
            skill = source.get_skill(code)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            self.advance(board, source)
            self.assertTrue(skill.can_use(board, source, cast)[0])
            return dict(defeated=[target.unit_id for target in targets], mana=source.current_mana)

        self.compare(battle, lev, '列夫没有舞曲且已用普攻和普通移动，剑士羁绊的免费穿刺可立即双击破',
                     cast, play)
