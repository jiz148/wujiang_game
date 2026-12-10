"""R222 formal repair and ion-shield clock boundaries."""

from pathlib import Path

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FactoryBoundaries(Factory):
    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def advance_to_reactor(self, battle, actor):
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != actor.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)

    def repair_at_most_once_until_the_next_owner_turn(self):
        battle, actor, _, attacker = self.board()
        casualties = [create_hero('excel_r221', 1) for _ in range(2)]
        for target, x in zip(casualties, (8, 10)):
            battle.add_unit(target, core.Position(x, 8))
        battle.configure_turn_order([actor.unit_id, attacker.unit_id])
        battle.start_battle()
        for target in casualties:
            battle.resolve_damage(core.DamageContext(source=None, target=target, attack_power=0, raw_damage=99,
                                  is_skill=False, from_field_effect=True, action_name='维修回合对照'))
        repair = actor.get_skill('electronic_repair')
        self.assertCountEqual(repair.destroyed_candidates(battle), casualties)
        first, second = casualties
        starts = [core.Position(4, 4), core.Position(5, 4)]
        actions = [dict(type='skill', unit_id=actor.unit_id, skill_code=repair.code,
                        revive_unit_id=unit.unit_id, **cell.to_dict()) for unit, cell in zip(casualties, starts)]
        first_turn = battle.turn_number
        self.play(battle, actions[0])
        self.assertIs(battle.units[first.unit_id], first)
        self.assertIn(starts[1], repair.legal_destinations(battle, actor, second))
        with self.assertRaises(core.ActionError):
            battle.perform_action(actions[1])
        self.assertEqual((actor.current_mana, repair.uses_this_turn, repair.uses_this_battle), (0, 1, 1))
        self.assertIn(second, battle.destroyed_units)
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), attacker)
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual(repair.uses_this_turn, 0)
        self.play(battle, actions[1])
        self.assertIs(battle.units[second.unit_id], second)
        self.assertEqual((second.position, second.current_hp, repair.uses_this_turn, repair.uses_this_battle),
                         (starts[1], second.max_health, 1, 2))
        atomic_json(Path('outcome.json'), dict(actions=actions, same_turn_denied=True, first_turn=first_turn,
                    next_owner_turn=battle.turn_number, uses=repair.uses_this_battle))

    def ion_shield_is_restored_for_a_second_enemy_turn(self):
        battle, actor, ally, attacker = self.board(reacting=True)
        next_enemy = create_hero('elite_soldier', 2)
        battle.add_unit(next_enemy, core.Position(3, 1))
        battle.configure_turn_order([unit.unit_id for unit in (attacker, next_enemy, actor, ally)])
        attacker.base_stats.mana = attacker.current_mana = 4
        for unit in (actor, ally):
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 1
        battle.start_battle()
        attacker.current_mana = 4
        next_enemy.base_stats.attack = 8
        skill = actor.get_skill('ion_shield')
        pierce = dict(type='skill', unit_id=attacker.unit_id, skill_code='pierce',
                      cells=[dict(x=x, y=2) for x in (3, 4)])
        shield = dict(type='chain_react', unit_id=actor.unit_id, action_code=skill.code,
                      target_unit_ids=[actor.unit_id, ally.unit_id])
        for expected_uses in (1, 2):
            battle.perform_action(pierce)
            self.advance_to_reactor(battle, actor)
            self.play(battle, shield)
            self.assertEqual((skill.uses_this_turn, actor.current_hp, ally.current_hp), (expected_uses, 8, 8))
        first_turn = battle.turn_number
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), next_enemy)
        incoming = dict(type='attack', unit_id=next_enemy.unit_id, target_unit_id=ally.unit_id)
        battle.perform_action(incoming)
        self.advance_to_reactor(battle, actor)
        self.assertEqual((skill.uses_this_turn, skill.uses_this_battle), (0, 2))
        self.assertIn(skill.code, {entry['action_code'] for entry in battle.reaction_snapshot_for(actor)['actions']})
        with self.assertRaises(core.ActionError):
            battle.perform_action(shield)
        self.play(battle, shield | {'target_unit_ids': [ally.unit_id]})
        self.assertEqual((actor.current_mana, ally.current_hp, skill.uses_this_turn, skill.uses_this_battle),
                         (0, 8, 1, 3))
        self.assertEqual((actor.total_shields(), ally.total_shields()), (0, 0))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, first_enemy_turn=first_turn,
                    second_enemy_turn=battle.turn_number, uses=skill.uses_this_battle, ally_hp=ally.current_hp))
