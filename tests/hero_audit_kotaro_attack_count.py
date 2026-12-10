"""R209 native two attacks through the official attack and turn paths."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_kotaro_choices import KotaroChoices, core, create_hero
from wujiang.tools.ai_stress import atomic_json


class KotaroAttackCount(KotaroChoices):
    def actual_second_ordinary_strike_spends_native_limit_and_new_owner_turn_restores_it(self):
        owner = create_hero('excel_r209', 1)
        target = create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (target, 6, 5)], (owner, target))
        target.current_hp = target.max_health = 8
        target.base_stats.defense, target.current_mana = 3, 0
        owner.current_mana, owner.cannot_move = 0, True
        self.play(board, self.skill(owner, 'kotaro_one_heart_blade', target_unit_id=target.unit_id))
        self.assertEqual((owner.attacks_used, target.current_hp), (0, 7.5))
        self.assertEqual(owner.attack_actions_per_turn(), 2)
        attack = self.strike(owner, target)
        self.play(board, attack)
        self.assertEqual((owner.attacks_used, target.current_hp), (1, 7))
        targets = set(board.basic_attack_target_ids_for_payload(owner)) & {target.unit_id}
        self.assertEqual(targets, {target.unit_id})
        self.save_board(board, owner, '30单位。首发真普攻已打出，从真实可用第二发开始计，第三发拒绝，正式轮转恢复次数。')
        foil = self.restore()
        self.play(foil, attack)
        self.assertEqual(foil.get_unit(target.unit_id).current_hp, 6.5)
        chosen, candidates = self.standard(board, owner)
        self.assertEqual((chosen.get('type'), chosen.get('target_unit_id')), ('attack', target.unit_id))
        wall, cpu = perf_counter(), process_time()
        self.play(board, chosen)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((owner.attacks_used, target.current_hp), (2, 6.5))
        with self.assertRaises(core.ActionError):
            board.perform_action(attack)
        self.assertEqual((owner.attacks_used, target.current_hp), (2, 6.5))
        self.advance(board, owner)
        self.assertEqual((owner.attacks_used, owner.attack_actions_per_turn()), (0, 2))
        fresh_hp = target.current_hp
        self.play(board, attack)
        self.assertEqual((owner.attacks_used, target.current_hp), (1, fresh_hp - 0.5))
        self.evidence(manual=attack, standard=chosen, first_actual_loss=0.5, second_actual_loss=0.5, third_refused=True,
                      new_own_turn_limit=2, renewed_actual_loss=0.5)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(candidates), choice=chosen,
                    samples_wall_cpu_ms=[sample], verified_components=['AttackCountTrait'],
                    selection='真实第二次普通攻击结算，同轮拒绝第三次，正式轮转后重获双攻上限'))
