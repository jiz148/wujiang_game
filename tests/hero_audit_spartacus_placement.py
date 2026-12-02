"""R196's unrestricted initial turn and a real optional placement decision."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_spartacus_cooperation import SpartacusCooperationAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SpartacusPlacementAudit(SpartacusCooperationAudit):
    def unrestricted_turn_offers_several_real_actions_and_an_earth_shatter_double_kill(self):
        owner, relay, near, far = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(owner, 5, 5), (relay, 9, 8), (near, 5, 6), (far, 8, 5)],
                                (owner, near, far, relay))
        owner.current_mana = 3
        for target in (near, far):
            target.current_hp, target.base_stats.defense, target.shields, target.current_mana = 0.75, 4, 0, 0
        shatter = self.skill(owner, 'earth_shatter')
        actions = [shatter, dict(type='move', unit_id=owner.unit_id, x=4, y=5),
                   dict(type='attack', unit_id=owner.unit_id, target_unit_id=near.unit_id, choice_code='down'),
                   self.skill(owner, 'pierce', cells=[dict(x=5, y=y) for y in (6, 7)]),
                   self.skill(owner, 'chain_pull', cells=[dict(x=x, y=5) for x in range(6, 11)])]
        for action in actions:
            self.assertIsNotNone(board.build_queued_action(action))
        self.save_board(board, owner, '30单位，普攻、移动、穿刺、锁链和天崩地裂均可真正声明。')
        board.perform_action(shatter)
        prompts = self.clear_choices(board)
        self.assertEqual(prompts, ['optional_swap', 'optional_placement'])
        self.assertNotIn(near.unit_id, board.units)
        self.assertNotIn(far.unit_id, board.units)
        self.assertEqual((owner.current_mana, owner.get_skill('earth_shatter').uses_this_battle), (3, 1))
        atomic_json(Path('outcome.json'), dict(legal=actions, manual=shatter, destroyed=[near.unit_id, far.unit_id],
                    after_mana=owner.current_mana, optional_prompts=prompts))

    def standard_optional_placement_can_reach_a_real_followup_while_avoiding_hazards(self):
        owner, relay, foe, shadow = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('bard', 1), ('bard', 2), ('excel_r306', 2)))
        board = self.make_board([(owner, 5, 5), (relay, 11, 8), (foe, 9, 5), (shadow, 7, 4)],
                                (shadow, owner, relay, foe))
        danger, ideal, harmless = (core.Position(x, y) for x, y in ((6, 4), (6, 5), (5, 6)))
        for unit in board.all_units():
            if unit not in (owner, relay, foe, shadow):
                unit.standable_terrain = True
        shadow.current_mana = 0.5
        self.play(board, self.skill(shadow, 'afterimage', **danger.to_dict()))
        self.assertTrue(any(field.name == '残影' and field.position == danger for field in board.field_effects))
        self.advance(board, owner)
        owner.current_mana, relay.current_mana, foe.current_mana = 0, 0, 0
        relay.current_hp, relay.shields, relay.base_stats.attack, relay.base_stats.attack_range = 0.25, 0, 7, 3
        foe.current_hp, foe.shields, foe.base_stats.defense = 0.75, 0, 3
        shadow.current_hp = shadow.max_health = 8
        board.blocked_cells.update((x, y) for x in range(4, 7) for y in range(4, 7)
                                   if core.Position(x, y) not in (owner.position, danger, ideal, harmless))
        board.perform_action(self.skill(owner, 'earth_shatter'))
        while board.pending_chain is not None and board.pending_damage_choice is None:
            board.perform_action({'type': 'chain_skip'})
        first = board.pending_damage_choice
        self.assertIsNotNone(first)
        self.assertEqual(first['kind'], 'optional_swap')
        board.perform_action(dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id='decline'))
        placement = board.pending_damage_choice
        self.assertIsNotNone(placement)
        self.assertEqual(placement['kind'], 'optional_placement')
        self.save_board(board, owner, '30单位，实际搬运可移进击破位、无收益格或致命残影格。')

        def respond(cell):
            return dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=f'{relay.unit_id}@{cell.x},{cell.y}')

        def finish(world, command, *, use_followup):
            world.perform_action(command)
            self.clear_choices(world)
            target = world.get_unit(foe.unit_id)
            friend = world.units.get(relay.unit_id)
            if friend is not None and use_followup:
                self.advance(world, friend)
                attack = dict(type='attack', unit_id=friend.unit_id, target_unit_id=target.unit_id)
                if world.unit_target_in_range_and_line(friend, target, friend.targeting_range()):
                    self.play(world, attack)
            return dict(friend_survives=friend is not None and friend.alive,
                        friend_hp=friend.current_hp if friend is not None else 0,
                        position=friend.position.to_dict() if friend is not None else None,
                        enemy_defeated=target.unit_id not in world.units)

        candidates = placement['options']
        self.assertCountEqual(candidates, [respond(cell)['target_unit_id'] for cell in (danger, ideal, harmless)])
        actual_hand = finish(board, respond(ideal), use_followup=True)
        adverse = finish(self.restore(), respond(danger), use_followup=False)
        limited = finish(self.restore(), respond(harmless), use_followup=True)
        self.assertEqual((actual_hand['friend_survives'], actual_hand['enemy_defeated']), (True, True))
        self.assertEqual((adverse['friend_survives'], adverse['enemy_defeated']), (False, False))
        self.assertEqual((limited['friend_survives'], limited['enemy_defeated']), (True, False))
        standard = self.restore()
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_damage_choice_action(standard)
        elapsed = [[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]]
        observed = finish(standard, choice, use_followup=True)
        atomic_json(Path('outcome.json'), dict(hand=actual_hand, danger=adverse, harmless=limited,
                    actual=observed, choice=choice, options=candidates))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, candidates=len(candidates),
                    choice=choice, seed=self.audit_spec['seed'], samples_wall_cpu_ms=elapsed,
                    verified_components=['earth_shatter_placement'], selection='真实可选搬运选择可接力的安全落点'))
        self.assertEqual(observed, actual_hand)
