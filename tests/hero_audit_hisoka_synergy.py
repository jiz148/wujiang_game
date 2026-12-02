"""An allied Swordsman team can grant free Pierce to Hisoka."""
from types import SimpleNamespace

from hero_audit_hisoka_controls import HisokaControls
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class HisokaSynergy(HisokaControls):
    def free_team_pierce(self):
        actor = create_hero('excel_r156', 1)
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        foes = [create_hero('bard', 2) for _ in range(2)]
        placements = [(actor, 5, 5), (foes[0], 6, 5), (foes[1], 7, 5)]
        placements.extend((unit, 2 + index * 3, 9) for index, unit in enumerate(swords))
        battle = self.make_board(placements, (actor, *foes, *swords))
        code = 'chess_synergy_pierce'
        roster = [SimpleNamespace(code=unit.hero_code) for unit in swords]
        tags = {unit.hero_code: {'role': unit.role, 'race': unit.race, 'attribute': unit.attribute}
                for unit in swords}

        def sword_tier(group):
            return next(entry for entry in synergy_counts(group, tags)
                        if (entry['category'], entry['name']) == ('role', '剑士'))

        self.assertEqual((sword_tier(roster[:2])['tier'], sword_tier(roster)['tier']), (0, 1))
        self.assertNotIn(code, actor.skill_map())
        field = SynergyField({1: [sword_tier(roster)]})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        self.assertIn(code, actor.skill_map())
        self.assertNotIn(code, foes[0].skill_map())
        self.isolate(battle, actor, code)
        for foe in foes:
            foe.current_hp = 0.125
        cast = dict(type='skill', unit_id=actor.unit_id, skill_code=code,
                    cells=[unit.position.to_dict() for unit in foes])

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            self.resolve(board, action)
            self.assertTrue(all(foe.unit_id not in board.units for foe in foes))
            skill = source.get_skill(code)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            self.resolve(board, {'type': 'end_turn'})
            self.advance(board, source)
            self.assertTrue(skill.can_use(board, source, cast)[0])
            return dict(defeated=[foe.unit_id for foe in foes], mana=source.current_mana)

        self.compare(battle, actor, '己方有三名剑士，未带剑士职业的西索也获免费穿刺双杀机会', cast, play)
