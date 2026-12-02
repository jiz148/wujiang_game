"""R159 偶然事件的正式强制选择、费用和下游连锁。"""

import random
from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SirCoincidenceAudit(GreatGodChoices):
    def coincidence_payload(self, battle, actor, controlled, code, cells):
        skill = actor.get_skill('r159_coincidence')
        inner = next(action for target, action, _ in skill.choices(battle, actor)
                     if target is controlled and action.get('skill_code') == code
                     and {(cell['x'], cell['y']) for cell in action.get('cells', [])} == cells)
        return dict(type='skill', unit_id=actor.unit_id, skill_code=skill.code,
                    target_unit_id=controlled.unit_id, option_code=skill.option_code(inner))

    def coincidence_forces_paid_friendly_pierce(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        sir = create_hero('excel_r159', 1)
        forced = create_hero('excel_r158', 2)
        first, second = (create_hero('elite_soldier', 2) for _ in range(2))
        battle.add_unit(sir, core.Position(2, 2))
        battle.add_unit(forced, core.Position(6, 5))
        battle.add_unit(first, core.Position(7, 5))
        battle.add_unit(second, core.Position(8, 5))
        moved_ally = create_hero('elite_soldier', 1)
        battle.add_unit(moved_ally, core.Position(14, 13))
        for i in range(25):
            ally = create_hero('elite_soldier', 1)
            battle.add_unit(ally, core.Position(i % 13, 13 + i // 13))
        battle.configure_turn_order([unit.unit_id for unit in (sir, forced, first, second)])
        battle.start_battle()
        forced.current_mana = 1.5
        forced.magic_immunity = True
        for target in (first, second):
            target.base_stats.defense = 2
            target.current_hp = 0.5
        for y in (14, 13, 14):
            battle.perform_action(dict(type='skill', unit_id=sir.unit_id, skill_code='r159_guidance',
                                       target_unit_id=moved_ally.unit_id, x=14, y=y))
            self.settle(battle)
        self.assertEqual(sir.get_skill('r159_guidance').uses_this_turn, 3)
        control = self.coincidence_payload(battle, sir, forced, 'pierce', {(7, 5), (8, 5)})

        def play(board, action):
            actor = board.get_unit(sir.unit_id)
            enemy = board.get_unit(forced.unit_id)
            turn_number = board.turn_number
            coincidence = actor.get_skill('r159_coincidence')
            self.assertIs(board.current_turn_unit(), actor)
            self.assertEqual((actor.current_mana, enemy.current_mana), (0, 1.5))
            self.assertFalse(enemy.can_take_turn_actions(board))
            chosen_enemy, inner = coincidence.selected(board, actor, action)
            self.assertIs(chosen_enemy, enemy)
            self.assertEqual(inner.get('skill_code'), 'pierce')
            self.assertEqual({(cell['x'], cell['y']) for cell in inner['cells']}, {(7, 5), (8, 5)})
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((board.turn_number, board.active_player), (turn_number, actor.player_id))
            self.assertIs(board.current_turn_unit(), actor)
            self.assertFalse(enemy.can_take_turn_actions(board))
            self.assertEqual((actor.current_mana, enemy.current_mana), (0, 0))
            pierce = enemy.get_skill('pierce')
            self.assertEqual((pierce.uses_this_turn, pierce.uses_this_battle), (1, 1))
            self.assertEqual((coincidence.uses_this_turn, coincidence.uses_this_battle), (1, 1))
            self.assertTrue(enemy.magic_immunity)
            self.assertEqual(enemy.position, core.Position(6, 5))
            for victim in (first, second):
                self.assertNotIn(victim.unit_id, board.units)
            with self.assertRaisesRegex(core.ActionError, '本回合使用次数已满'):
                board.perform_action(control)
            return dict(turn=turn_number, turn_actor=actor.unit_id, controlled=enemy.unit_id,
                        executed=inner, target_casualties=[first.unit_id, second.unit_id],
                        controlled_mana_spent=1.5, controlled_uses=[1, 1], caster_mana_spent=0,
                        caster_uses=[1, 1], control_ignores_magic_immunity=True)

        self.compare(battle, sir, '指引已用尽，敌将只够支付一次穿刺，能同时破坏身边的两名残血队友',
                     control, play)

    def coincidence_order_unreactable_but_effect_chainable(self):
        sir = create_hero('excel_r159', 1)
        forced = create_hero('elite_soldier', 2)
        victim = create_hero('excel_r156', 2)
        battle = core.Battle(width=12, height=12)
        battle.add_unit(sir, core.Position(3, 3))
        battle.add_unit(forced, core.Position(5, 3))
        battle.add_unit(victim, core.Position(6, 3))
        battle.configure_turn_order([unit.unit_id for unit in (sir, forced, victim)])
        battle.start_battle()
        order = self.coincidence_payload(battle, sir, forced, 'machine_gun', {(6, 3), (7, 3), (8, 3)})
        hp_before = victim.current_hp
        self.assertIs(battle.current_turn_unit(), sir)
        battle.perform_action(order)
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        queued = chain.queued_action
        self.assertEqual((queued.actor_id, queued.payload.get('skill_code')), (forced.unit_id, 'machine_gun'))
        self.assertEqual(queued.source_player_id, sir.player_id)
        self.assertIn(victim.unit_id, queued.target_unit_ids)
        self.assertIn(victim.unit_id, chain.pending_reactor_ids)
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != victim.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        destination = core.Position(6, 4)
        response = dict(type='chain_react', unit_id=victim.unit_id,
                        action_code='hisoka_reactive_move', **destination.to_dict())
        battle.perform_action(response)
        self.settle(battle)
        self.assertEqual((victim.position, victim.current_hp), (destination, hp_before))
        self.assertEqual(victim.get_skill('hisoka_reactive_move').uses_this_turn, 1)
        self.assertEqual(forced.get_skill('machine_gun').uses_this_turn, 1)
        self.assertEqual(sir.get_skill('r159_coincidence').uses_this_turn, 1)
        self.assertIs(battle.current_turn_unit(), sir)
        atomic_json(Path('outcome.json'), dict(
            order=order, first_chain_source=queued.actor_id, first_chain_skill='machine_gun',
            first_chain_targets=queued.target_unit_ids, actual_reaction=response,
            victim_hp_before=hp_before, victim_hp_after=victim.current_hp,
            victim_position=victim.position.to_dict(), forced_machine_gun_uses=1,
            coincidence_uses=1, turn_actor=sir.unit_id,
        ))
