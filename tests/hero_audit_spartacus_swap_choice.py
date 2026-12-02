"""R196 optional skill swap after genuine harm, a shield, and real healing."""

from hashlib import sha256
from pathlib import Path
import random
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_spartacus_shatter import SpartacusShatterAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class SpartacusSwapChoice(SpartacusShatterAudit):
    @staticmethod
    def signed_state(board, owner_id):
        counters = core._id_counter.peek(), base._unit_counter.peek()
        return snapshots.dumps((board, owner_id, {}, random.getstate(), counters))

    @staticmethod
    def strike(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def standard_skill_swap_protects_spartacus_from_the_same_enemy_followup(self):
        owner, robust, unsafe, enemy = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('bard', 1), ('bard', 1), ('excel_r164', 2)))
        front, retreat, exposed = (core.Position(*point) for point in ((5, 5), (2, 8), (7, 7)))
        board = self.shatter_board([(owner, 5, 5), (robust, 2, 8), (unsafe, 7, 7), (enemy, 7, 5)],
                                   (enemy, owner, robust, unsafe), signed=True)
        self.setup(owner, 0.75, defense=5)
        self.setup(robust, 4, defense=6)
        self.setup(unsafe, 4, defense=3)
        enemy.base_stats.attack, enemy.current_mana, enemy.cannot_move = 5, 1.5, True
        incoming = self.skill(enemy, 'pierce', cells=[dict(x=x, y=5) for x in (6, 5)])
        queued = board.build_queued_action(incoming)
        self.assertEqual(queued.target_unit_ids, [owner.unit_id])
        self.assertFalse(queued.payload.get('ignore_shield'))
        board.perform_action(incoming)
        self.reach_effect_or_choice(board)
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('optional_swap', owner.unit_id))
        options = list(prompt['options'])
        self.assertCountEqual(options, [robust.unit_id, unsafe.unit_id])
        self.save_board(board, owner, '30单位，正式受穿刺后选择换位。攻方具有下一次真实普攻，只换远处厚守队友能保双方。')

        def settle(world, decision, *, trace=False):
            actor, guard, opponent = (world.get_unit(unit.unit_id) for unit in (owner, robust, enemy))
            damage = []
            trigger = core.Battle.resolve_damage

            def observe(live, ctx):
                observed = trigger(live, ctx)
                if live is world and ctx.target is actor and ctx.is_skill and 'pierce' in ctx.tags:
                    damage.append((ctx.target.position, observed.actual_damage, ctx.target.current_hp))
                return observed

            if trace:
                with patch.object(core.Battle, 'resolve_damage', observe):
                    world.perform_action(decision)
                    self.reach_effect_or_choice(world)
                self.assertTrue(damage)
                self.assertEqual(set(damage), {(front, 0.5, 0.25)})
            else:
                world.perform_action(decision)
                self.reach_effect_or_choice(world)
            self.assertIsNone(world.pending_damage_choice)
            self.assertIs(world.current_turn_unit(), opponent)
            self.assertEqual((actor.current_hp, opponent.current_mana, opponent.get_skill('pierce').uses_this_turn),
                             (0.25, 0, 1))
            target_id = decision['target_unit_id']
            if target_id == robust.unit_id:
                self.assertEqual((actor.position, guard.position), (retreat, front))
                with self.assertRaises(core.ActionError):
                    world.perform_action(self.strike(opponent, actor))
                self.assertEqual(opponent.attacks_used, 0)
                reply = self.strike(opponent, guard)
                self.play(world, reply)
                self.assertEqual((actor.current_hp, guard.current_hp, opponent.attacks_used), (0.25, 3.75, 1))
            else:
                self.assertEqual(actor.position, front if target_id == 'decline' else exposed)
                reply = self.strike(opponent, actor)
                self.play(world, reply)
                self.assertFalse(actor.alive)
                self.assertNotIn(actor.unit_id, world.units)
            return dict(choice=decision, followup=reply, spartacus_hp=actor.current_hp,
                        ally_hp=guard.current_hp, died=actor.unit_id not in world.units,
                        owner_cell=actor.position and actor.position.to_dict()), damage

        manual, first_damage = settle(board, self.response(owner, robust.unit_id), trace=True)
        wrong, _ = settle(self.restore(), self.response(owner, unsafe.unit_id))
        decline, _ = settle(self.restore(), self.response(owner, 'decline'))
        live = self.restore()
        units = len(live.all_units())
        before = self.signed_state(live, owner.unit_id)
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_damage_choice_action(live)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        after = self.signed_state(live, owner.unit_id)
        differences = ([] if before == after else
                       snapshots.state_differences(snapshots.loads(before), snapshots.loads(after)))
        outcome = dict(incoming=incoming, options=options, manual=manual, wrong_partner=wrong,
                       decline=decline, standard_choice=chosen,
                       damage_before_swap=[dict(cell=cell.to_dict(), hp_lost=amount, hp_left=health)
                                           for cell, amount, health in first_damage],
                       snapshot_before=sha256(before).hexdigest(), snapshot_after=sha256(after).hexdigest(),
                       state_differences=differences)
        atomic_json(Path('outcome.json'), outcome)
        self.assertFalse(differences)
        observed, _ = settle(live, chosen)
        atomic_json(Path('outcome.json'), outcome | dict(standard_result=observed))
        self.assertEqual(chosen, self.response(owner, robust.unit_id))
        self.assertEqual(observed, manual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units, seed=self.audit_spec['seed'],
                    candidates=len(options) + 1, choice=chosen, samples_wall_cpu_ms=[sample],
                    verified_components=['SpartacusSkillSwapTrait'],
                    selection='真实穿刺后完整标准选能保住斯巴达克斯及原地承伤者的换位'))

    def shielded_pierce_does_not_open_swap_but_actual_healing_does(self):
        owner, partner, enemy = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('bard', 1), ('excel_r164', 2)))
        board = self.shatter_board([(owner, 5, 5), (partner, 10, 7), (enemy, 7, 5)],
                                   (enemy, owner, partner))
        self.setup(owner, 4, defense=5, shields=1)
        enemy.current_mana, enemy.base_stats.attack = 1.5, 5
        incoming = self.skill(enemy, 'pierce', cells=[dict(x=x, y=5) for x in (6, 5)])
        board.perform_action(incoming)
        self.reach_effect_or_choice(board)
        shield = dict(hp=owner.current_hp, shields=owner.total_shields(), payer_mana=enemy.current_mana,
                      position=owner.position.to_dict(), pending=board.pending_damage_choice)
        self.assertEqual(shield, dict(hp=4, shields=0, payer_mana=0, position=dict(x=5, y=5), pending=None))

        caster, healer, distant, foe = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('bard', 1), ('bard', 1), ('bard', 2)))
        healed = self.shatter_board([(caster, 5, 5), (healer, 5, 4), (distant, 10, 7), (foe, 12, 7)],
                                     (healer, caster, foe))
        self.setup(caster, 4, defense=5)
        caster.current_hp, healer.current_mana = 3.5, 1
        help_action = self.skill(healer, 'heal', target_unit_id=caster.unit_id)
        healed.perform_action(help_action)
        self.reach_effect_or_choice(healed)
        prompt = healed.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('optional_swap', caster.unit_id))
        self.assertIn(distant.unit_id, prompt['options'])
        healed.perform_action(self.response(caster, distant.unit_id))
        self.reach_effect_or_choice(healed)
        self.assertIsNone(healed.pending_damage_choice)
        observed = dict(hp=caster.current_hp, healer_mana=healer.current_mana, own_mana=caster.current_mana,
                        owner=caster.position.to_dict(), ally=distant.position.to_dict())
        atomic_json(Path('outcome.json'), dict(pierce=incoming, shield=shield, heal=help_action, healed=observed))
        self.assertEqual(observed, dict(hp=3.75, healer_mana=0, own_mana=0,
                                        owner=dict(x=10, y=7), ally=dict(x=5, y=5)))
        self.assertFalse(caster.has_status('斯巴达克斯双攻'))
