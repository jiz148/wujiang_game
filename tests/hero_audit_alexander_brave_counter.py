"""R194's ordinary attack-swap excludes an actual room-mode counter."""

from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_alexander_traits import AlexanderTraitsAudit
from wujiang.tactical.heroes.mechanics.alexander import AlexanderAfterAttackSwapTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts
from wujiang.tools.ai_stress import atomic_json


class AlexanderBraveCounterAudit(AlexanderTraitsAudit):
    def brave_room(self, sixth_brave):
        actor, attacker = create_hero('excel_r194', 1), create_hero('bard', 2)
        donors = [create_hero(code, 1) for code in (
            'excel_r030', 'excel_r039', 'excel_r040', 'excel_r043',
            'excel_r048' if sixth_brave else 'bard',
        )]
        board = self.make_board([
            (actor, 5, 5), (attacker, 6, 5),
            *((donor, 10, index + 1) for index, donor in enumerate(donors)),
        ], (attacker, actor))
        roster = [actor, *donors]
        members = [SimpleNamespace(code=unit.hero_code) for unit in roster]
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')}
                for unit in roster}
        brave = next(row for row in synergy_counts(members, tags)
                     if (row['category'], row['name']) == ('role', '勇者'))
        field = SynergyField({1: [brave]})
        board.add_field_effect(field)
        field.apply_initial(board)
        for unit in board.all_units():
            unit.current_mana = unit.shields = unit.dodge_charges = 0
        actor.current_hp, actor.base_stats.defense = 0.5, 4
        attacker.current_hp, attacker.base_stats.attack, attacker.base_stats.defense = 0.75, 6, 3
        return board, actor, attacker, donors[0], brave

    def granted_counter_beats_lethal_basic_without_opening_attack_swap(self):
        low, low_actor, low_attacker, _, five = self.brave_room(False)
        board, actor, attacker, friend, six = self.brave_room(True)
        self.assertEqual((actor.role, five['count'], five['tier'], six['count'], six['tier']),
                         ('勇者', 5, 1, 6, 2))
        self.assertFalse(low.unit_can_use_counter(low_actor))
        self.assertTrue(board.unit_can_use_counter(actor))
        low_attack = self.attack(low_attacker, low_actor)
        self.assertNotIn('counter', [option.action_code for option in
                                     low.available_reaction_options(low_actor, low.build_queued_action(low_attack))])
        low.perform_action(low_attack)
        self.resolve_windows(low)
        self.assertNotIn(low_actor.unit_id, low.units)
        self.assertEqual(low_attacker.current_hp, 0.75)

        incoming = self.attack(attacker, actor)
        board.perform_action(incoming)
        while board.pending_chain is not None and board.pending_chain.current_unit_id() != actor.unit_id:
            board.perform_action(dict(type='chain_skip'))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual((board.pending_chain.current_unit_id(), board.pending_chain.queued_action.actor_id),
                         (actor.unit_id, attacker.unit_id))
        self.assertIn(friend, AlexanderAfterAttackSwapTrait.legal_allies(board, actor))
        options = board.reaction_snapshot_for(actor)['actions']
        counter = next(option for option in options if option['action_code'] == 'counter')
        self.assertEqual(counter['preview']['target_unit_ids'], [attacker.unit_id])
        self.assertIn('block', [option['action_code'] for option in options])
        self.save_board(board, actor, '30单位，六勇者房间羁绊。亚历山大在真实敌普攻窗可先反击，格挡仍会被击破。')

        def reply(code):
            return dict(type='chain_react', unit_id=actor.unit_id, action_code=code)

        blocked = self.restore()
        blocked.perform_action(reply('block'))
        self.resolve_windows(blocked)
        self.assertNotIn(actor.unit_id, blocked.units)
        self.assertEqual(blocked.get_unit(attacker.unit_id).current_hp, 0.75)

        def settle(world, action):
            source, victim, partner = [world.get_unit(unit.unit_id) for unit in (actor, attacker, friend)]
            coordinates = (source.position, partner.position)
            self.assertIn(action['action_code'], [option['action_code'] for option in
                                                 world.reaction_snapshot_for(source)['actions']])
            world.perform_action(action)
            self.resolve_windows(world)
            self.assertIsNone(world.pending_chain)
            self.assertIsNone(world.pending_damage_choice)
            self.assertFalse(world.pending_followup_actions)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((source.current_hp, victim.current_hp, source.attacks_used), (0.5, 0, 0))
            self.assertEqual((source.position, partner.position), coordinates)
            self.assertIn(partner, AlexanderAfterAttackSwapTrait.legal_allies(world, source))
            return dict(actor_hp=source.current_hp, attacker_hp=victim.current_hp, ordinary_used=source.attacks_used,
                        actor_cell=source.position.to_dict(), ally_cell=partner.position.to_dict(), swap_prompt=None)

        manual = settle(board, reply('counter'))
        standard = self.restore()
        source = standard.get_unit(actor.unit_id)
        live_options = standard.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(standard, source, live_options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        outcome = dict(incoming=incoming, below_threshold=five, enabled=six, candidates=options, manual=manual,
                       block_actor_survives=False, standard_choice=choice)
        atomic_json(Path('outcome.json'), outcome)
        self.assertIsNotNone(choice)
        self.assertEqual(choice.get('unit_id'), actor.unit_id)
        observed = settle(standard, choice)
        self.assertEqual(observed, manual)
        atomic_json(Path('outcome.json'), outcome | dict(standard=observed))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(live_options), choice=choice, samples_wall_cpu_ms=[elapsed],
                    verified_components=['AlexanderAfterAttackSwapTrait'],
                    selection='六勇者房间羁绊的真实反击结算，普通攻击换位未触发'))
