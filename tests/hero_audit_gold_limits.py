"""Verify independent free actions and actual second resurrection."""

from pathlib import Path

from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class GoldHornLimits(GoldHornAudit):
    def common_buff_limits(self):
        gold = create_hero('excel_r148', 1)
        distant = create_hero('elite_soldier', 2)
        battle = self.make_board([(gold, 5, 5), (distant, 11, 5)], (gold, distant))
        distance, defense = gold.normal_move_distance(), gold.stat('defense')
        gold.current_mana = 4
        for code in ('shensu', 'harden'):
            action = dict(type='skill', unit_id=gold.unit_id, skill_code=code)
            before = gold.current_mana
            battle.perform_action(action)
            self.settle(battle)
            self.assertEqual(gold.current_mana, before - 1)
            with self.assertRaises(core.ActionError):
                battle.perform_action(action)
            self.assertEqual(gold.current_mana, before - 1)
        self.assertEqual(gold.position, core.Position(5, 5))
        self.assertFalse(gold.move_used)
        self.assertEqual((gold.normal_move_distance(), gold.stat('defense')), (distance + 3, defense + 1))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.advance(battle, gold)
        self.assertEqual((gold.normal_move_distance(), gold.stat('defense')), (distance, defense + 1))
        self.assertTrue(gold.get_skill('shensu').can_use(battle, gold)[0])
        self.assertFalse(gold.get_skill('harden').can_use(battle, gold)[0])
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.advance(battle, gold)
        self.assertEqual(gold.stat('defense'), defense)
        self.assertTrue(gold.get_skill('harden').can_use(battle, gold)[0])

    def hole_follows_the_owner(self):
        battle, gold, _, _, far = self.revived_board()
        hole = gold.get_skill('hell_gold_hole')
        expected = {core.Position(x, y) for x in range(1, 12) for y in range(1, 12)}
        self.assertEqual(set(hole.get_target_cells_for_payload(battle, gold, {})), expected)
        battle.perform_action(dict(type='skill', unit_id=gold.unit_id, skill_code=hole.code))
        self.settle(battle)
        self.assertFalse(far.cannot_move)
        battle.perform_action(dict(type='move', unit_id=gold.unit_id, x=7, y=6))
        self.settle(battle)
        self.assertEqual(gold.position, core.Position(7, 6))
        self.assertTrue(far.cannot_move)
        self.assertFalse(far.get_skill('pierce').can_use(battle, far)[0])

    def free_pressure_after_paid(self):
        battle, gold, killer, _, _ = self.death_board()
        gold.current_mana = 1
        paid, free = (gold.get_skill(code) for code in ('hell_pressure', 'hell_pressure_free'))
        battle.perform_action(dict(type='attack', unit_id=killer.unit_id, target_unit_id=gold.unit_id))
        self.assertFalse(free.can_react_to(battle, gold, battle.pending_chain.queued_action)[0])
        battle.perform_action(dict(type='chain_react', unit_id=gold.unit_id, action_code=paid.code))
        self.settle(battle)
        self.assertEqual((gold.current_mana, paid.uses_this_turn, free.uses_this_turn), (0, 1, 0))
        self.assertEqual(killer.position, core.Position(4, 6))
        battle.perform_action(dict(type='skill', unit_id=killer.unit_id, skill_code='pierce',
                                   cells=[{'x': 5, 'y': 6}, {'x': 6, 'y': 6}]))
        self.assertIsNotNone(battle.pending_chain)
        queued = battle.pending_chain.queued_action
        self.assertTrue(free.can_react_to(battle, gold, queued)[0])
        battle.perform_action(dict(type='chain_react', unit_id=gold.unit_id, action_code=free.code))
        self.settle(battle)
        self.assertEqual((gold.current_mana, paid.uses_this_turn, free.uses_this_turn), (0, 1, 1))
        self.assertEqual(gold.current_hp, 0.25)
        self.assertFalse(free.can_react_to(battle, gold, queued)[0])

    def second_rebirth_resets_and_ai_chooses(self):
        battle, gold, killer, _, _ = self.revived_board()
        killer.max_health = killer.current_hp = 40
        hole = gold.get_skill('hell_gold_hole')
        battle.perform_action(dict(type='skill', unit_id=gold.unit_id, skill_code=hole.code))
        self.settle(battle)
        for _ in range(4):
            self.advance(battle, gold)
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
        self.assertEqual(hole.uses_this_battle, 1)
        self.assertFalse(gold.has_status('地狱黑洞'))
        self.advance(battle, killer)
        gold.current_hp = 0.25
        battle.perform_action(dict(type='skill', unit_id=killer.unit_id, skill_code='pierce',
                                   cells=[{'x': 6, 'y': 6}, {'x': 7, 'y': 6}]))
        self.settle(battle)
        self.assertFalse(gold.alive)
        self.assertEqual(hole.uses_this_battle, 1)
        battle.perform_action({'type': 'end_turn'})
        prompt = battle.current_respawn_prompt()
        self.assertIsNotNone(prompt)
        options = list(prompt.options)
        control = core.Position(2, 3)
        self.assertIn(control, options)
        self.assertNotIn(core.Position(2, 2), options)
        restored = snapshots.loads(snapshots.dumps(battle))
        manual_action = dict(type='respawn_select', unit_id=gold.unit_id, **control.to_dict())
        battle.perform_action(manual_action)
        self.assertEqual((gold.position, gold.current_mana, hole.uses_this_battle), (control, 0, 0))
        restored_gold = restored.get_unit(gold.unit_id)
        choice = ai.choose_respawn_action(restored, restored_gold, options, 'standard')
        self.assertIsNotNone(choice)
        selected = core.Position(choice['x'], choice['y'])
        self.assertIn(selected, options)
        restored.perform_action(choice)
        self.assertEqual((restored_gold.position, restored_gold.current_mana, restored_gold.player_id), (selected, 0, 1))
        self.assertEqual(restored_gold.get_skill('hell_gold_hole').uses_this_battle, 0)
        atomic_json(Path('outcome.json'), dict(manual=manual_action, standard_choice=choice,
                                              legal_options=len(options), before=1, after=0))
