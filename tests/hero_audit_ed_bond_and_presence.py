"""R208 live Sword grant and attached-position trigger on exact-thirty boards."""

from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_ed_choices import EdChoices, Position, create_hero
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.ed_r208 import EdAttachedStatus
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class EdBondAndPresence(EdChoices):
    def standard_uses_real_zero_fee_sword_pierce_after_spending_the_ordinary_attack(self):
        owner = create_hero('excel_r208', 1)
        swords = [create_hero('excel_r' + code, 1) for code in ('041', '047', '055')]
        first = create_hero('excel_r208', 2)
        second, ward, witness = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 5, 5), (first, 4, 5), (second, 3, 5), (ward, 6, 5), (witness, 5, 7)]
        pieces.extend((member, 10 + index * 2, 8) for index, member in enumerate(swords))
        board = self.board(pieces, (owner, ward, witness, first, second))
        grant = 'chess_synergy_pierce'
        self.assertEqual(owner.role, '勇者')
        self.assertNotIn('pierce', owner.skill_map())
        self.assertNotIn(grant, owner.skill_map())
        team = [owner, *swords]
        catalog = {unit.hero_code: {tag: getattr(unit, tag) for tag in ('role', 'attribute', 'race')}
                   for unit in team}
        roster = [SimpleNamespace(code=unit.hero_code) for unit in team]

        def swords_row(lineup):
            return next(row for row in synergy_counts(lineup, catalog)
                        if (row['category'], row['name']) == ('role', '剑士'))

        below, active = swords_row(roster[:-1]), swords_row(roster)
        self.assertEqual((below['count'], below['tier'], active['count'], active['tier']), (2, 0, 3, 1))
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertEqual((owner.get_skill(grant).mana_cost, owner.get_skill(grant).max_uses_per_turn), (0, 1))
        self.assertNotIn(grant, first.skill_map())
        self.assertNotIn('pierce', owner.skill_map())
        owner.current_mana, owner.cannot_move = 0, True
        for foe in (first, second, ward, witness):
            foe.current_mana = 0
            foe.base_stats.defense = 2
        for prey in (first, second):
            prey.current_hp, prey.physical_immunity = 0.25, True
        witness.current_hp, witness.max_health = 4, 6
        ward.shields = 2
        self.play(board, self.strike(owner, ward))
        self.assertEqual((owner.attacks_used, ward.total_shields()), (1, 1))
        hand = self.skill(owner, grant, cells=[prey.position.to_dict() for prey in (first, second)])
        south = self.skill(owner, grant, cells=[dict(x=5, y=6), witness.position.to_dict()])
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [first.unit_id, second.unit_id])
        self.save_board(board, owner, '三名真实剑士给勇者埃德团队免费穿刺。埃德0魔，真普攻已耗，双敌物免但处在可击破的双格穿刺线上。')

        def finish(world, action):
            source, control = (world.get_unit(unit.unit_id) for unit in (owner, witness))
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                             ('skill', grant, source.unit_id))
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, action)
            self.assertTrue(all(prey.unit_id not in world.units for prey in (first, second)))
            self.assertEqual((source.current_mana, source.get_skill(grant).uses_this_turn, source.attacks_used),
                             (0, 1, 1))
            with self.assertRaises(ActionError):
                world.perform_action(south)
            self.advance(world, source)
            hp = control.current_hp
            self.play(world, south)
            self.assertEqual((control.current_hp, source.current_mana, source.get_skill(grant).uses_this_turn),
                             (hp - 0.25, 0, 1))
            return dict(kills=2, fee=0, one_real_ordinary_attack_preceded=True,
                        next_turn_hit=0.25, grant_repeat_denied=True)

        self.compare(board, owner, hand, finish, real_sword_bond=active, two_swords_below_threshold=below)

    def attachment_follows_real_host_movement_and_reenters_after_a_real_kill(self):
        owner, host, executioner, reserve = [create_hero(code, side) for code, side in
                                             (('excel_r208', 1), ('excel_r031', 2), ('bard', 1), ('bard', 2))]
        board = self.board([(owner, 5, 5), (host, 6, 5), (executioner, 11, 5), (reserve, 14, 8)],
                           (owner, host, executioner, reserve))
        owner.current_hp, owner.max_health = 1.5, 2
        host.current_hp, host.current_mana = 0.25, 0
        executioner.current_mana, executioner.base_stats.attack = 0, 8
        slot = board.unit_turn_slot_id(owner)
        self.play(board, self.skill(owner, 'ed_possess', target_unit_id=host.unit_id))
        self.advance(board, host)
        attached = owner.get_status('埃德附体')
        self.assertIsInstance(attached, EdAttachedStatus)
        self.assertEqual((owner.position, host.position, owner.player_id), (Position(6, 5), Position(6, 5), 1))
        self.assertFalse(board.unit_cells(owner))
        self.assertIn(host, board.units_at(host.position))
        self.assertNotIn(owner, board.units_at(host.position))
        landing = Position(7, 5)
        moves = board.reachable_positions(host, max_distance=host.normal_move_distance())
        self.assertIn(landing, moves)
        command = dict(type='move', unit_id=host.unit_id, **landing.to_dict())
        self.save_board(board, owner, '已正式附着敌宿主。30单位实盘计一次真实普通移动驱动的装备跟随回调，之后实际攻击击破宿主。')
        start_wall, start_cpu = perf_counter(), process_time()
        self.play(board, command)
        elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        self.assertEqual((owner.position, host.position, attached.last_host_position, owner.player_id,
                          board.unit_turn_slot_id(owner), host.normal_move_actions_used),
                         (landing, landing, landing, 1, slot, 1))
        self.assertFalse(board.unit_cells(owner))
        self.assertNotIn(owner, board.units_at(landing))
        self.assertEqual(len(board.all_units()), 30)
        self.advance(board, executioner)
        self.play(board, self.strike(executioner, host))
        self.assertNotIn(host.unit_id, board.units)
        self.assertIsNone(owner.get_status('埃德附体'))
        self.assertEqual((owner.position, owner.player_id, owner.current_hp, board.unit_turn_slot_id(owner)),
                         (landing, 1, 1.5, slot))
        self.assertIn(owner, board.units_at(landing))
        self.advance(board, owner)
        self.assertTrue(owner.can_take_turn_actions(board))
        self.evidence(host_moved_to=landing.to_dict(), attached_followed=True, original_turn_kept=True,
                      real_host_defeat=True, released_to=owner.position.to_dict(), hp=owner.current_hp)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(moves), choice=command, samples_wall_cpu_ms=[elapsed],
                    verified_components=['EdAttachedStatus'],
                    selection='宿主真实普通移动带动装备跟随，死亡释放另做实战断言'))
