"""R191 cooperation from real allied actions and its two turn boundaries."""

from pathlib import Path

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LaquariCooperationAudit(MirrorCommonAudit):
    cooperation = '剑斗协同增益'
    walk = staticmethod(JeraTravelAudit.walk)
    choose = staticmethod(JeraTravelAudit.standard_choice)

    @staticmethod
    def claw(actor, ally, cells):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='gladiator_claw',
                    choice_code=f'swap:{ally.unit_id}', cells=[dict(x=x, y=y) for x, y in cells])

    def stats(self, actor):
        return (actor.stat('attack'), actor.max_mana(), actor.current_mana,
                sum(status.name == self.cooperation for status in actor.statuses))

    def ally_slot_board(self, *, full=False):
        owner = create_hero('excel_r191', 1)
        donor = create_hero('excel_r195', 1)
        watcher = create_hero('bard', 2)
        anchor = create_hero('bard', 1)
        first, second = [create_hero('bard', 2) for _ in range(2)]
        board = self.make_board([(owner, 3, 6), (donor, 7, 6), (watcher, 12, 7), (anchor, 7, 8),
                                (first, 8, 6), (second, 9, 6)], (donor, watcher, owner))
        for unit in board.all_units():
            unit.current_mana = 0
        for victim in (first, second):
            victim.current_hp, victim.base_stats.defense, victim.shields = 0.75, 4, 1
        owner.current_mana = 4 if full else 2
        move = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                          cells=[dict(x=7, y=y) for y in range(5, 0, -1)])
        self.assertIs(board.current_turn_unit(), donor)
        self.assertEqual(board.build_queued_action(move).target_unit_ids, [])
        return board, owner, donor, watcher, anchor, first, second, move

    def native_ally_swap_increases_the_cap_without_granting_current_mana(self):
        board, owner, donor, _, _, _, _, move = self.ally_slot_board()
        self.save_board(board, owner, '同方贝斯特罗里正式沿空线放暴风，换入拉克艾鲁，当前魔在上限之下。')
        before = self.stats(owner)
        self.assertEqual(before, (4, 4, 2, 0))
        self.play(board, move)
        observed = self.stats(owner)
        atomic_json(Path('outcome.json'), dict(action=move, before=before, observed=observed,
                    actor_pos=owner.position.to_dict(), donor_pos=donor.position.to_dict()))
        self.assertEqual((owner.position, donor.position), (core.Position(7, 6), core.Position(3, 6)))
        self.assertEqual(observed, (5, 5, 2, 1))

    def ally_slot_grant_covers_the_next_own_slot_and_clamps_when_it_ends(self):
        board, owner, donor, watcher, _, _, _, move = self.ally_slot_board(full=True)
        self.save_board(board, owner, '其他友军回合换位，正式跨敌方与受援者下一个本人回合，验证魔上限到期。')
        self.play(board, move)
        self.assertIs(board.current_turn_unit(), donor)
        self.assertEqual((owner.stat('attack'), owner.max_mana()), (5, 5))
        self.advance(board, watcher)
        outside = self.stats(owner)
        self.advance(board, owner)
        at_owner_start = self.stats(owner)
        owner.gain_mana(10)
        at_full_cap = self.stats(owner)
        self.advance(board, donor)
        expired = self.stats(owner)
        atomic_json(Path('outcome.json'), dict(action=move, intervening_foe_slot=outside,
                    next_owner_start=at_owner_start, before_owner_end=at_full_cap, after_owner_end=expired))
        self.assertEqual((outside[:2], at_owner_start[:2]), ((5, 5), (5, 5)))
        self.assertEqual(at_full_cap, (5, 5, 5, 1))
        self.assertEqual(expired, (4, 4, 4, 0))

    def two_real_own_slot_rotation_responses_do_not_stack_and_expire_at_the_next_own_end(self):
        owner = create_hero('excel_r191', 1)
        helper = create_hero('excel_r192', 1)
        enemy = create_hero('bard', 2)
        board = self.make_board([(owner, 4, 4), (helper, 5, 4), (enemy, 10, 4)], (owner, enemy, helper))
        owner.current_mana = 3
        helper.current_hp = helper.max_health = 6
        helper.base_stats.defense, helper.current_mana = 2, 0
        self.save_board(board, owner, '本人侧正式两次穿刺伤友，友方安德鲁每次在实际损血后应答战斗轮转。')
        seen = []
        for cells, landing in (([(5, 4), (6, 4)], core.Position(5, 4)),
                               ([(4, 4), (3, 4)], core.Position(4, 4))):
            paid = self.skill(owner, 'pierce', cells=[dict(x=x, y=y) for x, y in cells])
            before = helper.current_hp
            board.perform_action(paid)
            while board.pending_chain is not None and board.pending_damage_choice is None:
                board.perform_action({'type': 'chain_skip'})
            prompt = board.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['damage']), ('rotation', helper.unit_id, 1))
            self.assertIn(owner.unit_id, prompt['options'])
            self.play(board, dict(type='damage_choice', unit_id=helper.unit_id, target_unit_id=owner.unit_id))
            self.assertEqual((owner.position, helper.current_hp), (landing, before - 1))
            seen.append(self.stats(owner))
        self.advance(board, enemy)
        after_initial_end = self.stats(owner)
        self.advance(board, owner)
        next_owner = self.stats(owner)
        self.advance(board, enemy)
        expired = self.stats(owner)
        atomic_json(Path('outcome.json'), dict(two_real_rotations=seen, initial_owner_end=after_initial_end,
                    next_owner_start=next_owner, next_owner_end=expired))
        self.assertEqual([(x[0], x[1], x[3]) for x in seen], [(5, 5, 1), (5, 5, 1)])
        self.assertEqual((after_initial_end[:2], next_owner[:2], expired[:2]), ((5, 5), (5, 5), (4, 4)))

    def real_hostile_exchange_walk_and_own_claw_do_not_trigger_cooperation(self):
        enemy = create_hero('excel_r304', 2)
        owner = create_hero('excel_r191', 1)
        target = create_hero('bard', 2)
        anchor = create_hero('bard', 1)
        board = self.make_board([(enemy, 7, 4), (owner, 4, 4), (target, 8, 4), (anchor, 5, 7)],
                                (enemy, owner, target))
        target.current_hp = target.max_health = 4
        target.base_stats.defense, target.current_mana = 2, 0
        owner.current_mana = 2
        self.save_board(board, owner, '对方柳影正式交换，自走一步，再以真正伤害发动自身力爪换位。')
        self.play(board, self.skill(enemy, 'exchange', target_unit_id=owner.unit_id))
        self.assertEqual((enemy.position, owner.position), (core.Position(4, 4), core.Position(7, 4)))
        self.assertEqual(self.stats(owner), (4, 4, 2, 0))
        self.advance(board, owner)
        before_actions = self.stats(owner)
        self.play(board, self.walk(owner, core.Position(7, 5)))
        self.assertEqual((owner.position, self.stats(owner)), (core.Position(7, 5), before_actions))
        self.play(board, self.claw(owner, anchor, [(8, 4), (9, 3)]))
        self.assertEqual((owner.position, anchor.position, target.current_hp),
                         (core.Position(5, 7), core.Position(7, 5), 3))
        self.assertEqual(self.stats(owner), before_actions)
        atomic_json(Path('outcome.json'), dict(enemy_exchange_no_grant=True, normal_walk_no_grant=True,
                    own_claw_no_grant=True, final_stats=self.stats(owner)))

    def standard_follows_the_allied_swap_with_a_two_target_claw_enabled_by_the_bonus(self):
        board, owner, _, _, anchor, first, second, move = self.ally_slot_board()
        self.play(board, move)
        self.advance(board, owner)
        owner.cannot_normal_move = True
        self.assertEqual((owner.position, owner.stat('attack'), owner.max_mana()), (core.Position(7, 6), 5, 5))
        self.save_board(board, owner, '30单位，真实暴风换来攻5，使近身两格破魔力爪跨过双敌的击破门槛。')
        control = self.claw(owner, anchor, [(8, 6), (9, 6)])
        cold = self.restore()
        source = cold.get_unit(owner.unit_id)
        source.remove_status(source.get_status(self.cooperation), cold)
        self.assertEqual(source.stat('attack'), 4)
        self.play(cold, control)
        self.assertEqual(tuple(cold.get_unit(unit.unit_id).current_hp for unit in (first, second)), (0.25, 0.25))

        def settle(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual(action.get('skill_code'), 'gladiator_claw')
            recipient = str(action.get('gladiator_ally_id') or action.get('choice_code', '').removeprefix('swap:'))
            self.assertIn(recipient, world.units)
            partner = world.get_unit(recipient)
            start, end, before = source.position, partner.position, self.stats(source)
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((source.position, partner.position), (end, start))
            self.assertEqual(self.stats(source), before)
            return dict(landing=end.to_dict(), ally=recipient, before=before,
                        defeated=[first.unit_id, second.unit_id])

        manual = settle(board, control)
        live = self.restore()
        selection, sample, candidates = self.choose(live, live.get_unit(owner.unit_id))
        outcome = dict(prior_allied_move=move, manual_choice=control, manual=manual,
                       standard_choice=selection, no_bonus_enemy_hp=[0.25, 0.25])
        atomic_json(Path('outcome.json'), outcome)
        self.assertIsNotNone(selection)
        standard = settle(live, selection)
        self.assertEqual(standard['defeated'], manual['defeated'])
        self.assertGreater(candidates, 0)
        atomic_json(Path('outcome.json'), outcome | dict(standard=standard))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=candidates, choice=selection, samples_wall_cpu_ms=[sample],
                    verified_components=['GladiatorMovedByAllyTrait'], selection='真实友军换位后标准选择破魔双杀'))
