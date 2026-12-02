"""R175 point generation and real multi-ally reaction windows."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SwordReactionEntrant(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('必胜之剑原受体对照')
        self.evader_id = evader.unit_id
        self.entrant_id = entrant.unit_id
        self.location = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        sword = (declared.payload.get('skill_code') == 'hope_victory_sword'
                 or declared.payload.get('hope_victory_target_id') == self.evader_id)
        if sword and reaction.actor_id == self.evader_id and reaction.payload.get('action_code') == 'evasion':
            battle.move_unit(battle.get_unit(self.entrant_id), self.location, via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, max_distance=1)


class ShieldGrantReceipt(core.Trait):
    def __init__(self, targets):
        super().__init__('奇异盾结算见证')
        self.target_ids = tuple(unit.unit_id for unit in targets)
        self.shields = None

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if reaction.actor_id == self.target_ids[0] and reaction.payload.get('action_code') == 'hope_strange_shield':
            self.shields = tuple(battle.get_unit(unit_id).temporary_shields for unit_id in self.target_ids)


class HopeSwordShieldAudit(MirrorCommonAudit):
    def standard_builds_resources_and_hits_the_whole_ring(self):
        actor, east, west, ally, witness = [create_hero(code, side) for code, side in (
            ('excel_r175', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 1), ('bard', 2))]
        board = self.make_board([(actor, 5, 5), (east, 6, 4), (west, 4, 6), (ally, 6, 5),
                                 (witness, 7, 5)], (actor, witness))
        actor.current_mana, actor.cannot_move = 0.5, True
        actor.attacks_used = actor.attack_actions_per_turn()
        east.base_stats.defense = west.base_stats.defense = 2
        east.current_mana = west.current_mana = witness.current_mana = 0
        ally.max_health = ally.current_hp = 2
        ally.base_stats.defense = 4
        code = 'hope_victory_sword'
        cast = self.skill(actor, code)
        start_points = actor.mana_points
        start_hp = actor.current_hp
        outside_hp = witness.current_hp
        entry = next(item for item in board.action_snapshot_for(actor)['actions'] if item['code'] == code)
        self.assertCountEqual(entry['preview']['cells'], [dict(x=x, y=y) for x in (4, 5, 6) for y in (4, 5, 6)
                                                          if (x, y) != (5, 5)])
        self.assertFalse(entry['preview']['requires_target'])

        def resolve(world, action):
            owner, friend, outside = [world.get_unit(unit.unit_id) for unit in (actor, ally, witness)]
            selected = owner.get_skill(code)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids,
                                  (east.unit_id, west.unit_id, friend.unit_id))
            self.play(world, action)
            self.assertNotIn(east.unit_id, world.units)
            self.assertNotIn(west.unit_id, world.units)
            self.assertEqual((friend.current_hp, owner.current_hp, outside.current_hp), (1.75, start_hp, outside_hp))
            self.assertEqual((owner.mana_points, owner.current_mana, selected.uses_this_turn), (start_points + 1, 1.5, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.assertEqual((owner.mana_points, owner.current_mana), (start_points + 1, 1.5))
            self.advance(world, owner)
            self.assertEqual(selected.uses_this_turn, 0)
            owner.current_mana = 4.5
            self.play(world, cast)
            self.assertEqual((friend.current_hp, owner.mana_points, owner.current_mana), (1.5, start_points + 2, 5))
            return dict(defeated=[east.unit_id, west.unit_id], ally_hp=friend.current_hp, points=owner.mana_points,
                        mana=owner.current_mana, outside_hp=outside.current_hp)

        self.compare(board, actor, '普攻额度已用、魔不足，必胜之剑双杀并回魔积点，附带友军伤害', cast, resolve)

    def sword_keeps_only_original_recipients_still_in_the_ring(self):
        actor, evader, entrant, shielded, immune, ally = [create_hero(code, side) for code, side in (
            ('excel_r175', 1), ('excel_r168', 2), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 2), ('elite_soldier', 1))]
        board = self.make_board([(actor, 5, 5), (evader, 6, 5), (entrant, 7, 4), (shielded, 5, 4),
                                 (immune, 5, 6), (ally, 4, 5)], (actor, evader))
        actor.traits.append(SwordReactionEntrant(evader, entrant).bind(actor))
        for target in (evader, entrant, shielded, immune, ally):
            target.base_stats.defense = 3
            target.current_mana = 0
        shielded.shields = immune.shields = 1
        immune.magic_immunity = True
        evader.current_mana = 0.5
        cast = self.skill(actor, 'hope_victory_sword')
        declared = board.build_queued_action(cast)
        self.assertCountEqual(declared.payload['hope_victory_target_ids'],
                              [unit.unit_id for unit in (evader, shielded, immune, ally)])
        board.perform_action(cast)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        self.assertIn('evasion', {choice['action_code'] for choice in board.reaction_snapshot_for(evader)['actions']})
        response = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=7, y=5)
        self.play(board, response)
        self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (core.Position(7, 5), 1, 0))
        self.assertEqual((entrant.position, entrant.current_hp), (core.Position(6, 5), 1))
        self.assertEqual((shielded.current_hp, shielded.total_shields()), (1, 0))
        self.assertEqual((immune.current_hp, immune.total_shields()), (1, 1))
        self.assertEqual(ally.current_hp, 0.5)
        self.assertEqual(actor.mana_points, 1)
        atomic_json(Path('outcome.json'), dict(action=cast, response=response, original=declared.target_unit_ids,
                    evader_hp=evader.current_hp, newcomer_hp=entrant.current_hp, ally_hp=ally.current_hp,
                    shielded_layers=shielded.total_shields(), immune_layers=immune.total_shields()))

    def shield_board(self, *, tiny=False):
        actor, insider, outsider, bystander, attacker, witness = [create_hero(code, side) for code, side in (
            ('excel_r175', 1), ('elite_soldier', 1), ('elite_soldier', 1), ('elite_soldier', 1),
            ('excel_r172', 2), ('bard', 2))]
        board = self.make_board([(actor, 4, 5), (insider, 6, 5), (outsider, 7, 5), (bystander, 4, 6),
                                 (attacker, 2, 5), (witness, 9, 5)], (attacker, witness, actor))
        attacker.traits.append(ShieldGrantReceipt((actor, insider, outsider, bystander)).bind(attacker))
        actor.current_mana, actor.mana_points = 0.5, 10 if tiny else 1
        attacker.base_stats.attack = 1 if tiny else 3
        for unit in (actor, insider, outsider):
            unit.base_stats.defense = 8 if tiny else 3
            unit.current_hp = 1 if tiny else 0.25
        action = self.skill(attacker, 'beetle_spear', cells=[dict(x=x, y=5) for x in range(3, 8)])
        return board, (actor, insider, outsider, bystander, attacker, witness), action

    def shield_window(self, board, actor):
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        return board.reaction_snapshot_for(actor)['actions']

    def standard_shields_every_threatened_ally_with_one_point(self):
        board, (actor, insider, outsider, bystander, attacker, witness), action = self.shield_board()
        ability = 'hope_strange_shield'
        reaction = dict(type='chain_react', unit_id=actor.unit_id, action_code=ability,
                        target_unit_ids=[actor.unit_id, insider.unit_id])
        queued = board.build_queued_action(action)
        self.assertCountEqual(queued.target_unit_ids, [actor.unit_id, insider.unit_id, outsider.unit_id])
        actor.mana_points = 0
        self.assertNotIn(ability, {option.action_code for option in board.available_reaction_options(actor, queued)})
        actor.mana_points = 1
        board.perform_action(action)
        options = self.shield_window(board, actor)
        option = next(item for item in options if item['action_code'] == ability)
        self.assertCountEqual(option['preview']['target_unit_ids'], [actor.unit_id, insider.unit_id])
        self.save_board(board, actor, '敌将实际兵刺，圈内本人和两格友军濒死，三格友军在本次攻击内但在盾圈外')

        no_shield = self.restore()
        self.settle(no_shield)
        self.assertTrue(all(unit.unit_id not in no_shield.units for unit in (actor, insider, outsider)))

        def resolve(world, response):
            owner, friend, untouched, next_enemy = [world.get_unit(unit.unit_id)
                                                   for unit in (actor, insider, bystander, witness)]
            source = world.get_unit(attacker.unit_id)
            receipt = next(trait for trait in source.traits if isinstance(trait, ShieldGrantReceipt))
            self.play(world, response)
            self.assertEqual(receipt.shields, (1, 1, 0, 0))
            self.assertEqual((owner.current_hp, friend.current_hp, untouched.current_hp), (0.25, 0.25, 1))
            self.assertNotIn(outsider.unit_id, world.units)
            self.assertEqual((owner.mana_points, owner.current_mana), (0, 0.5))
            self.assertEqual((owner.temporary_shields, friend.temporary_shields), (0, 0))
            self.advance(world, next_enemy)
            self.play(world, dict(type='attack', unit_id=next_enemy.unit_id, target_unit_id=friend.unit_id))
            self.assertNotIn(friend.unit_id, world.units)
            return dict(shields=receipt.shields, protected_hp=owner.current_hp, spent_points=1, leftover_mana=0.5)

        manual = resolve(board, reaction)
        world = self.restore()
        owner = world.get_unit(actor.unit_id)
        choices = self.shield_window(world, owner)
        actual_units = len(world.all_units())
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(world, owner, choices, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=selected))
        self.assertEqual((selected or {}).get('action_code'), ability)
        self.assertCountEqual(selected['target_unit_ids'], [actor.unit_id, insider.unit_id])
        standard = resolve(world, selected)
        self.assertEqual(standard, manual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    candidates=len(choices), seed=self.audit_spec['seed'], choice=selected,
                    verified_components=[ability], samples_wall_cpu_ms=[elapsed],
                    selection='敌方正式兵刺的真实连锁窗口中，完整标准AI选择保护两个濒死友军'))
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=standard, standard_choice=selected))

    def standard_keeps_the_last_transformation_point_against_tiny_damage(self):
        board, (actor, insider, _, _, _, _), action = self.shield_board(tiny=True)
        ability = 'hope_strange_shield'
        board.perform_action(action)
        options = self.shield_window(board, actor)
        self.assertIn(ability, {item['action_code'] for item in options})
        self.save_board(board, actor, '10点正好够究级霍普，守8的两名单位只有1/256实际伤害')
        manual = self.restore()
        self.play(manual, dict(type='chain_react', unit_id=actor.unit_id, action_code=ability,
                              target_unit_ids=[actor.unit_id, insider.unit_id]))
        self.assertEqual((manual.get_unit(actor.unit_id).mana_points, manual.get_unit(insider.unit_id).current_hp), (9, 1))
        selected = ai.choose_chain_reaction(board, actor, options, 'standard')
        atomic_json(Path('outcome.json'), dict(standard_choice=selected, using_shield_points=9))
        self.assertIsNone(selected)
        self.settle(board)
        expected_hp = round(1 - 1 / 256, 4)
        self.assertEqual((actor.mana_points, actor.current_hp, insider.current_hp), (10, expected_hp, expected_hp))
        self.advance(board, actor)
        self.play(board, self.skill(actor, 'hope_ultimate'))
        self.assertEqual((actor.name, actor.mana_points), ('希望皇。究极霍普', 0))
        atomic_json(Path('outcome.json'), dict(standard_choice=selected, using_shield_points=9,
                    preserved_points=10, actual_hp=actor.current_hp, next_form=actor.name))
