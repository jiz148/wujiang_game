"""R191 actual cooperation settlement and ally-only Claw boundaries."""
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_laquari_cooperation import LaquariCooperationAudit
from hero_audit_r191_claw import R191ClawAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LacairCooperationEdges(LaquariCooperationAudit):
    def time_a_real_allied_move_that_grants_the_passive(self):
        board, owner, donor, _, _, _, _, move = self.ally_slot_board()
        self.save_board(board, owner, '实到30单位，计入真实友军暴风声明、连锁及协同触发结算。')
        actual_units = len(board.all_units())
        before = self.stats(owner)
        self.assertEqual((actual_units, before), (30, (4, 4, 2, 0)))
        wall, cpu = perf_counter(), process_time()
        self.play(board, move)
        sample = ((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000)
        after = self.stats(owner)
        self.assertEqual((owner.position, donor.position), (core.Position(7, 6), core.Position(3, 6)))
        self.assertEqual(after, (5, 5, 2, 1))
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=actual_units, seed=self.audit_spec['seed'],
            before=before, after=after, action=move,
            samples_wall_cpu_ms=[sample], verified_components=['GladiatorMovedByAllyTrait'],
            selection='同方正式暴风及连锁结算触发被动，攻和魔上限各加1'))

    def later_owner_slot_refreshes_cooperation_without_stacking(self):
        owner, helper, enemy = (create_hero(code, side) for code, side in (
            ('excel_r191', 1), ('excel_r192', 1), ('bard', 2)))
        board = self.make_board([(owner, 4, 4), (helper, 5, 4), (enemy, 10, 4)], (owner, enemy, helper))
        helper.current_hp = helper.max_health = 6
        helper.base_stats.defense, helper.current_mana = 2, 0
        self.save_board(board, owner, '两个连续本人回合各以真实穿刺触发一次安德鲁轮转，观察第二次刷新。')
        observed = []
        for cells, landing in (([(5, 4), (6, 4)], core.Position(5, 4)),
                               ([(4, 4), (3, 4)], core.Position(4, 4))):
            owner.current_mana = 1.5
            before = helper.current_hp
            move = self.skill(owner, 'pierce', cells=[dict(x=x, y=y) for x, y in cells])
            board.perform_action(move)
            while board.pending_chain is not None and board.pending_damage_choice is None:
                board.perform_action({'type': 'chain_skip'})
            self.assertEqual(board.pending_damage_choice['kind'], 'rotation')
            self.play(board, dict(type='damage_choice', unit_id=helper.unit_id, target_unit_id=owner.unit_id))
            self.assertEqual((owner.position, helper.current_hp), (landing, before - 1))
            self.assertEqual(self.stats(owner), (5, 5, 0, 1))
            self.advance(board, enemy)
            observed.append(self.stats(owner))
            self.advance(board, owner)
        self.assertEqual([(x[0], x[1], x[3]) for x in observed], [(5, 5, 1), (5, 5, 1)])
        self.advance(board, enemy)
        expired = self.stats(owner)
        self.assertEqual((expired[0], expired[1], expired[3]), (4, 4, 0))
        atomic_json(Path('outcome.json'), dict(first_two_owner_ends=observed, third_owner_end=expired))


class LacairClawRemainingEdges(R191ClawAudit):
    def friendly_only_hp_loss_supplies_the_claw_swap(self):
        owner, victim, partner, enemy = (create_hero(code, side) for code, side in (
            ('excel_r191', 1), ('bard', 1), ('bard', 1), ('bard', 2)))
        board = self.rule_board([(owner, 4, 5), (victim, 5, 5), (enemy, 6, 5), (partner, 8, 7)],
                                (owner, enemy, victim, partner))
        victim.current_hp = victim.max_health = 2
        victim.base_stats.defense = 3
        owner.current_mana = victim.current_mana = enemy.current_mana = 0
        enemy.magic_immunity = True
        enemy.current_hp = enemy.max_health = 2
        move = self.cast(owner, partner, [(5, 5), (6, 5)])
        self.assertCountEqual(board.build_queued_action(move).target_unit_ids, [victim.unit_id, enemy.unit_id])
        self.play(board, move)
        atomic_json(Path('outcome.json'), dict(ally_hp=victim.current_hp, enemy_hp=enemy.current_hp, action=move,
                    actor_pos=owner.position.to_dict(), partner_pos=partner.position.to_dict()))
        self.assertEqual((victim.current_hp, enemy.current_hp), (1, 2))
        self.assertEqual((owner.position, partner.position), (core.Position(8, 7), core.Position(4, 5)))
