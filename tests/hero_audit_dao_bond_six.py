"""R162 六剑士增加普通移动额度，剑与本体仍各自受人剑互斥。"""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_dao_sword import DaoSwordAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts
from wujiang.tools.ai_stress import atomic_json


class DaoSixSwordsmanAudit(DaoSwordAudit):
    def six_swordsmen_grant_one_extra_move_without_bypassing_body_sword_lock(self):
        battle = core.Battle(width=11, height=10)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        dao = create_hero('excel_r162', 1)
        ally, enemy = create_hero('bard', 1), create_hero('bard', 2)
        sword_codes = ('excel_r021', 'excel_r041', 'excel_r047', 'excel_r055', 'excel_r104')
        allied_swords = [create_hero(code, 1) for code in sword_codes]
        enemy_swords = [create_hero(code, 2) for code in sword_codes]
        formations = {1: [dao, ally, *allied_swords], 2: [enemy, *enemy_swords]}
        for unit, x, y in ((dao, 3, 3), (ally, 2, 6), (enemy, 8, 5)):
            battle.add_unit(unit, core.Position(x, y))
        for y, swords in ((8, allied_swords), (0, enemy_swords)):
            for x, unit in zip(range(1, 10, 2), swords):
                battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([dao.unit_id, enemy.unit_id, ally.unit_id])
        catalog = {unit.hero_code: dict(role=unit.role, race=unit.race, attribute=unit.attribute)
                   for formation in formations.values() for unit in formation}
        bonds = {}
        for side, formation in formations.items():
            pieces = [SimpleNamespace(code=unit.hero_code) for unit in formation]
            bonds[side] = next(entry for entry in synergy_counts(pieces, catalog)
                               if (entry['category'], entry['name']) == ('role', '剑士'))
        self.assertEqual([(bonds[side]['count'], bonds[side]['tier']) for side in (1, 2)], [(6, 2), (5, 1)])
        self.assertEqual([unit.normal_move_actions_per_turn() for unit in (dao, ally, enemy)], [1, 1, 1])
        field = SynergyField({side: [bond] for side, bond in bonds.items()})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        battle.start_battle()
        self.assertEqual([unit.normal_move_actions_per_turn() for unit in (dao, ally, enemy, enemy_swords[0])],
                         [2, 2, 1, 1])

        def play(payload):
            battle.perform_action(payload)
            while battle.pending_chain is not None:
                battle.perform_action({'type': 'chain_skip'})
            self.assertIsNone(battle.pending_damage_choice)

        def handoff(recipient):
            play({'type': 'end_turn'})
            self.assertIs(battle.current_turn_unit(), recipient)

        def exercise_moves(unit, cells, *, partner=None, partner_cell=None):
            turn = battle.turn_number
            actions = [self.move(unit, *cell) for cell in cells]
            for used, (action, cell) in enumerate(zip(actions[:-1], cells[:-1]), start=1):
                play(action)
                self.assertEqual((unit.position, unit.normal_move_actions_used, battle.turn_number),
                                 (core.Position(*cell), used, turn))
                if used == 1 and partner is not None:
                    self.assertFalse(partner.turn_ready)
                    with self.assertRaises(core.ActionError):
                        battle.perform_action(self.move(partner, *partner_cell))
            with self.assertRaises(core.ActionError):
                battle.perform_action(actions[-1])
            self.assertEqual((unit.position, unit.normal_move_actions_used, battle.turn_number),
                             (core.Position(*cells[-2]), len(cells) - 1, turn))
            return dict(turn=turn, performed=actions[:-1], rejected=actions[-1],
                        partner_locked=partner is not None)

        summon = self.summon(dao, 3, 4)
        play(summon)
        sword, = self.swords(battle, dao)
        self.assertEqual((sword.summoner_id, sword.normal_move_actions_per_turn()), (dao.unit_id, 2))
        self.assertFalse(sword.turn_ready)
        self.assertNotIn('chess_synergy_pierce', sword.skill_map())

        handoff(enemy)
        five = exercise_moves(enemy, ((8, 6), (9, 6)))
        handoff(ally)
        six_ally = exercise_moves(ally, ((3, 6), (4, 6), (5, 6)))
        handoff(dao)
        self.assertTrue(dao.turn_ready and sword.turn_ready)
        six_dao = exercise_moves(dao, ((4, 3), (5, 3), (6, 3)), partner=sword, partner_cell=(4, 4))

        for next_unit in (enemy, ally, dao):
            handoff(next_unit)
        self.assertTrue(dao.turn_ready and sword.turn_ready)
        six_sword = exercise_moves(sword, ((4, 4), (5, 4), (6, 4)), partner=dao, partner_cell=(6, 3))
        atomic_json(Path('outcome.json'), dict(five_swordsmen=five, six_swordsmen_ally=six_ally,
                    six_swordsmen_dao=six_dao, six_swordsmen_summon=six_sword, summon=summon,
                    unit_count_at_start=sum(map(len, formations.values())), summoned_move_allowance=2))
