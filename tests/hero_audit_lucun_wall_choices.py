"""R211 real reaction and four native optional wall placements on exact thirty-unit boards."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


Position = core.Position


class LucunChoices(MirrorCommonAudit):
    def board(self, pieces, order, *, total=30):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=20, height=20)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        for index in range(total - len(board.all_units())):
            board.add_unit(create_hero('bard', 1), Position(1 + index % 17, 17 + index // 17))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.settle(board)
        self.assertIs(board.current_turn_unit(), order[0])
        self.assertEqual(len(board.all_units()), total)
        return board

    @staticmethod
    def strike(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def standard(self, board, actor):
        before = random.getstate(), board.chess_rng.getstate()
        seen = []
        with prediction_observer(seen.append):
            command, _ = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
        self.assertEqual((random.getstate(), board.chess_rng.getstate()), before)
        records = [row['actions'] for report in seen for row in report['candidates'] if row['actor'] == actor.unit_id]
        return command, records[-1] if records else []

    def compare_active(self, board, actor, manual, finish, **context):
        expected = finish(board, manual)
        trial = self.restore()
        selected, candidates = self.standard(trial, trial.get_unit(actor.unit_id))
        self.evidence(manual=manual, manual_result=expected, standard=selected, candidates=candidates, **context)
        actual = finish(trial, selected)
        self.evidence(manual=manual, manual_result=expected, standard=selected, standard_result=actual,
                      candidates=candidates, **context)
        self.assertEqual(actual, expected)

    @staticmethod
    def wall(actor, target):
        return dict(type='chain_react', unit_id=actor.unit_id, action_code='sky_sacrifice_wall',
                    target_unit_id=target.unit_id)

    def standard_wall_places_four_layers_on_four_real_threatened_allies_for_one_payment(self):
        owner, caster, outsider, enemy = (create_hero(code, side) for code, side in
                                           (('excel_r211', 1), ('excel_r210', 2), ('bard', 1), ('bard', 2)))
        allies = [create_hero('bard', 1) for _ in range(4)]
        pieces = [(owner, 1, 5), (caster, 7, 5), (outsider, 1, 8), (enemy, 7, 7)]
        pieces.extend((unit, x, y) for unit, (x, y) in zip(allies, ((6, 4), (8, 4), (6, 6), (8, 6))))
        board = self.board(pieces, (caster, owner, *allies, enemy, outsider))
        owner.current_mana, caster.current_mana, caster.base_stats.attack = 1.5, 0, 8
        enemy.current_hp = enemy.max_health = outsider.current_hp = outsider.max_health = 4
        enemy.current_mana = outsider.current_mana = 0
        for ally in allies:
            ally.current_hp, ally.current_mana = 0.5, 0
        ids = [unit.unit_id for unit in allies]
        board.perform_action(self.strike(caster, allies[0]))
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [*ids, enemy.unit_id])
        self.save_board(board, owner, '吕村远在施法范外。真5×5攻技同时危及四友一敌，祭天四墙须逐次只保四名友军。')

        skipped = self.restore()
        self.settle(skipped)
        self.assertTrue(all(unit_id not in skipped.units for unit_id in ids))

        def finish(world, reaction, automatic):
            source = world.get_unit(owner.unit_id)
            self.assertIsNotNone(reaction)
            self.assertEqual((reaction.get('type'), reaction.get('unit_id'), reaction.get('action_code')),
                             ('chain_react', source.unit_id, 'sky_sacrifice_wall'))
            placed = world.payload_target_unit_ids(reaction)
            self.assertEqual(len(placed), 1)
            self.assertIn(placed[0], ids)
            replies = []
            world.perform_action(reaction)
            while world.pending_damage_choice is not None:
                prompt = world.pending_damage_choice
                self.assertEqual((prompt['unit_id'], prompt['kind']), (source.unit_id, 'optional_unit_selection'))
                self.assertTrue(set(ids) <= set(prompt['options']) <= {*ids, enemy.unit_id})
                self.assertNotIn(outsider.unit_id, prompt['options'])
                snapshots = prompt['choice_context']['current_shields']
                self.assertTrue(all(snapshots[target_id] == 1 for target_id in placed))
                answer = (ai.choose_damage_choice_action(world) if automatic else
                          dict(type='damage_choice', unit_id=source.unit_id,
                               target_unit_id=next(unit_id for unit_id in ids if unit_id not in placed)))
                self.assertNotIn(answer['target_unit_id'], placed)
                self.assertIn(answer['target_unit_id'], ids)
                placed.append(answer['target_unit_id'])
                replies.append(answer)
                world.perform_action(answer)
                self.assertLessEqual(len(replies), 3)
            self.settle(world)
            self.assertCountEqual(placed, ids)
            self.assertEqual(source.current_mana, 0)
            self.assertEqual([world.get_unit(unit_id).current_hp for unit_id in ids], [0.5] * 4)
            self.assertEqual([world.get_unit(unit_id).total_shields() for unit_id in ids], [0] * 4)
            self.assertEqual(world.get_unit(enemy.unit_id).current_hp, 3)
            return dict(saved=sorted(placed), fee=1.5, actual_optional_prompts=len(replies),
                        enemy_was_hit_and_not_shielded=True)

        manual = self.wall(owner, allies[0])
        expected = finish(board, manual, False)
        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        options = trial.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(trial, source, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(manual=manual, manual_result=expected, standard=selected, skipped_loses_four=True)
        actual = finish(trial, selected, True)
        self.evidence(manual=manual, manual_result=expected, standard=selected, standard_result=actual,
                      skipped_loses_four=True)
        self.assertEqual(actual, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=sum(option['action_code'] == 'sky_sacrifice_wall' for option in options),
                    choice=selected, samples_wall_cpu_ms=[elapsed], verified_components=['sky_sacrifice_wall'],
                    selection='远端四友面临真范围普攻，标准祭天连锁并逐墙保全'))

    def standard_declines_wall_when_only_enemies_need_saving_and_the_ally_takes_a_chip(self):
        owner, caster, victim, ally = (create_hero(code, side) for code, side in
                                       (('excel_r211', 1), ('excel_r210', 2), ('bard', 2), ('bard', 1)))
        board = self.board([(owner, 1, 5), (caster, 7, 5), (victim, 7, 7), (ally, 6, 5)],
                           (caster, owner, victim, ally))
        owner.current_mana, caster.current_mana, caster.base_stats.attack = 1.5, 0, 1
        victim.current_hp, victim.current_mana, victim.base_stats.defense = 0.25, 0, 1
        ally.current_hp = ally.max_health = 8
        ally.current_mana, ally.base_stats.defense = 0, 4
        board.perform_action(self.strike(caster, ally))
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [victim.unit_id, ally.unit_id])
        self.save_board(board, owner, '真实敌方范围普攻会击破同阵营残血敌人，但己方只遭1/16小伤，标准应保留1.5魔。')

        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        options = trial.reaction_snapshot_for(source)['actions']
        wall_option = next(option for option in options if option['action_code'] == 'sky_sacrifice_wall')
        offered = wall_option['preview']['target_unit_ids']
        selected = ai.choose_chain_reaction(trial, source, options, 'standard')
        self.evidence(manual=dict(type='chain_skip'), standard=selected,
                      actual_mixed_incoming_declared=[victim.unit_id, ally.unit_id],
                      preview_eligible=offered)
        self.assertIsNone(selected)
        self.settle(trial)
        self.assertEqual((source.current_mana, trial.get_unit(ally.unit_id).current_hp), (1.5, 7.9375))
        self.assertNotIn(victim.unit_id, trial.units)

        paid = self.restore()
        paid.perform_action(self.wall(owner, victim))
        self.assertIsNotNone(paid.pending_damage_choice)
        prompt = paid.pending_damage_choice
        paid.perform_action(dict(type='damage_choice', unit_id=prompt['unit_id'], target_unit_id='decline'))
        self.settle(paid)
        self.assertEqual((paid.get_unit(owner.unit_id).current_mana, paid.get_unit(victim.unit_id).current_hp), (0, 0.25))
        self.evidence(manual=dict(type='chain_skip'), standard=selected, standard_retained_mana=1.5,
                      protected_enemy_only_in_paid_foil=True, preview_eligible=offered)
