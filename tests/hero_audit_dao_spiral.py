"""R162 Spiral Star's formal turn, lethal cost, and independent immunity."""

import gzip
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class DaoSpiralAudit(GreatGodChoices):
    star = 'spiral_star'

    def action(self, actor, code=None, **targets):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code or self.star, **targets)

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def threat(self, hp):
        dao = create_hero('excel_r162', 1)
        enemy = create_hero('excel_r158', 2)
        ally = create_hero('bard', 1)
        battle = self.make_board([(dao, 4, 5), (enemy, 7, 5), (ally, 2, 6)], (dao, enemy, ally))
        dao.max_health, dao.current_hp, dao.current_mana = 2, hp, 0
        enemy.base_stats.attack, enemy.base_stats.attack_range = 6, 4
        enemy.physical_immunity, enemy.magic_immunity = True, True
        open_cells = {unit.position for unit in battle.all_units()}
        open_cells.add(core.Position(6, 5))
        battle.blocked_cells = {(x, y) for x in range(battle.width) for y in range(battle.height)
                                if core.Position(x, y) not in open_cells}
        return battle, dao, enemy, ally

    def opens_for_real_attacks(self):
        battle, dao, enemy, ally = self.threat(1.25)
        toggle = self.action(dao)
        self.assertEqual(set(dao.skill_map()), {'spiral_star', 'dao_nebula', 'dao_sword_summon', 'pierce', 'evasion'})
        self.assertEqual((dao.magic_immunity, dao.physical_immunity), (False, False))
        self.save_board(battle, dao, '低血道者无可召邻格且穿刺无魔，魔免物免敌将即将真实攻击')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        attack = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=dao.unit_id)
        pierce = self.action(enemy, 'pierce', cells=[dict(x=5, y=5), dict(x=4, y=5)])

        def defend(board, chosen, *, timed=False):
            actor, foe = board.get_unit(dao.unit_id), board.get_unit(enemy.unit_id)
            self.assertEqual(chosen.get('skill_code'), self.star)
            self.play(board, chosen)
            self.assertEqual((actor.magic_immunity, actor.physical_immunity, actor.current_mana,
                              actor.get_skill(self.star).uses_this_turn), (True, True, 0, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(toggle)
            start_wall, start_cpu = perf_counter(), process_time()
            self.play(board, {'type': 'end_turn'})
            elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
            self.assertEqual(actor.current_hp, 0.75)
            self.assertIs(board.current_turn_unit(), foe)
            self.play(board, dict(type='move', unit_id=foe.unit_id, x=6, y=5))
            self.play(board, attack)
            self.assertEqual((actor.current_hp, foe.attacks_used), (0.75, 1))
            before_mana = foe.current_mana
            self.play(board, pierce)
            self.assertEqual((actor.current_hp, foe.current_mana), (0.75, before_mana - 1.5))
            self.play(board, {'type': 'end_turn'})
            self.assertIs(board.current_turn_unit(), board.get_unit(ally.unit_id))
            self.assertEqual(actor.current_hp, 0.75)
            self.play(board, {'type': 'end_turn'})
            self.assertIs(board.current_turn_unit(), actor)
            self.assertEqual(actor.current_hp, 0.75)
            if timed:
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                            verified_components=['SpiralStarStatus'], seed=self.audit_spec['seed'],
                            selection='真实本人轮末触发螺旋星自耗', samples_wall_cpu_ms=[elapsed],
                            before_hp=1.25, after_hp=0.75))
            return dict(hp=actor.current_hp, magic=actor.magic_immunity, physical=actor.physical_immunity)

        manual = defend(battle, toggle, timed=True)
        skipped = CatChoiceAudit.restore(raw)
        self.play(skipped, {'type': 'end_turn'})
        self.play(skipped, dict(type='move', unit_id=enemy.unit_id, x=6, y=5))
        self.play(skipped, attack)
        self.assertEqual(skipped.get_unit(dao.unit_id).current_hp, 0.25)
        self.play(skipped, pierce)
        self.assertNotIn(dao.unit_id, skipped.units)
        standard = CatChoiceAudit.restore(raw)
        choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(manual=toggle, manual_result=manual, standard_choice=choice, skipped_survives=False)
        atomic_json(Path('outcome.json'), record)
        record['standard_result'] = defend(standard, choice)
        self.assertEqual(record['standard_result'], manual)
        atomic_json(Path('outcome.json'), record)

    def cannot_toggle_after_voluntary_movement(self):
        dao, enemy = create_hero('excel_r162', 1), create_hero('excel_r158', 2)
        battle = self.make_board([(dao, 4, 5), (enemy, 7, 5)], (dao, enemy))
        toggle = self.action(dao)
        self.assertTrue(dao.get_skill(self.star).can_use(battle, dao, toggle)[0])
        self.play(battle, dict(type='move', unit_id=dao.unit_id, x=4, y=6))
        self.assertEqual(dao.position, core.Position(4, 6))
        with self.assertRaises(core.ActionError):
            battle.perform_action(toggle)
        self.assertEqual((dao.get_skill(self.star).uses_this_turn, dao.has_status('螺旋星')), (0, False))
        self.advance(battle, dao)
        self.play(battle, toggle)
        self.assertTrue(dao.has_status('螺旋星'))

    def closes_to_avoid_lethal_self_cost(self):
        battle, dao, _, _ = self.threat(0.875)
        toggle = self.action(dao)
        self.play(battle, toggle)
        self.advance(battle, dao)
        self.assertEqual((dao.current_hp, dao.get_skill(self.star).uses_this_turn), (0.375, 0))
        self.save_board(battle, dao, '螺旋星已经真实消耗0.5血，当前血量只剩0.375，继续到轮末会自行阵亡')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.play(skipped, {'type': 'end_turn'})
        skipped_dao = skipped.units.get(dao.unit_id)
        record = dict(skipped_survives=skipped_dao is not None,
                      skipped_hp=skipped_dao.current_hp if skipped_dao else 0,
                      skipped_alive=bool(skipped_dao and skipped_dao.alive),
                      skipped_destroyed=any(unit.unit_id == dao.unit_id for unit in skipped.destroyed_units))
        atomic_json(Path('outcome.json'), record)
        self.assertNotIn(dao.unit_id, skipped.units)

        def close(board, chosen):
            actor = board.get_unit(dao.unit_id)
            self.assertEqual(chosen.get('skill_code'), self.star)
            self.play(board, chosen)
            self.assertEqual((actor.magic_immunity, actor.physical_immunity, actor.has_status('螺旋星')),
                             (False, False, False))
            self.play(board, {'type': 'end_turn'})
            self.assertEqual((actor.alive, actor.current_hp), (True, 0.375))
            return dict(hp=actor.current_hp, magic=actor.magic_immunity, physical=actor.physical_immunity)

        manual = close(battle, toggle)
        standard = CatChoiceAudit.restore(raw)
        choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(manual=toggle, manual_result=manual, standard_choice=choice, skipped_survives=False)
        atomic_json(Path('outcome.json'), record)
        record['standard_result'] = close(standard, choice)
        self.assertEqual(record['standard_result'], manual)
        atomic_json(Path('outcome.json'), record)

    def baptism_expires_before_star_closes(self):
        dao, cleric, enemy = (create_hero(code, side) for code, side in (
            ('excel_r162', 1), ('bard', 1), ('excel_r158', 2)))
        battle = self.make_board([(dao, 5, 5), (cleric, 4, 5), (enemy, 7, 5)], (cleric, dao, enemy))
        dao.max_health = dao.current_hp = 4
        enemy.base_stats.attack = 6
        cleric.chess_duration_bonus = 1
        self.play(battle, self.action(cleric, 'baptism', target_unit_id=dao.unit_id))
        self.assertTrue(dao.magic_immunity)
        self.assertEqual(dao.get_status('魔免（来自洗礼）').duration, 2)
        self.advance(battle, dao)
        self.assertEqual(dao.get_status('魔免（来自洗礼）').duration, 1)
        toggle = self.action(dao)
        self.play(battle, toggle)
        self.advance(battle, dao)
        self.assertFalse(dao.has_status('魔免（来自洗礼）'))
        self.assertEqual((dao.magic_immunity, dao.physical_immunity, dao.current_hp), (True, True, 3))
        self.play(battle, toggle)
        result = dict(baptism=False, spiral=dao.has_status('螺旋星'), magic=dao.magic_immunity,
                      physical=dao.physical_immunity, base=dao._base_magic_immunity, hp_before=dao.current_hp)
        self.advance(battle, enemy)
        self.play(battle, self.action(enemy, 'pierce', cells=[dict(x=6, y=5), dict(x=5, y=5)]))
        result.update(hp_after=dao.current_hp, enemy_mana=enemy.current_mana)
        atomic_json(Path('outcome.json'), result)
        self.assertFalse(result['spiral'])
        self.assertEqual((result['magic'], result['physical']), (False, False))
        self.assertEqual((result['hp_before'], result['hp_after']), (3, 2))

    def separately_granted_immunity_survives_closing(self):
        dao, cleric, enemy = (create_hero(code, side) for code, side in (
            ('excel_r162', 1), ('bard', 1), ('excel_r158', 2)))
        battle = self.make_board([(dao, 5, 5), (cleric, 4, 5), (enemy, 7, 5)], (cleric, dao, enemy))
        dao.current_hp = dao.max_health = 4
        cleric.chess_duration_bonus = 2
        self.play(battle, self.action(cleric, 'baptism', target_unit_id=dao.unit_id))
        self.assertEqual(dao.get_status('魔免（来自洗礼）').duration, 3)
        self.advance(battle, dao)
        toggle = self.action(dao)
        self.play(battle, toggle)
        self.advance(battle, dao)
        self.assertEqual(dao.get_status('魔免（来自洗礼）').duration, 1)
        self.play(battle, toggle)
        while_active = (dao.magic_immunity, dao.physical_immunity, dao.current_hp)
        self.assertEqual(while_active, (True, False, 3))
        self.advance(battle, dao)
        expired = (dao.magic_immunity, dao.physical_immunity, dao.current_hp)
        atomic_json(Path('outcome.json'), dict(while_active=while_active, expired=expired))
        self.assertFalse(dao.has_status('魔免（来自洗礼）'))
        self.assertEqual(expired, (False, False, 3))
