"""R213 exact-thirty Standard rider Protection and native/team Pierce."""

from pathlib import Path
import random
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_yasha_mount import YashaMount
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class YashaCommon(YashaMount):
    def trigger(self, code, choice, candidates, sample, description):
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=30, seed=self.audit_spec['seed'], candidates=candidates,
            choice=choice, samples_wall_cpu_ms=[sample], verified_components=[code], selection=description,
        ))

    def standard_bundle(self, battle):
        self.assertFalse(battle.fast_ai_simulation)
        self.assertEqual(len(battle.all_units()), 30)
        rng = random.getstate(), battle.chess_rng.getstate()
        reports = []
        with prediction_observer(reports.append):
            wall, cpu = perf_counter(), process_time()
            choice, selected = ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
            sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((random.getstate(), battle.chess_rng.getstate()), rng)
        candidates = reports[-1]['candidates'] if reports else []
        return choice, selected, candidates, sample

    def await_reactor(self, board, rider):
        for _ in range(len(board.all_units())):
            window = board.pending_chain
            self.assertIsNotNone(window)
            if window.current_unit_id() == rider.unit_id:
                return
            board.perform_action({'type': 'chain_skip'})
        self.fail('原骑手没有进入该次来袭的真实连锁顺序')

    @staticmethod
    def ready_shooter(shooter):
        shooter.base_attack_actions_per_turn = 2
        shooter.base_stats.attack, shooter.base_stats.attack_range, shooter.current_mana = 8, 4, 0

    @staticmethod
    def protection(rider, ship):
        return dict(type='chain_react', unit_id=rider.unit_id, action_code='protection',
                    target_unit_ids=[ship.unit_id])

    def survive_two_hull_hits(self, world, rider, ship, shooter, reply, starting_mana):
        owner, boat, enemy = (world.get_unit(unit.unit_id) for unit in (rider, ship, shooter))
        self.assertIs(world.mounted_unit_for(owner), boat)
        self.assertEqual((boat.summoner_id, boat.mount_owner_id, boat.player_id), (owner.unit_id, owner.unit_id, 1))
        self.assertIsNotNone(reply)
        self.assertEqual((reply.get('type'), reply.get('unit_id'), reply.get('action_code')),
                         ('chain_react', owner.unit_id, 'protection'))
        self.play(world, reply)
        self.assertEqual((boat.current_hp, boat.total_shields(), owner.current_hp, owner.current_mana,
                          owner.total_shields(), owner.get_skill('protection').uses_this_turn),
                         (0.25, 1, 2, starting_mana - 1, 0, 1))
        world.perform_action(self.strike(enemy, owner))
        self.assertIsNone(world.pending_chain)
        self.settle(world)
        self.assertIs(world.mounted_unit_for(owner), boat)
        self.assertEqual((boat.current_hp, boat.total_shields(), owner.current_hp, owner.current_mana, enemy.attacks_used),
                         (0.25, 0, 2, starting_mana - 1, 2))
        return dict(survived_hull_hits=2, hull_hp=0.25, rider_hp=2,
                    rider_spent=1, rider_magic=starting_mana - 1, still_owner_and_mounted=True)

    def standard_mounted_rider_pays_one_to_save_hull_from_two_real_hits(self):
        rider, shooter, reserve = (create_hero(code, side) for code, side in (
            ('excel_r213', 1), ('bard', 2), ('bard', 2)))
        board = self.arena([(rider, (4, 4)), (shooter, (8, 4)), (reserve, (8, 8))],
                           (rider, shooter, reserve), units=30)
        ship = board.mounted_unit_for(rider)
        ship.current_hp = 0.25
        rider.current_hp, rider.max_health, rider.current_mana = 2, 4, 2
        self.ready_shooter(shooter)
        self.ready_shooter(reserve)
        shooter.base_attack_actions_per_turn = 3
        self.assertEqual(rider.get_skill('protection').chain_speed, 2)
        self.advance(board, shooter)
        incoming = self.strike(shooter, rider)
        self.assertEqual(board.build_queued_action(incoming).target_unit_ids, [ship.unit_id])
        board.perform_action(incoming)
        self.await_reactor(board, rider)
        hand = self.protection(rider, ship)
        self.save_board(board, rider, '30单位完整标准，以夜叉为来袭输入，真受体为船；夜叉费1魔在同一对方轮挡住两击。')

        doom = self.restore()
        self.settle(doom)
        victim = doom.get_unit(rider.unit_id)
        self.assertNotIn(ship.unit_id, doom.units)
        self.assertIsNone(doom.mounted_unit_for(victim))
        self.assertEqual((victim.current_hp, victim.current_mana), (2, 2))
        expected = self.survive_two_hull_hits(board, rider, ship, shooter, hand, 2)

        trial = self.restore()
        actor = trial.get_unit(rider.unit_id)
        self.assertFalse(trial.fast_ai_simulation)
        self.assertEqual(len(trial.all_units()), 30)
        options = trial.reaction_snapshot_for(actor)['actions']
        rng = random.getstate(), trial.chess_rng.getstate()
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(trial, actor, options, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((random.getstate(), trial.chess_rng.getstate()), rng)
        self.evidence(manual=hand, manual_result=expected, standard=selected, skip_hull_destroyed=True)
        actual = self.survive_two_hull_hits(trial, rider, ship, shooter, selected, 2)
        self.assertEqual(actual, expected)

        over = self.restore()
        self.survive_two_hull_hits(over, rider, ship, shooter, hand, 2)
        self.play(over, incoming)
        self.assertNotIn(ship.unit_id, over.units)
        self.assertEqual(over.get_unit(rider.unit_id).current_mana, 1)

        reset = self.restore()
        self.survive_two_hull_hits(reset, rider, ship, shooter, hand, 2)
        reset_rider, reset_boat, reset_enemy = (reset.get_unit(unit.unit_id) for unit in (rider, ship, reserve))
        self.advance(reset, reset_enemy)
        reset.perform_action(self.strike(reset_enemy, reset_rider))
        self.await_reactor(reset, reset_rider)
        self.play(reset, self.protection(reset_rider, reset_boat))
        self.assertEqual((reset_boat.current_hp, reset_rider.current_mana, reset_boat.total_shields()), (0.25, 0, 1))
        self.advance(reset, reset_rider)
        self.assertEqual(reset_boat.total_shields(), 0)
        self.evidence(manual=hand, manual_result=expected, standard=selected, standard_result=actual,
                      skip_hull_destroyed=True, declared_receiver_ship=ship.unit_id,
                      funded_same_enemy_third_hit_destroys_hull=True, next_enemy_reopens_protection=True)
        self.trigger('protection', selected, len(options), sample, '标准让骑手花1魔保护实际受体四脚巨船，船体抵两次本会致命的普攻')

    def pierce_fixture(self, *, sword):
        rider = create_hero('excel_r213', 1)
        first, second, shooter, ward = [create_hero('bard', 2) for _ in range(4)]
        swords = [create_hero('excel_r' + row, 1) for row in ('041', '047', '055')] if sword else []
        pieces = [(rider, (5, 5)), (first, (4, 5)), (second, (3, 5)),
                  (shooter, (9, 5)), (ward, (5, 3))]
        pieces.extend((member, (11 + index, 8 + index)) for index, member in enumerate(swords))
        board = self.arena(pieces, (rider, shooter, ward, first, second, *swords), units=30)
        ship = board.mounted_unit_for(rider)
        rider.cannot_move = ship.cannot_move = True
        rider.current_hp, rider.max_health, rider.current_mana = 2, 4, 1.5 if sword else 3
        ship.current_hp = 0.25 if sword else ship.max_health
        self.ready_shooter(shooter)
        shooter.current_hp = shooter.max_health = 8
        shooter.physical_immunity = True
        for unit in (first, second, ward):
            unit.base_stats.defense, unit.current_mana, unit.physical_immunity = 4, 0, True
        first.current_hp = second.current_hp = 0.25
        ward.current_hp, ward.max_health, ward.shields = 8, 8, 1
        bond = None
        if sword:
            grant = 'chess_synergy_pierce'
            self.assertNotIn(grant, rider.skill_map())
            team = [rider, *swords]
            catalog = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                       for unit in team}
            members = [SimpleNamespace(code=unit.hero_code) for unit in team]

            def sword_entry(listing):
                return next(row for row in synergy_counts(listing, catalog)
                            if (row['category'], row['name']) == ('role', '剑士'))

            below, bond = sword_entry(members[:-1]), sword_entry(members)
            self.assertEqual((below['count'], below['tier'], bond['count'], bond['tier']), (2, 0, 3, 1))
            field = SynergyField({1: [bond]})
            board.add_field_effect(field)
            field.apply_initial(board)
            self.assertEqual((rider.role, rider.get_skill(grant).mana_cost,
                              rider.get_skill(grant).max_uses_per_turn), ('骑士', 0, 1))
            self.assertNotIn(grant, ship.skill_map())
            self.assertNotIn(grant, first.skill_map())
        return board, rider, ship, first, second, shooter, ward, bond

    @staticmethod
    def cells_west():
        return [dict(x=4, y=5), dict(x=3, y=5)]

    @staticmethod
    def cells_north():
        return [dict(x=5, y=4), dict(x=5, y=3)]

    def finish_pierce_double_kill(self, world, rider, ship, first, second, choice, code, remaining):
        owner, hull = (world.get_unit(unit.unit_id) for unit in (rider, ship))
        self.assertIs(world.mounted_unit_for(owner), hull)
        self.assertIsNotNone(choice)
        self.assertEqual((choice.get('type'), choice.get('unit_id'), choice.get('skill_code')),
                         ('skill', owner.unit_id, code))
        self.assertCountEqual(world.build_queued_action(choice).target_unit_ids, [first.unit_id, second.unit_id])
        self.play(world, choice)
        self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
        self.assertEqual((owner.current_mana, owner.attacks_used, hull.attacks_used,
                          owner.get_skill(code).uses_this_turn), (remaining, 0, 0, 1))
        return owner

    def standard_paid_native_two_cell_pierce_from_mounted_rider_beats_real_ship_cannon(self):
        board, rider, ship, first, second, _, ward, _ = self.pierce_fixture(sword=False)
        code = 'pierce'
        hand = self.skill(rider, code, cells=self.cells_west())
        shield_control = self.skill(rider, code, cells=self.cells_north())
        self.save_board(board, rider, '30单位完整行动束。夜叉乘船仍有自己的穿刺，能支付1.5魔杀两个物免敌人，真实船炮不掉血。')
        foil = self.restore()
        hull = foil.get_unit(ship.unit_id)
        cannon = dict(type='attack', unit_id=hull.unit_id, cells=[dict(x=3, y=4)])
        self.assertCountEqual(foil.build_queued_action(cannon).target_unit_ids, [first.unit_id, second.unit_id])
        self.play(foil, cannon)
        self.assertEqual((foil.get_unit(first.unit_id).current_hp, foil.get_unit(second.unit_id).current_hp),
                         (0.25, 0.25))

        def finish(world, choice):
            source = self.finish_pierce_double_kill(world, rider, ship, first, second, choice, code, 1.5)
            guard = world.get_unit(ward.unit_id)
            self.play(world, shield_control)
            self.assertEqual((guard.current_hp, guard.total_shields(), source.current_mana,
                              source.get_skill(code).uses_this_turn), (8, 0, 0, 2))
            source.gain_mana(1.5)
            with self.assertRaises(ActionError):
                world.perform_action(shield_control)
            self.advance(world, source)
            self.play(world, shield_control)
            self.assertEqual((guard.current_hp, source.current_mana, source.get_skill(code).uses_this_turn), (7.75, 0, 1))
            return dict(two_actual_kills=True, paid=1.5, second_ordinary_shield_absorbed=True,
                        funded_third_rejected=True, next_personal_turn_reopened=True, ship_attack_unspent=True)

        expected = finish(board, hand)
        world = self.restore()
        choice, selected, candidates, sample = self.standard_bundle(world)
        self.evidence(manual=hand, manual_result=expected, standard=choice, ordered_bundle=candidates,
                      real_cannon_hits_zero=True)
        self.assertIs(selected, world.get_unit(rider.unit_id))
        actual = finish(world, choice)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=choice, standard_result=actual,
                      ordered_bundle=candidates, real_cannon_hits_zero=True)
        self.trigger(code, choice, sum(len(row['actions']) for row in candidates), sample,
                     '完整标准在骑手与船的行动束选收费两格穿刺，真实双杀，船炮对同两名物免无伤')

    def standard_free_sword_pierce_applies_to_knight_not_ship_and_funds_actual_hull_protection(self):
        board, rider, ship, first, second, shooter, ward, bond = self.pierce_fixture(sword=True)
        grant, native = 'chess_synergy_pierce', 'pierce'
        hand, paid = (self.skill(rider, code, cells=self.cells_west()) for code in (grant, native))
        free_other, paid_other = (self.skill(rider, code, cells=self.cells_north()) for code in (grant, native))
        self.save_board(board, rider, '30单位、三名真实剑士。实际免费与收费穿刺都可双杀，唯有免费保留1魔给原骑手保护船。')
        control = self.restore()
        owner = self.finish_pierce_double_kill(control, rider, ship, first, second, paid, native, 0)
        foe = control.get_unit(shooter.unit_id)
        self.advance(control, foe)
        self.play(control, self.strike(foe, owner))
        self.assertNotIn(ship.unit_id, control.units)
        self.assertEqual(owner.current_hp, 2)

        clocks = self.restore()
        source = self.finish_pierce_double_kill(clocks, rider, ship, first, second, hand, grant, 1.5)
        with self.assertRaises(ActionError):
            clocks.perform_action(free_other)
        self.play(clocks, paid_other)
        guard = clocks.get_unit(ward.unit_id)
        self.assertEqual((source.current_mana, source.get_skill(grant).uses_this_turn,
                          source.get_skill(native).uses_this_turn, guard.current_hp, guard.total_shields()),
                         (0, 1, 1, 8, 0))

        def finish(world, choice):
            actor = self.finish_pierce_double_kill(world, rider, ship, first, second, choice, grant, 1.5)
            enemy = world.get_unit(shooter.unit_id)
            self.advance(world, enemy)
            world.perform_action(self.strike(enemy, actor))
            self.await_reactor(world, actor)
            result = self.survive_two_hull_hits(world, rider, ship, shooter, self.protection(rider, ship), 1.5)
            self.advance(world, actor)
            self.assertTrue(actor.get_skill(grant).can_use(world, actor, free_other)[0])
            return dict(result, kills=2, first_cast_cost=0, free_next_own_turn=True, ship_never_granted_skill=True)

        expected = finish(board, hand)
        world = self.restore()
        choice, chosen_unit, candidates, sample = self.standard_bundle(world)
        self.evidence(manual=hand, manual_result=expected, standard=choice, ordered_bundle=candidates,
                      real_paid_control_hull_destroyed=True, active_sword_match=bond)
        self.assertIs(chosen_unit, world.get_unit(rider.unit_id))
        actual = finish(world, choice)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=choice, standard_result=actual,
                      ordered_bundle=candidates, real_paid_control_hull_destroyed=True, active_sword_match=bond)
        self.trigger(grant, choice, sum(len(row['actions']) for row in candidates), sample,
                     '完整标准选骑手的剑士免费穿刺，真实双杀且保留保护船所需魔量')
