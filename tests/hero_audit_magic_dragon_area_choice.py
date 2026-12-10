"""R205 real aura acceptance for pure versus mixed enemy area-attack candidates."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_magic_dragon_choices import DragonPlushAura, MagicDragonChoices, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.prediction import prediction_observer
from wujiang.tools.ai_stress import atomic_json


class MagicDragonAreaChoice(MagicDragonChoices):
    def standard_enemy_offers_pure_area_basic_and_excludes_same_board_mixed_area(self):
        mage, protected, striker, reserve = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('bard', 1), ('excel_r203', 2), ('elite_soldier', 2)))
        board = self.board([(mage, 5, 5), (protected, 6, 6), (striker, 8, 5), (reserve, 5, 4)],
                           (mage, striker, protected, reserve), initial_units=29)
        mage.current_mana = protected.current_mana = striker.current_mana = reserve.current_mana = 0
        striker.base_stats.attack = 5
        striker.cannot_move = True
        protected.current_hp = protected.max_health = 10
        protected.base_stats.defense = 3
        spawned, _ = self.cast_plush(board, self.skill(mage, 'dragon_plush'), face=1, manual=['6,5'])
        self.assertEqual(len(board.all_units()), 30)
        child = spawned[0]
        child.current_hp = 0.5
        aura = next(field for field in board.field_effects
                    if isinstance(field, DragonPlushAura) and field.source_unit_id == child.unit_id)
        self.advance(board, striker)
        self.assertTrue(aura.covers(board, striker))
        pure = dict(type='attack', unit_id=striker.unit_id, cells=[dict(x=6, y=4)])
        mixed = dict(type='attack', unit_id=striker.unit_id, cells=[dict(x=6, y=5)])
        self.assertCountEqual(board.effect_units_at_cells(
            board.basic_attack_area_cells_for_payload(striker, pure), ignore=striker), [child])
        self.assertCountEqual(board.effect_units_at_cells(
            board.basic_attack_area_cells_for_payload(striker, mixed), ignore=striker), [child, protected])
        self.assertEqual(board.build_queued_action(pure).target_unit_ids, [child.unit_id])
        with self.assertRaisesRegex(core.ActionError, 'DRPLUSH诱敌') as rejection:
            board.perform_action(mixed)
        self.assertEqual((striker.attacks_used, protected.current_hp, child.current_hp), (0, 10, 0.5))
        self.save_board(board, mage, '真实绒偶诱敌。敌锤星纯2×2可击破绒偶，混合2×2同时覆盖友军不可声明。')

        def settle(world, action):
            caster, ward = world.get_unit(striker.unit_id), world.get_unit(protected.unit_id)
            self.assertEqual(world.build_queued_action(action).target_unit_ids, [child.unit_id])
            wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertNotIn(child.unit_id, world.units)
            self.assertFalse(any(isinstance(field, DragonPlushAura) and field.source_unit_id == child.unit_id
                                 for field in world.field_effects))
            self.assertEqual((caster.attacks_used, ward.current_hp), (1, 10))
            # The same previously illegal command immediately becomes legal
            # after its actual cover aura is destroyed.
            self.play(world, mixed)
            self.assertEqual((caster.attacks_used, ward.current_hp), (2, 9))
            return dict(plush_killed=True, ward_untouched_before_release=True, ward_hp_after_release=9), sample

        expected, _ = settle(board, pure)
        trial = self.restore()
        reports = []
        with prediction_observer(reports.append):
            chosen = self.choose(trial)
        entries = [row for report in reports for row in report['candidates'] if row['actor'] == striker.unit_id]
        self.assertTrue(entries)
        offers = [entry['payload'] for entry in entries[-1]['actions'] if entry['payload'].get('type') == 'attack']
        self.evidence(manual=pure, manual_result=expected, illegal=mixed, rejection=str(rejection.exception),
                      standard_attack_candidates=offers, standard=chosen)
        self.assertTrue(offers)
        self.assertNotIn(mixed['cells'], [action.get('cells') for action in offers])
        self.assertIn(chosen, offers)
        for action in offers:
            self.assertEqual(trial.build_queued_action(action).target_unit_ids, [child.unit_id])
        actual, sample = settle(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=pure, manual_result=expected, illegal=mixed, rejection=str(rejection.exception),
                      standard_attack_candidates=offers, standard=chosen, actual=actual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(offers), choice=chosen, samples_wall_cpu_ms=[sample],
                    verified_components=['DragonPlushAura'], selection='真实诱敌下，标准只提供纯绒偶区域普攻'))
