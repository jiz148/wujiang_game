"""R192 live Roar on paid immediate and delayed hostile skills."""
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AndrewRoarChoice(MirrorCommonAudit):
    roar = 'gladiator_roar'

    def incoming(self, enemy_code, skill, ally_health):
        owner, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), (enemy_code, 2), ('elite_soldier', 1)))
        board = self.make_board([(owner, 2, 5), (enemy, 8, 5), (ally, 7, 5)], (enemy, ally, owner))
        enemy.base_stats.attack, enemy.base_stats.attack_range = 8, 1
        enemy.current_mana, enemy.current_hp = 1, 2
        owner.current_mana = ally.current_mana = 0
        ally.current_hp = ally.max_health = ally_health
        ally.shields = 0
        payload = self.skill(enemy, skill, target_unit_id=ally.unit_id)
        self.assertTrue(board.unit_target_in_range_and_line(enemy, ally, enemy.targeting_range()))
        self.assertFalse(board.unit_target_in_range_and_line(enemy, owner, enemy.targeting_range()))
        board.perform_action(payload)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertIn(self.roar, [option['action_code']
                                for option in board.reaction_snapshot_for(owner)['actions']])
        control = dict(type='chain_react', unit_id=owner.unit_id, action_code=self.roar)
        self.save_board(board, owner, '同一30单位真实连锁，原友方对象在咆哮边缘，安德鲁在敌方范外。')
        return board, owner, enemy, ally, control

    def standard_roar_stops_a_paid_arrow_and_protects_on_the_second_attack(self):
        board, owner, enemy, ally, control = self.incoming('excel_r131', 'searing_arrow', 0.25)
        skipping = self.restore()
        self.settle(skipping)
        self.assertNotIn(ally.unit_id, skipping.units)

        def resolve(world, response):
            source, archer, target = (world.get_unit(unit.unit_id) for unit in (owner, enemy, ally))
            self.play(world, response)
            self.assertEqual((target.current_hp, archer.current_mana, source.stat('defense')), (0.25, 0, 6))
            self.assertTrue(any('范不足' in line for line in world.logs))
            follow = dict(type='attack', unit_id=archer.unit_id, target_unit_id=target.unit_id)
            self.play(world, follow)
            self.assertEqual((target.current_hp, archer.attacks_used), (0.25, 1))
            self.assertEqual(source.get_skill(self.roar).uses_this_turn, 1)
            self.advance(world, target)
            self.assertEqual(source.stat('defense'), 5)
            return dict(ally_hp=target.current_hp, enemy_mana=archer.current_mana, followup=follow)

        manual = resolve(board, control)
        live = self.restore()
        actor = live.get_unit(owner.unit_id)
        options = live.reaction_snapshot_for(actor)['actions']
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(live, actor, options, 'standard')
        sample = ((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000)
        result = dict(manual=control, manual_result=manual, standard_choice=choice, skipped_ally_defeated=True)
        atomic_json(Path('outcome.json'), result)
        self.assertIsNotNone(choice)
        self.assertEqual(choice.get('action_code'), self.roar)
        self.assertEqual(resolve(live, choice), manual)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
            candidates=len(options), choice=choice, samples_wall_cpu_ms=[sample],
            verified_components=[self.roar], selection='标准在真实已付费箭矢连锁中咆哮保护边缘盟友'))

    def standard_roar_prevents_curse_that_would_halve_ally_health(self):
        board, owner, enemy, ally, control = self.incoming('ellie', 'curse', 4)

        def outcome(world, choice):
            if choice is None:
                self.settle(world)
            else:
                self.play(world, choice)
            target, curser = (world.get_unit(unit.unit_id) for unit in (ally, enemy))
            curse_on_target = target.has_status('诅咒')
            self.advance(world, target)
            return (curse_on_target, target.current_hp, curser.current_hp)

        skipping = outcome(self.restore(), None)
        manual = outcome(board, control)
        self.assertEqual((skipping, manual), ((True, 2, 1.5), (False, 4, 1.5)))
        live = self.restore()
        actor = live.get_unit(owner.unit_id)
        choice = ai.choose_chain_reaction(live, actor, live.reaction_snapshot_for(actor)['actions'], 'standard')
        automatic = outcome(live, choice)
        atomic_json(Path('outcome.json'), dict(manual=control, manual_result=manual,
                    standard_choice=choice, standard_result=automatic, skipped_result=skipping))
        self.assertEqual(automatic, manual)
