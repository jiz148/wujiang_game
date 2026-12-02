"""R189: actual damage receipts, slot ownership and mana refunds."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class StrawmanReceiptsAudit(MirrorCommonAudit):
    end_code = 'QuickStrawmanTurnTrait'
    mana_code = 'QuickStrawmanManaTrait'

    @staticmethod
    def attack(actor, victim):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=victim.unit_id)

    def off_turn_counter_finishes_the_parent_action_before_ending_the_strawmans_slot(self):
        actor, counter, next_owner = (create_hero(code, side) for code, side in (
            ('excel_r189', 1), ('excel_r187', 2), ('bard', 1)))
        world = self.make_board([(actor, 5, 5), (counter, 6, 5), (next_owner, 12, 4)],
                                (actor, next_owner, counter))
        actor.current_hp = actor.max_health = 3
        actor.current_mana = counter.current_mana = 0
        counter.current_hp = counter.max_health = 3
        counter.base_stats.attack, counter.base_stats.defense = 6, 2
        incoming = self.attack(actor, counter)
        answer = dict(type='chain_react', unit_id=counter.unit_id, action_code='counter')
        self.save_board(world, actor, '30单位。稻草人本人轮普攻，敌方首领真实反击。有盾和无盾两支保持其余相同。')

        def settle(board, shield):
            straw, defender = (board.get_unit(unit.unit_id) for unit in (actor, counter))
            straw.shields = shield
            board.perform_action(incoming)
            self.assertIs(board.current_turn_unit(), straw)
            self.assertEqual(board.pending_chain.current_unit_id(), defender.unit_id)
            options = board.reaction_snapshot_for(defender)['actions']
            self.assertIn('counter', {item['action_code'] for item in options})
            wall, cpu = perf_counter(), process_time()
            self.play(board, answer)
            sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            active = board.current_turn_unit().unit_id
            return dict(actor_hp=straw.current_hp, actor_mp=straw.current_mana, counter_hp=defender.current_hp,
                        acting_after=active, remaining_shield=straw.total_shields()), sample, len(options)

        shield, _, _ = settle(self.restore(), 1)
        stopped, sample, count = settle(world, 0)
        atomic_json(Path('outcome.json'), dict(source=counter.unit_id, original=incoming, reaction=answer,
                    shielded=shield, unshielded=stopped))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=count, choice=answer, verified_components=[self.end_code],
                    samples_wall_cpu_ms=[sample], selection='正式反击与原普攻结算后由稻草人本人轮交给下一个友方武将'))
        self.assertEqual(shield, dict(actor_hp=3, actor_mp=1, counter_hp=2.5,
                                     acting_after=actor.unit_id, remaining_shield=0))
        self.assertEqual(stopped, dict(actor_hp=2, actor_mp=1, counter_hp=2.5,
                                      acting_after=next_owner.unit_id, remaining_shield=0))

    def a_lethal_hit_still_ends_the_attacking_hero_slot(self):
        attacker, strawman, next_owner = (create_hero(code, side) for code, side in (
            ('bard', 1), ('excel_r189', 2), ('bard', 2)))
        world = self.make_board([(attacker, 5, 5), (strawman, 6, 5), (next_owner, 8, 5)],
                                (attacker, strawman, next_owner))
        attacker.base_stats.attack, attacker.current_mana = 8, 0
        strawman.current_hp, strawman.current_mana, strawman.shields = 0.25, 0, 0
        action = self.attack(attacker, strawman)
        self.save_board(world, strawman, '30单位。对方本人轮尚可移动，普通攻击实际击破稻草人；本应交给存活的下一行动武将。')
        before = world.turn_number
        completed_before = world.completed_turns
        self.assertTrue(world.action_snapshot_for(attacker)['can_move'])
        self.play(world, action)
        actual = world.current_turn_unit()
        atomic_json(Path('outcome.json'), dict(incoming=action, original_actor=attacker.unit_id,
                    expected_next=next_owner.unit_id, actual_next=actual.unit_id if actual else None,
                    destroyed=strawman.unit_id not in world.units, before_turn=before, after_turn=world.turn_number,
                    completed_before=completed_before, completed_after=world.completed_turns))
        self.assertNotIn(strawman.unit_id, world.units)
        self.assertIs(actual, next_owner)
        self.assertEqual(world.completed_turns, completed_before + 1)

    def standard_paid_pierce_refunds_each_real_recipient_and_caps_current_mana(self):
        actor, first, second = (create_hero(code, side) for code, side in (
            ('excel_r189', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (first, 6, 5), (second, 7, 5)], (actor, first, second))
        actor.cannot_move = True
        actor.get_skill('harvest_autumn').uses_this_battle = 1
        actor.get_skill('corn_bomb').cooldown_remaining = 2
        actor.current_mana = 1.5
        for enemy in (first, second):
            enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.25, 0, 1
        cast = self.skill(actor, 'pierce', cells=[dict(x=6,y=5), dict(x=7,y=5)])
        self.save_board(board, actor, '30单位，1.5魔，两名可真实击破的穿刺目标。受伤回魔按实际受体计数。')

        def settle(world, choice):
            owner = world.get_unit(actor.unit_id)
            queued = world.build_queued_action(choice)
            self.assertCountEqual(queued.target_unit_ids, [first.unit_id, second.unit_id])
            before = owner.current_mana
            wall, cpu = perf_counter(), process_time()
            self.play(world, choice)
            sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            results = {unit.unit_id: (world.units[unit.unit_id].current_hp,
                                      world.units[unit.unit_id].total_shields()) if unit.unit_id in world.units
                                      else (0, 0) for unit in (first, second)}
            return dict(before=before, after=owner.current_mana, result=results,
                        uses=owner.get_skill('pierce').uses_this_turn), sample

        manual, _ = settle(board, cast)
        blocked = self.restore()
        blocked.get_unit(second.unit_id).shields = 1
        shield_result, _ = settle(blocked, cast)
        capped = self.restore()
        capped.get_unit(actor.unit_id).current_mana = 4
        cap_result, _ = settle(capped, cast)
        standard = self.restore()
        selected, _ = ai.choose_turn_bundle_action(standard, standard.current_turn_bundle_units(), 'standard')
        outcome = dict(manual=manual, shield=shield_result, cap=cap_result, standard_choice=selected)
        atomic_json(Path('outcome.json'), outcome)
        self.assertEqual((selected or {}).get('skill_code'), 'pierce')
        actual, sample = settle(standard, selected)
        outcome['standard_result'] = actual
        atomic_json(Path('outcome.json'), outcome)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=1, choice=selected, verified_components=[self.mana_code],
                    samples_wall_cpu_ms=[sample], selection='正式穿刺两名受体分别实际受伤后回魔'))
        self.assertEqual(manual, dict(before=1.5, after=2, uses=1,
                                      result={first.unit_id: (0, 0), second.unit_id: (0, 0)}))
        self.assertEqual(shield_result, dict(before=1.5, after=1, uses=1,
                                             result={first.unit_id: (0, 0), second.unit_id: (0.25, 0)}))
        self.assertEqual(cap_result, dict(before=4, after=4, uses=1,
                                           result={first.unit_id: (0, 0), second.unit_id: (0, 0)}))
        self.assertEqual(actual, manual)
