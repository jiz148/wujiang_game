"""R185 ship shield and the upgraded craft's two common abilities."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_yaichi_fence import YaichiFenceAudit
from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class OrcaSharedAudit(YaichiFenceAudit):
    compare = ZiyanCommonAudit.compare
    cells = staticmethod(ZiyanCommonAudit.cells)

    def open_reaction(self, world, receiver, action, code):
        world.perform_action(action)
        while world.pending_chain is not None and world.pending_chain.current_unit_id() != receiver.unit_id:
            world.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(world.pending_chain)
        options = world.reaction_snapshot_for(receiver)['actions']
        self.assertIn(code, [option['action_code'] for option in options])
        return world.pending_chain.queued_action, options

    def upgraded_board(self, ship, positions, turns):
        supplier = create_hero('excel_r150', 1)
        pieces = [(ship, 1, 4), (supplier, 3, 6), *positions]
        pieces.extend((create_hero('elite_soldier', 1), 1 + i % 13, 12 + i // 13)
                      for i in range(29 - len(pieces)))
        world = self.board(pieces, (ship, supplier, *turns[1:]), width=16, height=16)
        self.play(world, self.skill(ship, 'orca_mk2', x=3, y=5))
        (craft,) = [unit for unit in world.player_units(ship.player_id) if unit.hero_code == 'orca_mk2']
        self.assertEqual((craft.summoner_id, craft.position), (ship.unit_id, core.Position(3, 5)))
        self.play(world, self.skill(ship, 'orca_mk2_plus', target_unit_id=craft.unit_id))
        self.assertEqual((craft.name, craft.current_mana, craft.max_mana(), len(world.all_units())), ('水陆两栖mk2+', 0, 5, 30))
        self.supply_upgraded_craft(world, ship, craft, supplier)
        self.assertTrue(craft.can_take_turn_actions(world))
        return world, craft

    def ion_shield_preserves_low_health_ship_and_ally_at_zero_mana(self):
        ship, friend, enemy, next_enemy = [create_hero(code, side) for code, side in (
            ('excel_r185', 1), ('elite_soldier', 1), ('excel_r102', 2), ('bard', 2))]
        world = self.make_board([(ship, 5, 5), (friend, 4, 5), (enemy, 3, 5), (next_enemy, 7, 5)],
                                (enemy, next_enemy, ship, friend))
        ship.current_hp = friend.current_hp = 0.25
        enemy.current_mana = 3
        enemy.base_stats.attack = next_enemy.base_stats.attack = 12
        first = self.skill(enemy, 'pierce', cells=self.cells((4, 5), (5, 5)))
        queued, _ = self.open_reaction(world, ship, first, 'ion_shield')
        self.assertCountEqual(queued.target_unit_ids, [ship.unit_id, friend.unit_id])
        self.save_board(world, ship, '30单位真实穿刺。零魔虎鲸舰可同时保护残血本体和贴身友军。')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(ship.unit_id, skipped.units)
        self.assertNotIn(friend.unit_id, skipped.units)
        control = dict(type='chain_react', unit_id=ship.unit_id, action_code='ion_shield',
                       target_unit_ids=[ship.unit_id, friend.unit_id])

        def resolve(board, response, *, timed=False):
            owner, ally, attacker, second = (board.get_unit(unit.unit_id) for unit in (ship, friend, enemy, next_enemy))
            shield = owner.get_skill('ion_shield')
            self.assertEqual((shield.chain_speed, shield.mana_cost, shield.max_uses_per_turn), (2, 0, 2))
            self.assertEqual((response.get('action_code'), set(response.get('target_unit_ids', []))),
                             ('ion_shield', {ship.unit_id, friend.unit_id}))
            wall, cpu = perf_counter(), process_time()
            self.play_observing_ion_shields(board, response, owner, ally)
            resolved_ms = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((owner.current_hp, ally.current_hp, owner.current_mana), (0.25, 0.25, 0))
            self.assertEqual((owner.total_shields(), ally.total_shields(), shield.uses_this_turn), (0, 0, 1))
            second_slot, _ = self.open_reaction(board, owner, first, 'ion_shield')
            self.play(board, control)
            self.assertEqual((owner.current_hp, ally.current_hp, owner.current_mana, shield.uses_this_turn), (0.25, 0.25, 0, 2))
            self.assertFalse(shield.can_react_to(board, owner, second_slot)[0])
            self.play(board, self.attack(attacker, ally))
            self.assertNotIn(ally.unit_id, board.units)
            self.advance(board, second)
            _, _ = self.open_reaction(board, owner, self.attack(second, owner) | {'x': 6, 'y': 5}, 'ion_shield')
            self.play(board, control | {'target_unit_ids': [ship.unit_id]})
            self.assertEqual((owner.current_hp, owner.current_mana, shield.uses_this_turn), (0.25, 0, 1))
            if timed:
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, selection=response,
                            selection_wall_cpu_ms=choice_ms, samples_wall_cpu_ms=[resolved_ms],
                            verified_components=['ion_shield'], protected=[ship.unit_id, friend.unit_id]))
            return dict(first_coverage=sorted(response['target_unit_ids']), ship_hp=owner.current_hp,
                        third_unprotected=ally.unit_id, next_turn_uses=shield.uses_this_turn)

        manual = resolve(world, control)
        standard = self.restore()
        owner = standard.get_unit(ship.unit_id)
        options = standard.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(standard, owner, options, 'standard') or {'type': 'chain_skip'}
        choice_ms = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        record = dict(manual=control, manual_result=manual, standard_choice=choice)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(resolve(standard, choice, timed=True), manual)
        atomic_json(Path('outcome.json'), record | {'standard_result': manual})

    def upgraded_wave_reaches_two_targets_and_uses_its_own_mana_and_clock(self):
        ship, upper, lower, shielded = [create_hero(code, side) for code, side in (
            ('excel_r185', 1), ('bard', 2), ('bard', 2), ('elite_soldier', 2))]
        world, craft = self.upgraded_board(ship, [(upper, 8, 3), (lower, 8, 4), (shielded, 7, 8)], (ship, shielded))
        craft.get_skill('orca_fish_missile').uses_this_battle = 1
        craft.cannot_move = True
        for unit in (upper, lower, shielded):
            unit.current_mana = 0
            unit.base_stats.defense = 0
        upper.current_hp = lower.current_hp = 0.5
        shielded.shields = 1
        fire = self.skill(craft, 'water_wave_cannon', cells=self.cells((7, 3), (8, 3), (7, 4), (8, 4)))
        second = self.skill(craft, 'water_wave_cannon', cells=self.cells((6, 7), (7, 7), (6, 8), (7, 8)))
        self.assertCountEqual(world.build_queued_action(fire).target_unit_ids, [upper.unit_id, lower.unit_id])
        self.assertTrue(all(unit.unit_id not in world.action_snapshot_for(craft)['attack_targets']
                            for unit in (upper, lower)))

        def resolve(board, choice):
            vessel, actor, guard = (board.get_unit(u.unit_id) for u in (ship, craft, shielded))
            wave = actor.get_skill('water_wave_cannon')
            self.assertEqual(choice.get('skill_code'), wave.code)
            self.assertCountEqual(board.build_queued_action(choice).target_unit_ids, [upper.unit_id, lower.unit_id])
            self.play(board, choice)
            self.assertTrue(all(target.unit_id not in board.units for target in (upper, lower)))
            self.assertEqual((vessel.current_mana, actor.current_mana, wave.uses_this_turn), (0, 3, 1))
            before = guard.current_hp
            self.play(board, second)
            self.assertEqual((guard.current_hp, guard.total_shields(), actor.current_mana, wave.uses_this_turn), (before, 0, 1, 2))
            actor.gain_mana(1)
            with self.assertRaises(core.ActionError):
                board.perform_action(second)
            self.advance(board, vessel)
            actor.current_mana = 1
            with self.assertRaises(core.ActionError):
                board.perform_action(second)
            actor.current_mana = 2
            self.play(board, second)
            self.assertEqual((guard.current_hp, actor.current_mana, wave.uses_this_turn), (before - 1, 0, 1))
            return dict(defeated=sorted([upper.unit_id, lower.unit_id]), shield_retired=guard.total_shields(), recast=True)

        self.compare(world, craft, '30单位，真实升级的水陆两栖mk2在五格距离选2×2，实际同时击破两个低血敌人。', fire, resolve)

    def upgraded_evasion_spends_half_mana_and_preserves_its_own_health(self):
        ship, attacker, next_enemy = (create_hero(code, side) for code, side in (
            ('excel_r185', 1), ('excel_r283', 2), ('bard', 2)))
        world, craft = self.upgraded_board(ship, [(attacker, 3, 9), (next_enemy, 3, 8)], (ship, attacker, next_enemy))
        craft.current_hp = 0.125
        attacker.current_mana = next_enemy.current_mana = 0
        for enemy in (attacker, next_enemy):
            enemy.base_stats.attack = 12
            enemy.base_stats.attack_range = 6
        world.blocked_cells.update({(2, 3), (3, 3), (4, 3), (4, 4), (4, 5), (4, 6)})
        self.advance(world, attacker)
        first = self.attack(attacker, craft)
        self.open_reaction(world, craft, first, 'evasion')
        self.save_board(world, craft, '30单位，升级艇只有一格真实回避落点，敌方普通攻击原声明格，来袭会击破0.125血。')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(craft.unit_id, skipped.units)
        control = dict(type='chain_react', unit_id=craft.unit_id, action_code='evasion', x=3, y=4)

        def resolve(board, response, *, timed=False):
            actor, first_enemy, second_enemy = [board.get_unit(u.unit_id) for u in (craft, attacker, next_enemy)]
            skill = actor.get_skill('evasion')
            self.assertEqual((skill.chain_speed, skill.mana_cost, skill.max_uses_per_turn), (2, 0.5, 2))
            self.assertEqual((response.get('action_code'), response.get('x'), response.get('y')), ('evasion', 3, 4))
            wall, cpu = perf_counter(), process_time()
            self.play(board, response)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((actor.position, actor.current_mana, actor.current_hp, skill.uses_this_turn),
                             (core.Position(3, 4), 4.5, 0.125, 1))
            queued, _ = self.open_reaction(board, actor, self.attack(first_enemy, actor), 'evasion')
            self.play(board, control | {'y': 5})
            self.assertEqual((actor.position, actor.current_mana, actor.current_hp, skill.uses_this_turn),
                             (core.Position(3, 5), 4, 0.125, 2))
            self.assertFalse(skill.can_react_to(board, actor, queued)[0])
            self.advance(board, second_enemy)
            self.open_reaction(board, actor, self.attack(second_enemy, actor), 'evasion')
            self.play(board, control)
            self.assertEqual((actor.position, actor.current_mana, actor.current_hp, skill.uses_this_turn),
                             (core.Position(3, 4), 3.5, 0.125, 1))
            if timed:
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, selection=response,
                            selection_wall_cpu_ms=choice_ms, samples_wall_cpu_ms=[elapsed], verified_components=['evasion']))
            return dict(final_hp=actor.current_hp, final_mana=actor.current_mana, reset_uses=skill.uses_this_turn)

        manual = resolve(world, control)
        standard = self.restore()
        actor = standard.get_unit(craft.unit_id)
        options = standard.reaction_snapshot_for(actor)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(standard, actor, options, 'standard') or {'type': 'chain_skip'}
        choice_ms = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        record = dict(manual=control, manual_result=manual, standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(resolve(standard, chosen, timed=True), manual)
        atomic_json(Path('outcome.json'), record | {'standard_result': manual})

    def play_observing_ion_shields(self, board, response, owner, ally):
        from unittest.mock import patch

        shield = owner.get_skill('ion_shield')
        granted = []
        apply_shields = shield.apply_shields

        def observe(*args, **kwargs):
            apply_shields(*args, **kwargs)
            granted.append((owner.temporary_shields, ally.temporary_shields))

        with patch.object(shield, 'apply_shields', side_effect=observe):
            self.play(board, response)
        self.assertEqual(granted, [(1, 1)])

    def supply_upgraded_craft(self, world, ship, craft, supplier):
        before = craft.current_hp
        for remaining in range(1, 6):
            self.advance(world, supplier)
            self.play(world, self.attack(supplier, craft))
            self.assertEqual((craft.current_mana, craft.current_hp), (remaining, before))
        self.advance(world, ship)
