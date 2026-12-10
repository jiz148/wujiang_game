"""R161 stationary Breath, formal round boundaries, and retained standard-AI input."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.frost_weather import FrostWeatherEffect
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class YinglongBreathAudit(GoldHornAudit):
    compare = GreatGodChoices.compare
    breath_code = 'remote_dragon_breath'

    def cast(self, actor, cells):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=self.breath_code,
                    cells=[core.Position(x, y).to_dict() for x, y in cells])

    def rectangle(self, actor, left, top):
        return self.cast(actor, [(x, y) for x in (left, left + 1) for y in (top, top + 1)])

    @staticmethod
    def move(actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    @staticmethod
    def watch(unit, *, health=12, defense=1):
        unit.current_hp = unit.max_health = health
        unit.base_stats.defense = defense
        unit.current_mana = 0

    @staticmethod
    def locked(actor):
        return next(trait.locked for trait in actor.traits if trait.name == '原地龙息')

    def next_owner_turn(self, board, actor):
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        self.advance(board, actor)

    def stationary_breath_free_choice(self):
        actor = create_hero('excel_r161', 1)
        first, second, guard, outside = (create_hero('bard', 2) for _ in range(4))
        board = self.make_board([(actor, 5, 5), (first, 9, 5), (second, 10, 5), (guard, 10, 6), (outside, 11, 5)],
                                (actor, first, second, guard, outside))
        actor.current_mana = 0
        actor.attacks_used = actor.attack_actions_per_turn()
        self.assertEqual(actor.targeting_range(), 4)
        for enemy in (first, second, guard, outside):
            self.watch(enemy)
        first.current_hp = second.current_hp = 0.125
        guard.shields = 1
        control = self.rectangle(actor, 9, 5)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.rectangle(actor, 10, 5))
        self.assertEqual((actor.current_mana, actor.get_skill(self.breath_code).uses_this_turn), (0, 0))

        def play(trial, action):
            source, target, bystander = (trial.get_unit(unit.unit_id) for unit in (actor, guard, outside))
            skill = source.get_skill(self.breath_code)
            self.assertEqual({(cell['x'], cell['y']) for cell in action['cells']}, {(9, 5), (9, 6), (10, 5), (10, 6)})
            actual_units = len(trial.all_units())
            wall_start, cpu_start = perf_counter(), process_time()
            trial.perform_action(action)
            self.settle(trial)
            elapsed = [(perf_counter() - wall_start) * 1_000, (process_time() - cpu_start) * 1_000]
            self.assertTrue(all(unit.unit_id not in trial.units for unit in (first, second)))
            self.assertEqual((target.current_hp, target.total_shields(), bystander.current_hp), (12, 0, 12))
            self.assertEqual((source.current_mana, skill.uses_this_turn, self.locked(source)), (0, 1, True))
            with self.assertRaises(core.ActionError):
                trial.perform_action(self.move(source, 6, 5))
            self.assertEqual((source.position, source.normal_move_actions_used), (core.Position(5, 5), 0))
            if not Path('trigger.json').exists():
                atomic_json(Path('trigger.json'), dict(
                    requested_units=30, actual_units=actual_units, seed=self.audit_spec['seed'],
                    selection='原地实际免费龙息并锁住本轮位移', action=action,
                    samples_wall_cpu_ms=[elapsed], verified_components=['YinglongStationaryBreath', 'YinglongNoMove'],
                    mana=source.current_mana, uses=skill.uses_this_turn, move_denied=True, locked=self.locked(source)))
            trial.perform_action(control)
            self.settle(trial)
            self.assertEqual((target.current_hp, source.current_mana, skill.uses_this_turn), (11, 0, 2))
            source.gain_mana(2)
            with self.assertRaises(core.ActionError):
                trial.perform_action(control)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (2, 2))
            trial.perform_action(dict(type='skill', unit_id=source.unit_id, skill_code='shensu'))
            self.settle(trial)
            self.assertTrue(source.has_status('神速'))
            with self.assertRaises(core.ActionError):
                trial.perform_action(self.move(source, 6, 5))
            self.next_owner_turn(trial, source)
            self.assertFalse(self.locked(source))
            self.assertEqual(skill.uses_this_turn, 0)
            mana = source.current_mana
            hp = target.current_hp
            trial.perform_action(control)
            self.settle(trial)
            self.assertEqual((target.current_hp, source.current_mana, skill.uses_this_turn), (hp - 1, mana, 1))
            return dict(defeated=[first.unit_id, second.unit_id], witness_hp=target.current_hp,
                        outside_hp=bystander.current_hp, mana=source.current_mana)

        self.compare(board, actor, '原地零魔，范端接入2×2，两残血与戴盾敌将同区。首次和续用龙息均真实结算',
                     control, play)

    def moved_first_pays_breaths(self):
        actor, target = create_hero('excel_r161', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (target, 10, 5)], (actor, target))
        self.watch(target)
        actor.current_mana = 1
        skill = actor.get_skill(self.breath_code)
        breath = self.rectangle(actor, 9, 5)
        board.perform_action(self.move(actor, 6, 5))
        self.settle(board)
        self.assertTrue(actor.moved_this_turn)
        with self.assertRaises(core.ActionError):
            board.perform_action(breath)
        self.assertEqual((actor.current_mana, skill.uses_this_turn, target.current_hp), (1, 0, 12))
        for cast_number in (1, 2):
            actor.gain_mana(2)
            board.perform_action(breath)
            self.settle(board)
            self.assertEqual((actor.current_mana, skill.uses_this_turn, self.locked(actor), target.current_hp),
                             (1, cast_number, False, 12 - cast_number))
        actor.gain_mana(2)
        with self.assertRaises(core.ActionError):
            board.perform_action(breath)
        self.assertEqual((actor.current_mana, target.current_hp), (3, 10))
        self.next_owner_turn(board, actor)
        hp = target.current_hp
        board.perform_action(breath)
        self.settle(board)
        self.assertEqual((actor.current_mana, skill.uses_this_turn, self.locked(actor), target.current_hp),
                         (3, 1, True, hp - 1))
        atomic_json(Path('outcome.json'), dict(move=dict(x=6, y=5), paid_fee=[2, 2], next_turn_fee=0,
                    target_hp=target.current_hp, uses=skill.uses_this_turn))

    def breath_freezes_declared_recipients(self):
        actor, leaves, enters, stays = (create_hero(code, side) for code, side in
                                       (('excel_r161', 1), ('excel_r156', 2), ('excel_r156', 2), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (leaves, 9, 5), (enters, 11, 6), (stays, 10, 5)],
                                (actor, leaves, enters, stays))
        for unit in (leaves, enters, stays):
            self.watch(unit)
        actor.current_mana = 0
        breath = self.rectangle(actor, 9, 5)
        board.perform_action(breath)
        self.assertIsNotNone(board.pending_chain)
        queued = board.pending_chain.queued_action
        frozen_cells = {(cell['x'], cell['y']) for cell in queued.payload['declared_area_cells']}
        declared = set(queued.payload['declared_breath_target_ids'])
        self.assertEqual(declared, {leaves.unit_id, stays.unit_id})
        self.assertEqual(frozen_cells, {(9, 5), (9, 6), (10, 5), (10, 6)})
        destinations = {leaves.unit_id: core.Position(8, 5), enters.unit_id: core.Position(10, 6)}
        reacted = []
        for _ in range(24):
            if board.pending_chain is None:
                break
            reactor = board.pending_chain.current_unit_id()
            if reactor in destinations and reactor not in reacted:
                board.perform_action(dict(type='chain_react', unit_id=reactor, action_code='hisoka_reactive_move',
                                          **destinations[reactor].to_dict()))
                reacted.append(reactor)
            else:
                board.perform_action({'type': 'chain_skip'})
        self.settle(board)
        record = dict(action=breath, declared=sorted(declared), frozen_cells=sorted(frozen_cells), reacted=reacted,
                      leaving_hp=leaves.current_hp, entrant_hp=enters.current_hp, stay_hp=stays.current_hp,
                      entered=enters.position.to_dict(), left=leaves.position.to_dict(), caster_mana=actor.current_mana)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(set(reacted), set(destinations))
        self.assertEqual([unit.position for unit in (leaves, enters)], list(destinations.values()))
        self.assertEqual((leaves.current_hp, enters.current_hp, stays.current_hp), (12, 12, 11))
        self.assertEqual((actor.current_mana, self.locked(actor)), (0, True))

    def breath_clips_and_checks_defenses(self):
        actor, ally, immune, outside = (create_hero(code, side) for code, side in
                                       (('excel_r161', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(actor, 3, 5), (ally, 0, 5), (immune, 0, 6), (outside, 1, 5)],
                                (actor, immune, outside, ally))
        for unit in (ally, immune, outside):
            self.watch(unit)
        immune.magic_immunity = True
        immune.shields = 1
        actor.current_mana = 0
        with self.assertRaises(core.ActionError):
            board.perform_action(self.cast(actor, [(1, 5), (2, 5), (1, 6)]))
        clipped = self.cast(actor, [(0, 5), (0, 6)])
        board.perform_action(clipped)
        self.settle(board)
        self.assertEqual((ally.current_hp, immune.current_hp, immune.total_shields(), outside.current_hp),
                         (11, 12, 1, 12))
        self.assertEqual((actor.current_mana, actor.get_skill(self.breath_code).uses_this_turn), (0, 1))

    def lock_ends_at_actual_turn_boundary(self):
        actor, reactor, puller = (create_hero(code, side) for code, side in
                                  (('excel_r161', 1), ('excel_r161', 2), ('li', 2)))
        board = self.make_board([(actor, 5, 5), (reactor, 6, 5), (puller, 5, 8)], (actor, puller, reactor))
        actor.current_mana, reactor.current_mana, puller.current_mana = 0, 2, 2
        origin = actor.position
        breath = self.rectangle(actor, 6, 5)
        board.perform_action(breath)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), reactor.unit_id)
        self.assertIn('knockback', {option['action_code'] for option in board.reaction_snapshot_for(reactor)['actions']})
        board.perform_action(dict(type='chain_react', unit_id=reactor.unit_id, action_code='knockback'))
        self.settle(board)
        self.assertEqual((actor.position, reactor.current_mana, reactor.get_skill('knockback').uses_this_turn), (origin, 1, 1))
        self.assertTrue(self.locked(actor))
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        self.assertIs(board.current_turn_unit(), puller)
        pull = dict(type='skill', unit_id=puller.unit_id, skill_code='chain_pull',
                    cells=[dict(x=5, y=y) for y in (7, 6, 5, 4, 3)])
        board.perform_action(pull)
        self.settle(board)
        atomic_json(Path('outcome.json'), dict(breath=breath, locked_turn_position=origin.to_dict(), pull=pull,
                    after_handover=actor.position.to_dict(), still_locked=self.locked(actor), puller_mana=puller.current_mana))
        self.assertEqual(puller.current_mana, 1.5)
        self.assertEqual(actor.position, core.Position(5, 7))
        self.assertFalse(self.locked(actor))

    def knockback_pushes_others_during_own_lock(self):
        actor, commander, neighbor, distant = (create_hero(code, side) for code, side in
                                               (('excel_r161', 1), ('excel_r128', 2), ('bard', 2), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (commander, 6, 5), (neighbor, 5, 6), (distant, 9, 6)],
                                (actor, commander, neighbor, distant))
        actor.current_mana, actor.current_hp = 2, 1.25
        self.watch(distant)
        commander.base_stats.attack = 8
        commander.current_hp = commander.max_health = 12
        board.perform_action(self.rectangle(actor, 9, 5))
        self.settle(board)
        self.assertTrue(self.locked(actor))
        attack = dict(type='attack', unit_id=actor.unit_id, cells=[dict(x=6, y=5), dict(x=5, y=4)])
        board.perform_action(attack)
        self.assertEqual(board.pending_chain.current_unit_id(), commander.unit_id)
        board.perform_action(dict(type='chain_react', unit_id=commander.unit_id, action_code='counter'))
        for _ in range(16):
            if board.pending_chain is None or board.pending_chain.current_unit_id() == actor.unit_id:
                break
            board.perform_action({'type': 'chain_skip'})
        options = ([option['action_code'] for option in board.reaction_snapshot_for(actor)['actions']]
                   if board.pending_chain is not None else [])
        record = dict(attack=attack, own_turn=board.current_turn_unit() is actor,
                      offered=options, response_damage_hp=actor.current_hp, caster_alive=actor.alive,
                      caster_position=actor.position.to_dict() if actor.position is not None else None,
                      neighbor_position=neighbor.position.to_dict())
        atomic_json(Path('outcome.json'), record)
        self.assertIn('knockback', options)
        self.assertEqual(board.pending_chain.queued_action.payload['effect_code'], 'commander_counter_sweep')
        self.assertIs(board.current_turn_unit(), actor)
        mana = actor.current_mana
        board.perform_action(dict(type='chain_react', unit_id=actor.unit_id, action_code='knockback'))
        self.settle(board)
        self.assertEqual((actor.position, neighbor.position, actor.current_mana, actor.current_hp),
                         (core.Position(5, 5), core.Position(5, 7), mana - 1, 0.25))
        self.assertTrue(self.locked(actor))
        record.update(actor_hp=actor.current_hp, final_mana=actor.current_mana,
                      final_neighbor_position=neighbor.position.to_dict(), still_locked=self.locked(actor))
        atomic_json(Path('outcome.json'), record)

    def frost_adds_fee_to_stationary_and_moved_breath(self):
        actor, target = create_hero('excel_r161', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (target, 10, 5)], (actor, target))
        self.watch(target)
        frost = FrostWeatherEffect()
        board.add_field_effect(frost, source=target)
        self.assertTrue(board.weather_effect_applies(frost, actor))
        actor.current_mana = 0
        breath = self.rectangle(actor, 9, 5)
        skill = actor.get_skill(self.breath_code)
        try:
            board.perform_action(breath)
        except core.ActionError as rejected:
            zero_magic = dict(accepted=False, reason=str(rejected))
        else:
            self.settle(board)
            zero_magic = dict(accepted=True, uses=skill.uses_this_turn, target_hp=target.current_hp)
        atomic_json(Path('outcome.json'), zero_magic)
        self.assertFalse(zero_magic['accepted'])
        self.assertFalse(self.locked(actor))
        actor.current_mana = 2
        for count in (1, 2):
            board.perform_action(breath)
            self.settle(board)
            self.assertEqual((actor.current_mana, skill.uses_this_turn, self.locked(actor)), (2 - count, count, True))
        self.next_owner_turn(board, actor)
        hp = target.current_hp
        board.perform_action(self.move(actor, 6, 5))
        self.settle(board)
        actor.current_mana = 2
        with self.assertRaises(core.ActionError):
            board.perform_action(breath)
        self.assertEqual((actor.current_mana, skill.uses_this_turn, target.current_hp), (2, 0, hp))
        actor.current_mana = 3
        board.perform_action(breath)
        self.settle(board)
        self.assertEqual((actor.current_mana, skill.uses_this_turn, self.locked(actor), target.current_hp), (0, 1, False, hp - 1))
        atomic_json(Path('outcome.json'), dict(zero_magic=zero_magic, stationary_fees=[1, 1], moved_fee=3,
                    target_hp=target.current_hp))
