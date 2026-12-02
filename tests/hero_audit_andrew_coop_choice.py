"""R192 formal cooperation timing and its practical survival threshold."""
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_andrew_cooperation import AndrewCooperationAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AndrewCooperationChoice(AndrewCooperationAudit):
    buff = '安德鲁协同增益'

    def cooperative_defense_makes_the_same_rescue_survivable(self):
        owner, donor, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('excel_r195', 1), ('bard', 2), ('elite_soldier', 1)))
        board = self.make_board([(owner, 3, 6), (donor, 7, 6), (enemy, 7, 7), (ally, 8, 7)],
                                (donor, enemy, owner, ally))
        owner.current_hp, ally.current_hp = 0.75, 0.25
        owner.current_mana = enemy.current_mana = ally.current_mana = 0
        enemy.base_stats.attack, enemy.base_stats.attack_range = 7, 1
        gale = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                          cells=[dict(x=7, y=y) for y in range(5, 0, -1)])
        wall, cpu = perf_counter(), process_time()
        self.play(board, gale)
        sample = ((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000)
        self.assertEqual((owner.position, owner.stat('defense'), owner.current_mana), (core.Position(7, 6), 6, 0))
        self.advance(board, enemy)
        blow = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id)
        board.perform_action(blow)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.save_board(board, owner, '实到30单位，真实协同多出的1守改变咆哮援护的存活条件。')
        control = dict(type='chain_react', unit_id=owner.unit_id, action_code='gladiator_roar')

        def resolve(world, reaction):
            if reaction:
                world.perform_action(reaction)
            while world.pending_chain is not None or world.pending_damage_choice is not None:
                if world.pending_damage_choice is not None:
                    world.perform_action(dict(type='damage_choice',
                                              unit_id=world.pending_damage_choice['unit_id'], target_unit_id='decline'))
                else:
                    world.perform_action({'type': 'chain_skip'})
            bodies = [world.units.get(unit.unit_id) for unit in (owner, ally)]
            return tuple(unit.current_hp if unit is not None else 0 for unit in bodies)

        cold = self.restore()
        unbuffed = cold.get_unit(owner.unit_id)
        unbuffed.remove_status(unbuffed.get_status(self.buff), cold)
        lost_guard = resolve(cold, control)
        passed = resolve(self.restore(), None)
        manual = resolve(board, control)
        self.assertEqual((lost_guard, passed, manual), ((0, 0.25), (0.75, 0), (0.25, 0.25)))
        live = self.restore()
        reactor = live.get_unit(owner.unit_id)
        choice = ai.choose_chain_reaction(live, reactor, live.reaction_snapshot_for(reactor)['actions'], 'standard')
        actual = resolve(live, choice)
        atomic_json(Path('outcome.json'), dict(gale=gale, attack=blow, control=control, manual=manual,
                    without_cooperation=lost_guard, skipped=passed, standard_choice=choice, standard=actual))
        self.assertEqual(actual, manual)
        self.assertEqual(choice.get('action_code'), 'gladiator_roar')
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=len(live.all_units()), seed=self.audit_spec['seed'],
            action=gale, samples_wall_cpu_ms=[sample], verified_components=['AndrewMovedByAllyTrait'],
            selection='正式友军暴风声明及结算后触发守与魔上限提升'))
