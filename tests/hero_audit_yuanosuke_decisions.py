"""Current formal observations for the R214 clauses that leave a choice open."""

from hero_audit_ed_choices import EdChoices, Position, create_hero
from hero_audit_yuanosuke_wind import WindReceipts
from wujiang.tactical.engine.core import ActionError


class YuanosukeDecisions(EdChoices):
    def freely_choose_reduced_or_full_power_and_spend_the_same_use(self):
        actor = create_hero('excel_r214', 1)
        enemy, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(actor, 5, 5), (enemy, 6, 5), (reserve, 14, 9)], (actor, reserve, enemy))
        enemy.current_hp, enemy.max_health, enemy.current_mana, enemy.base_stats.defense = 0.5, 8, 0, 4
        skill = actor.get_skill('thorn_cut')
        east = self.skill(actor, skill.code, cells=[dict(x=x, y=5) for x in (6, 7, 8, 9)])
        initial = board.skill_action_entry(actor, skill)
        self.assertTrue(initial['available'])
        self.assertEqual(initial['preview']['free_uses_remaining'], 1)
        self.save_board(board, actor, '同一高守残血敌。手动从未使用的档位分别声明免费和付费；随后切换支付方式也不能再用。')
        observations = {}
        for mode in ('free', 'paid'):
            trial = self.restore()
            source = trial.get_unit(actor.unit_id)
            command = {**east, 'payment_code': mode}
            first = trial.build_queued_action(command)
            self.play(trial, command)
            selected = source.get_skill(skill.code)
            observations[mode] = dict(declared_power=first.payload['declared_blade_power'],
                                      target_alive=enemy.unit_id in trial.units,
                                      target_hp=trial.units[enemy.unit_id].current_hp if enemy.unit_id in trial.units else 0,
                                      caster_mana=source.current_mana, shared_uses=selected.uses_this_turn,
                                      rejected_modes=[other for other in ('free','paid') if not selected.can_use(
                                          trial, source, {**command, 'payment_code': other})[0]])
        self.evidence(modes=observations)
        self.assertEqual(observations, {
            'free': dict(declared_power=3, target_alive=True, target_hp=0.25, caster_mana=5, shared_uses=1,
                         rejected_modes=['free', 'paid']),
            'paid': dict(declared_power=4, target_alive=False, target_hp=0, caster_mana=4, shared_uses=1,
                         rejected_modes=['free', 'paid']),
        })
        ai_outcomes = {}
        for mode, target_hp in (('paid', 0.5), ('free', 0.25)):
            trial = self.restore()
            source = trial.get_unit(actor.unit_id)
            source.cannot_move = source.cannot_attack = True
            for code in ('rose_cut', 'bellflower_cut', 'lily_cut'):
                other = source.get_skill(code)
                other.sync_turn_scope(trial)
                other.uses_this_turn = 1
            trial.get_unit(enemy.unit_id).current_hp = target_hp
            selected, candidates = self.standard(trial, source)
            self.assertEqual((selected.get('skill_code'), selected.get('payment_code')), (skill.code, mode))
            self.play(trial, selected)
            self.assertNotIn(enemy.unit_id, trial.units)
            self.assertEqual(source.current_mana, 5 - int(mode == 'paid'))
            ai_outcomes[mode] = dict(choice=selected, candidates=candidates, target_killed=True,
                                     mana_left=source.current_mana)
        self.evidence(modes=observations, standard=ai_outcomes)

    def real_bending_route_and_two_hits_use_an_independent_heading(self):
        actor = create_hero('excel_r214', 1)
        north, east, reserve = [create_hero('bard', 2) for _ in range(3)]
        board = self.board([(actor, 3, 4), (north, 7, 3), (east, 8, 4), (reserve, 14, 8)],
                           (actor, reserve, north, east))
        for target in (north, east):
            target.current_hp = target.max_health = 8
            target.base_stats.defense = 3
            target.current_mana = 0
        board.blocked_cells.add((5, 6))
        actor.traits.append(WindReceipts().bind(actor))
        self.save_board(board, actor, '四格实际折线路径到(7,6)，另有同盘东直线后北向普通弧击的参考结果。')
        bend = dict(type='move', unit_id=actor.unit_id, x=7, y=6,
                    path=[dict(x=x, y=y) for x, y in ((4, 4), (5, 4), (6, 5), (7, 6))])
        ordinary = self.restore()
        self.play(ordinary, bend)
        self.assertEqual(ordinary.get_unit(actor.unit_id).position, Position(7, 6))
        corner = self.restore()
        corner_owner = corner.get_unit(actor.unit_id)
        bent_wind = self.skill(actor, 'wind_demon_cut', x=7, y=6, path=bend['path'],
                               choice_code='up', payment_code='free')
        rejected = False
        try:
            self.play(corner, bent_wind)
        except ActionError:
            rejected = True
        bent_moves = next(trait.moves for trait in corner_owner.traits if isinstance(trait, WindReceipts))

        independent = self.restore()
        self.play(independent, dict(type='move', unit_id=actor.unit_id, x=7, y=4))
        self.play(independent, dict(type='attack', unit_id=actor.unit_id, choice_code='up', target_unit_id=north.unit_id))
        self.assertEqual((independent.get_unit(north.unit_id).current_hp, independent.get_unit(east.unit_id).current_hp), (7, 8))
        command = self.skill(actor, 'wind_demon_cut', x=7, y=4, choice_code='up', payment_code='free')
        self.play(board, command)
        self.evidence(bent_normal_path=bend, bent_wind_rejected=rejected, bent_endpoint=corner_owner.position.to_dict(),
                      bent_actual_path=bent_moves, bend_shared_uses=corner_owner.get_skill('wind_demon_cut').uses_this_turn,
                      attempted_wind_heading=command, independent_north_hit_control=1,
                      north_actual_hp=north.current_hp, east_actual_hp=east.current_hp)
        self.assertFalse(rejected)
        self.assertEqual(corner_owner.position, Position(7, 6))
        self.assertEqual(bent_moves[0]['path'][1:], bend['path'])
        self.assertEqual((actor.position, north.current_hp, east.current_hp), (Position(7, 4), 7, 8))
