"""R187 chooses a decisive native counter on a signed live reaction window."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_pandemonium_attempts import PandemoniumAttemptsAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class PandemoniumCounterChoiceAudit(PandemoniumAttemptsAudit):
    def standard_counters_a_lethal_attack_when_block_cannot_save_it(self):
        actor, attacker = create_hero('excel_r187', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (attacker, 6, 5)], (actor, attacker))
        self.prepare(actor, hp=0.5, defense=4)
        self.prepare(attacker, hp=0.75)
        attacker.base_stats.attack = 6
        self.weather(board, actor)
        self.advance(board, attacker)
        incoming = self.strike(attacker, actor)
        board.perform_action(incoming)
        self.assert_reaction_available(board, actor, 'counter')
        self.assert_reaction_available(board, actor, 'block')
        self.save_board(board, actor, '万魔殿中敌军残血，贴身攻击足以击破首领；守4升到5仍不敌攻6')

        block = dict(type='chain_react', unit_id=actor.unit_id, action_code='block')
        counter = dict(block, action_code='counter')
        blocked = self.restore()
        with self.weather_draws([]):
            self.play(blocked, block)
        self.assertFalse(blocked.units.get(actor.unit_id) and blocked.get_unit(actor.unit_id).alive)
        self.assertTrue(blocked.get_unit(attacker.unit_id).alive)

        def resolve(world, action, *, measure_choice=False):
            source = world.get_unit(actor.unit_id)
            victim = world.get_unit(attacker.unit_id)
            options = world.reaction_snapshot_for(source)['actions']
            with self.weather_draws([0.1]) as draws:
                if measure_choice:
                    wall, cpu = perf_counter(), process_time()
                    action = ai.choose_chain_reaction(world, source, options, 'standard')
                    elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
                    atomic_json(Path('outcome.json'), dict(incoming=incoming, manual_counter=counter,
                                chosen=action, block_fails=True, draws_during_choice=draws))
                    self.assertEqual(draws, [])
                    self.assertIsNotNone(action)
                    self.assertEqual((action['unit_id'], action['action_code']), (actor.unit_id, 'counter'))
                else:
                    elapsed = None
                self.play(world, action)
            self.assertEqual((source.current_hp, victim.alive, draws), (0.5, False, [(0.1, True)]))
            return (dict(hp=source.current_hp, opposing_hp=victim.current_hp, rolls=draws),
                    len(options), action, elapsed)

        manual, _, _, _ = resolve(board, counter)
        observed, candidates, choice, sample = resolve(self.restore(), None, measure_choice=True)
        self.assertEqual(observed, manual)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, block_fails=True, manual_counter=counter,
                    standard_choice=choice, manual=manual, standard=observed, draws_during_choice=0))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=candidates, verified_components=['BlockCounterTrait'],
                    choice=choice, samples_wall_cpu_ms=[sample],
                    selection='同盘手动格挡仍被击破，标准AI选择真实反击，先击破敌方并保住自己'))