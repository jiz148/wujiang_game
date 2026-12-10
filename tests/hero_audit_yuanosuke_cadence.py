"""R214 formal shared free/paid slash uses and Bellflower responses."""
from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position, Trait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SlashPaymentReceipt(Trait):
    def __init__(self):
        super().__init__('斩术正式付款见证')
        self.commits = []

    def on_own_skill_prepaid(self, battle, actor, skill, *, used_extra_turn_use):
        self.commits.append(dict(turn=battle.turn_number, code=skill.code,
                                 remaining_mana=actor.current_mana,
                                 extra=used_extra_turn_use,
                                 ordinary_uses=skill.uses_this_turn))


class YuanosukeCadenceAudit(MirrorCommonAudit):
    codes = ('rose_cut', 'thorn_cut', 'bellflower_cut', 'lily_cut', 'wind_demon_cut')

    def native_board(self, *occupants):
        actor = create_hero('excel_r214', 1)
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = Battle(width=12, height=12)
        battle.fast_ai_simulation = False
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        battle.add_unit(actor, Position(5, 5))
        for unit, xy in occupants:
            battle.add_unit(unit, Position(*xy))
            unit.current_hp = unit.max_health = 12
            unit.base_stats.defense = 4
            unit.current_mana = 0
        battle.configure_turn_order([actor.unit_id, *(unit.unit_id for unit, _ in occupants)])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), actor)
        return battle, actor

    @staticmethod
    def cells(coords):
        return [dict(x=x, y=y) for x, y in coords]

    def slash(self, actor, code):
        patterns = {
            'thorn_cut': [(6, 5), (7, 5), (8, 5), (9, 5)],
            'bellflower_cut': [(6, 5), (6, 4), (6, 6)],
            'lily_cut': [(6, 5), (7, 5), (6, 6), (7, 6)],
        }
        if code == 'wind_demon_cut':
            return self.skill(actor, code, x=5, y=1 if actor.position.y == 5 else 5)
        if code in patterns:
            return self.skill(actor, code, cells=self.cells(patterns[code]))
        return self.skill(actor, code)

    @staticmethod
    def action_budget(actor):
        return (actor.normal_move_actions_used, actor.normal_move_steps_used, actor.attacks_used)

    def all_five_spend_one_use_with_either_mode_and_reset_at_the_next_owner_turn(self):
        center, north, south = [create_hero('bard', 2) for _ in range(3)]
        battle, actor = self.native_board((center, (6, 5)), (north, (5, 0)), (south, (5, 6)))
        payments = SlashPaymentReceipt().bind(actor)
        actor.traits.append(payments)
        first_turn = battle.turn_number
        rows = []

        def settle_one(code, free):
            skill = actor.get_skill(code)
            wind = code == 'wind_demon_cut'
            starting_cell, budget = actor.position, self.action_budget(actor)
            target = (north if starting_cell.y == 5 else south) if wind else center
            before_hp, before_mana = target.current_hp, actor.current_mana
            command = {**self.slash(actor, code), 'payment_code': 'free' if free else 'paid'}
            self.assertEqual(skill.mana_cost_for_payload(battle, actor, command), 0 if free else 1)
            previous_receipt_count = len(payments.commits)
            attack = actor.stat('attack') - int(free)
            expected_hit = battle.damage_rule.calculate_damage(attack, target.stat('defense'))
            self.play(battle, command)
            self.assertEqual(len(payments.commits), previous_receipt_count + 1)
            receipt = payments.commits[-1]
            row = dict(code=code, declared=command, target=target.unit_id, before_mana=before_mana,
                       begin=starting_cell.to_dict(), after_mana=actor.current_mana,
                       end=actor.position.to_dict(), hp_before=before_hp, hp_after=target.current_hp,
                       quota=receipt, normal_action_budget=self.action_budget(actor),
                       expected_actual_hp_loss=expected_hit * (2 if wind else 1))
            rows.append(row)
            atomic_json(Path('outcome.json'), dict(observations=rows))
            self.assertEqual(receipt, dict(turn=battle.turn_number, code=code,
                                           remaining_mana=before_mana - (0 if free else 1),
                                           extra=False, ordinary_uses=1))
            self.assertAlmostEqual(before_hp - target.current_hp, row['expected_actual_hp_loss'])
            self.assertEqual(self.action_budget(actor), budget)
            if wind:
                self.assertEqual(starting_cell.distance_to(actor.position), 4)
            else:
                self.assertEqual(actor.position, starting_cell)

        def reject_both(code):
            before = (actor.position, actor.current_mana, center.current_hp, north.current_hp, south.current_hp,
                      self.action_budget(actor), len(payments.commits))
            for mode in ('free', 'paid'):
                with self.assertRaises(ActionError):
                    battle.perform_action({**self.slash(actor, code), 'payment_code': mode})
            self.assertEqual((actor.position, actor.current_mana, center.current_hp, north.current_hp,
                              south.current_hp, self.action_budget(actor), len(payments.commits)), before)
            rows[-1]['both_modes_rejected'] = True

        for code in self.codes:
            actor.current_mana = 0
            settle_one(code, free=True)
            actor.gain_mana(2)
            self.assertEqual(battle.turn_number, first_turn)
            reject_both(code)
        self.assertEqual((actor.position, self.action_budget(actor)), (Position(5, 1), (0, 0, 0)))
        self.advance(battle, actor)
        self.assertGreater(battle.turn_number, first_turn)
        self.assertIs(battle.current_turn_unit(), actor)
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=5, y=5))
        for code in self.codes:
            actor.current_mana = 0
            with self.assertRaises(ActionError):
                battle.perform_action({**self.slash(actor, code), 'payment_code': 'paid'})
            actor.gain_mana(2)
            settle_one(code, free=False)
            reject_both(code)
        self.assertEqual((actor.position, actor.attacks_used, actor.normal_move_actions_used), (Position(5, 1), 0, 1))
        atomic_json(Path('outcome.json'), dict(first_owner_turn=first_turn, next_owner_turn=battle.turn_number,
                    normal_movement_attacks_untouched=True, fee_fixture='零魔实测付费被拒，经正式补魔后成功。',
                    observations=rows))

    def bellflower_rejects_bad_cell_sets_and_retains_protection_without_evasion(self):
        evader = create_hero('excel_r168', 2)
        protector = create_hero('bard', 2)
        battle, actor = self.native_board((evader, (6, 5)), (protector, (6, 4)))
        evader.current_mana, protector.current_mana, actor.current_mana = 0.5, 1, 0
        skill = actor.get_skill('bellflower_cut')
        invalid = [
            [(6, 5), (6, 5), (6, 4)],
            [(6, 5), (6, 4), (7, 5)],
            [(6, 5), (6, 4)],
        ]
        rejected = []
        for coords in invalid:
            with self.assertRaises(ActionError) as caught:
                battle.perform_action(self.skill(actor, skill.code, cells=self.cells(coords)))
            rejected.append(dict(cells=self.cells(coords), reason=str(caught.exception)))
        self.assertEqual((actor.current_mana, skill.uses_this_turn, evader.current_hp, protector.current_hp),
                         (0, 0, 12, 12))
        command = self.skill(actor, skill.code, cells=self.cells([(6, 5), (6, 4), (6, 6)]))
        battle.perform_action(command)
        window = battle.pending_chain
        self.assertIsNotNone(window)
        choices = {unit: [option.action_code for option in options]
                   for unit, options in window.options_by_unit.items()}
        self.assertTrue(window.queued_action.payload['cannot_evade'])
        self.assertIn('protection', choices[protector.unit_id])
        self.assertNotIn('evasion', choices.get(evader.unit_id, []))
        self.assertEqual(window.current_unit_id(), protector.unit_id)
        battle.perform_action(dict(type='chain_react', unit_id=protector.unit_id,
                                   action_code='protection', target_unit_id=protector.unit_id))
        self.settle(battle)
        result = dict(rejected=rejected, accepted=command, choices=choices,
                      protector_hp=protector.current_hp, protector_mana=protector.current_mana,
                      protector_shields=protector.total_shields(),
                      evader_hp=evader.current_hp, evader_mana=evader.current_mana)
        atomic_json(Path('outcome.json'), result)
        self.assertEqual((protector.current_hp, protector.current_mana, protector.total_shields()), (12, 0, 1))
        self.assertEqual((evader.current_mana, evader.position), (0.5, Position(6, 5)))
        self.assertLess(evader.current_hp, 12)
