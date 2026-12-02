"""R186 standard AI choices inside a formal posthumous effect."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_opossum_smile import OpossumSmileAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class OpossumDeathAIAudit(OpossumSmileAudit):
    def standard_activates_death_smile_but_skips_an_unprofitable_blast(self):
        actor, enemy, friend, receiver = (create_hero(code, side) for code, side in (
            ('excel_r186', 1), ('excel_r102', 2), ('elite_soldier', 1), ('excel_r272', 1)))
        world = self.make_board([(actor, 5, 5), (enemy, 5, 3), (friend, 7, 5), (receiver, 11, 5)],
                                (enemy, actor, receiver, friend))
        actor.current_hp, actor.current_mana = 0.25, 0
        enemy.magic_immunity, enemy.current_mana, enemy.base_stats.attack = True, 1.5, 8
        friend.current_hp, friend.current_mana, friend.base_stats.defense = 0.25, 0, 2
        receiver.base_stats.attack = 8
        cast = self.skill(enemy, 'pierce', cells=[dict(x=5, y=y) for y in (4, 5)])
        self.assertEqual(world.build_queued_action(cast).target_unit_ids, [actor.unit_id])
        actual_units = len(world.all_units())
        self.assertEqual(actual_units, 30)
        self.save_board(world, actor, '真实穿刺触发遗愿。残血友军在内，施术敌方魔免，可接位的水魔导师在外。')

        world.perform_action(cast)
        control = self.finish_choices(world, actor, dict(activate='use', explode='use', handoff=receiver.unit_id))
        self.assertNotIn(friend.unit_id, world.units)
        self.assertEqual(receiver.position, core.Position(5, 5))

        signed = self.restore()
        owner = signed.get_unit(actor.unit_id)
        signed.perform_action(cast)
        while signed.pending_damage_choice is None and signed.pending_chain is not None:
            signed.perform_action(dict(type='chain_skip'))
        prompt = signed.pending_damage_choice
        self.assertEqual(prompt['choice_context']['opossum_smile_step'], 'activate')
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_damage_choice_action(signed)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual(choice['target_unit_id'], 'use')
        signed.perform_action(choice)
        remainder = self.finish_choices(signed, owner, dict(explode='decline', handoff=receiver.unit_id), automatic=True)
        self.assertEqual([row['choice'] for row in remainder if 'choice' in row], ['decline', receiver.unit_id])
        self.assertNotIn(owner.unit_id, signed.units)
        self.assertEqual(owner.get_skill(self.code).uses_this_battle, 1)
        self.assertEqual(signed.get_unit(friend.unit_id).current_hp, 0.25)
        arrival = signed.get_unit(receiver.unit_id)
        self.assertEqual((arrival.position, arrival.has_status('负鼠接力')), (core.Position(5, 5), True))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=len(prompt['options']), choice=choice,
                    verified_components=['OpossumDeathSmile'], samples_wall_cpu_ms=[sample],
                    selection='实际致命穿刺触发遗愿，标准选择发动、放弃伤害，再选择可利用接力的友军'))
        atomic_json(Path('outcome.json'), dict(incoming=cast, forced_blast=control, standard_activate=choice,
                    standard_followup=remainder, friendly_hp=0.25, landing=arrival.position.to_dict()))
