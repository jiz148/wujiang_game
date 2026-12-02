"""The summoned body's actual drain and named-hero riding boundary."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_sacred_magus_beast import SacredMagusBeastAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SacredMagusBeastTraits(SacredMagusBeastAudit):
    def only_real_named_heroes_ride_and_a_real_hit_transfers_partial_mana(self):
        actor, clone, foe = [create_hero(code, player) for code, player in (
            ('excel_r169', 1), ('excel_r169', 1), ('bard', 2))]
        clone.is_summon = clone.is_clone = clone.can_act_on_entry_turn = True
        clone.summoner_id = actor.unit_id
        board = self.make_board([(actor, 5, 5), (clone, 5, 4), (foe, 8, 5)], (actor, foe))
        for background in [unit for unit in board.all_units() if unit not in (actor, clone, foe)][-2:]:
            board.remove_unit(background)
        foe.current_mana = 0.75
        first = self.summon(board, actor, core.Position(6, 5))
        second = self.summon(board, actor, core.Position(6, 4))
        self.assertEqual(len(board.all_units()), 30)
        self.assertEqual(actor.current_mana, 5.5)
        for unit in (clone, second):
            self.assertTrue(unit.can_take_turn_actions(board))
            start = unit.position
            with self.assertRaises(core.ActionError):
                board.perform_action(dict(type='move', unit_id=unit.unit_id, x=6, y=5))
            self.assertEqual((unit.position, unit.normal_move_actions_used), (start, 0))
            self.assertIsNone(board.rider_for(first))
        before_hp = foe.current_hp
        attack = self.attack(first, foe)
        ride = dict(type='move', unit_id=actor.unit_id, x=6, y=5)
        wall, cpu = perf_counter(), process_time()
        self.play(board, attack)
        self.play(board, ride)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertLess(foe.current_hp, before_hp)
        self.assertEqual((foe.current_mana, actor.current_mana, first.current_mana, first.attacks_used), (0, 6.25, 0, 1))
        self.assertIs(board.mounted_unit_for(actor), first)
        self.assertEqual(actor.position, first.position)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], candidates=2, choice=[attack, ride],
                    verified_components=['MagusBeastRideTrait', 'MagusBeastDrainTrait'],
                    samples_wall_cpu_ms=[sample], selection='魔导兽正式攻击吸入不足1的魔力及本体正式登乘'))
        atomic_json(Path('outcome.json'), dict(attack=attack, ride=ride, foe_mana=foe.current_mana,
                    caster_mana=actor.current_mana, beast_mana=first.current_mana, nonheroes_rejected=2))
