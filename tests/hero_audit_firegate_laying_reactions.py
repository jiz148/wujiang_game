"""R182 actual Whip reaction windows, defensive choice, and slot-scoped locks."""

from pathlib import Path

from hero_audit_firegate_laying import FiregateLayingAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.firegate import FiregatePassiveLock, blast_points
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FiregateLayingReactions(FiregateLayingAudit):
    @staticmethod
    def chain(unit, skill, **payload):
        return dict(type='chain_react', unit_id=unit.unit_id, action_code=skill, **payload)

    @staticmethod
    def window(board):
        pending = board.pending_chain
        declaration = pending.queued_action
        unit = board.get_unit(pending.current_unit_id())
        return dict(unit=unit.unit_id, action_type=declaration.action_type,
                    effect_code=declaration.payload.get('effect_code'), origin=declaration.payload.get('origin_skill_code'),
                    actions=[action['action_code'] for action in board.reaction_snapshot_for(unit)['actions']])

    @staticmethod
    def locks(owner):
        return sorted(status.skill_code for status in owner.statuses if isinstance(status, FiregatePassiveLock))

    def choose_reactions(self, battle, declared):
        trace, chosen = [], set()
        for _ in range(96):
            if battle.pending_chain is None:
                return trace, chosen
            window = self.window(battle)
            unit_id = window['unit']
            action = declared.get(unit_id)
            if action and unit_id not in chosen and action['action_code'] in window['actions']:
                chosen.add(unit_id)
            else:
                action = {'type': 'chain_skip'}
            trace.append(window | {'choice': action})
            battle.perform_action(action)
        self.fail('炸弹鞭连锁未能在96次合法选择内结清。')

    def one_whip_damage_segment_does_not_offer_protection_again_after_skip(self):
        actor, victim = create_hero('excel_r182', 1), create_hero('excel_r174', 2)
        board = self.allied_board(actor, [(actor, 4, 4), (victim, 5, 4)], (actor, victim))
        actor.current_mana, victim.current_mana = 0, 3
        victim.current_hp = victim.max_health = 10
        victim.base_stats.defense = 5
        cells = self.rectangle(5, 4, 3, 1)
        command = self.area(actor, self.whip, cells)
        self.save_board(board, actor, '一段炸弹鞭、一名可保护的真实目标。第一次放弃后同次伤害不应再给保护机会。')
        board.perform_action(command)
        self.assertIsNotNone(board.pending_chain)
        first = self.window(board)
        self.assertEqual(first['unit'], victim.unit_id)
        self.assertIn('protection', first['actions'])
        self.assertEqual((victim.current_hp, len(blast_points(board))), (10, 0))
        board.perform_action({'type': 'chain_skip'})
        repeated = self.window(board) if board.pending_chain is not None else None
        if repeated and repeated['unit'] == victim.unit_id and 'protection' in repeated['actions']:
            board.perform_action(self.chain(victim, 'protection'))
        self.settle(board)
        atomic_json(Path('outcome.json'), dict(command=command, first=first, repeated=repeated,
                    hp=victim.current_hp, mana=victim.current_mana, shields=victim.total_shields(), locks=self.locks(victim)))
        self.assertIsNone(repeated)
        self.assertEqual((victim.current_hp, victim.current_mana, self.locks(victim)), (9.75, 3, []))
        self.points(board, actor, cells)

    def whip_locks_the_protecting_passive_for_the_actual_slot_but_not_evasion(self):
        actor, next_actor, protection, wall, evader = (create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('excel_r182', 1), ('excel_r174', 2), ('excel_r180', 2), ('excel_r181', 2)))
        board = self.allied_board(actor, [(actor, 4, 4), (next_actor, 4, 5), (protection, 5, 4),
                                          (wall, 6, 4), (evader, 7, 4)],
                                  (actor, next_actor, protection, wall, evader))
        actor.current_mana = next_actor.current_mana = 0
        for enemy in (protection, wall, evader):
            enemy.current_hp = enemy.max_health = 20
        protection.current_mana = wall.current_mana = 3
        evader.current_mana = 2
        whip_cells = self.rectangle(5, 4, 3, 1)
        fire_cells = self.rectangle(5, 4, 6, 2)
        self.save_board(board, actor, '同一炸弹鞭分别真实引出保护、光墙、撤离型回避；再用同一行动槽神火，及换将后的另一神火。')
        board.perform_action(self.area(actor, self.whip, whip_cells))
        first, used = self.choose_reactions(board, {
            protection.unit_id: self.chain(protection, 'protection'),
            wall.unit_id: self.chain(wall, 'light_wall', target_unit_ids=[wall.unit_id]),
            evader.unit_id: self.chain(evader, 'evasion', x=7, y=5),
        })
        first_locks = dict(protection=self.locks(protection), wall=self.locks(wall), evasion=self.locks(evader))
        first_result = dict(hp=[unit.current_hp for unit in (protection, wall, evader)],
                            mana=[unit.current_mana for unit in (protection, wall, evader)],
                            protection_shields=protection.total_shields(), evader=evader.position.to_dict())
        self.points(board, actor, whip_cells)
        board.perform_action(self.area(actor, self.divine, fire_cells))
        second, second_used = self.choose_reactions(board, {
            evader.unit_id: self.chain(evader, 'evasion', x=7, y=6),
        })
        same_slot_options = {unit.unit_id: {code for window in second if window['unit'] == unit.unit_id
                                           for code in window['actions']}
                             for unit in (wall, evader)}
        self.advance(board, next_actor)
        after_turn = [self.locks(unit) for unit in (protection, wall, evader)]
        before_hp, before_mana = wall.current_hp, wall.current_mana
        board.perform_action(self.area(next_actor, self.divine, fire_cells))
        third, third_used = self.choose_reactions(board, {
            protection.unit_id: self.chain(protection, 'protection'),
            wall.unit_id: self.chain(wall, 'light_wall', target_unit_ids=[wall.unit_id]),
        })
        atomic_json(Path('outcome.json'), dict(first=first, first_locks=first_locks, first_result=first_result,
                    second=second, after_first_slot=after_turn, third=third, wall_hp_after=wall.current_hp,
                    wall_mana_after=wall.current_mana))
        self.assertSetEqual(used, {protection.unit_id, wall.unit_id, evader.unit_id})
        self.assertEqual(first_result, dict(hp=[20, 20, 20], mana=[2, 2, 1.5],
                                           protection_shields=1, evader={'x': 7, 'y': 5}))
        self.assertEqual(first_locks, dict(protection=['protection'], wall=['light_wall'], evasion=[]))
        self.assertNotIn('light_wall', same_slot_options[wall.unit_id])
        self.assertIn('evasion', same_slot_options[evader.unit_id])
        self.assertIn(evader.unit_id, second_used)
        self.assertEqual(after_turn, [[], [], []])
        self.assertSetEqual(third_used, {protection.unit_id, wall.unit_id})
        self.assertEqual((wall.current_hp, wall.current_mana), (before_hp, before_mana - 1))
