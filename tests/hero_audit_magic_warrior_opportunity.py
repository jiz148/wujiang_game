"""A full decision and the independent Swordsman grant for Magic Warrior."""

from types import SimpleNamespace

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class MagicWarriorOpportunity(GreatGodChoices):
    @staticmethod
    def line_action(actor, code, positions):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code,
                    cells=[cell.to_dict() for cell in positions])

    def competing_actions(self):
        actor = create_hero('excel_r158', 1)
        enemies = [create_hero('bard', 2) for _ in range(3)]
        ally = create_hero('elite_soldier', 1)
        battle = self.make_board([(actor, 4, 5), (ally, 6, 6), (enemies[0], 5, 5),
                                  (enemies[1], 8, 5), (enemies[2], 12, 5)],
                                 (actor, *enemies, ally))
        actor.current_hp, actor.current_mana = 0.375, 3
        for enemy in enemies:
            enemy.current_hp = 0.25
        active = {'pierce', 'harden', 'martial_god_seal', 'hell_slash'}
        self.assertEqual(set(actor.skill_map()), active | {'protection'})
        self.assertEqual(len(battle.all_units()), 30)
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertIsNone(battle.pending_chain)
        self.assertIsNone(battle.pending_damage_choice)
        self.assertLessEqual(active, {entry['code'] for entry in battle.action_snapshot_for(actor)['actions']})
        self.save_board(battle, actor, '三十单位，魔战士受伤，四个主动均可竞争，三残血敌人位于同一地狱之斩长线')

    def free_team_pierce(self):
        actor = create_hero('excel_r158', 1)
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        foes = [create_hero('bard', 2) for _ in range(2)]
        placements = [(actor, 5, 5), (foes[0], 6, 5), (foes[1], 7, 5)]
        placements.extend((unit, 2 + index * 3, 9) for index, unit in enumerate(swords))
        battle = self.make_board(placements, (actor, *foes, *swords))
        code = 'chess_synergy_pierce'
        roster = [SimpleNamespace(code=unit.hero_code) for unit in swords]
        tags = {unit.hero_code: {'role': unit.role, 'race': unit.race, 'attribute': unit.attribute}
                for unit in swords}

        def tier(group):
            return next(entry for entry in synergy_counts(group, tags)
                        if (entry['category'], entry['name']) == ('role', '剑士'))

        self.assertEqual((tier(roster[:2])['tier'], tier(roster)['tier']), (0, 1))
        self.assertNotIn(code, actor.skill_map())
        field = SynergyField({1: [tier(roster)]})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        self.assertIn(code, actor.skill_map())
        self.assertNotIn(code, foes[0].skill_map())
        self.assertIsNot(actor.get_skill(code), actor.get_skill('pierce'))
        actor.get_skill('martial_god_seal').cooldown_remaining = 1
        actor.get_skill('hell_slash').uses_this_battle = 1
        actor.current_mana = 0
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        for foe in foes:
            foe.current_hp = 0.125
        cast = self.line_action(actor, code, [foe.position for foe in foes])

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertTrue(all(foe.unit_id not in board.units for foe in foes))
            skill = source.get_skill(code)
            self.assertEqual((source.current_mana, skill.uses_this_turn, source.get_skill('pierce').uses_this_turn),
                             (0, 1, 0))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            self.advance(board, source)
            self.assertTrue(skill.can_use(board, source, cast)[0])
            return dict(defeated=[foe.unit_id for foe in foes], mana=source.current_mana)

        self.compare(battle, actor, '原生穿刺不足魔，大招和印当前不可用，剑士羁绊的免费穿刺可双击破',
                     cast, play)
