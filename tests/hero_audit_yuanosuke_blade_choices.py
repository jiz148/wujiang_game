"""R214 tactical Standard choices on actual signed thirty-unit boards."""

import random

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero


class YuanosukeBladeChoices(LucunChoices):
    def lily_board(self, *, full=False):
        owner = create_hero('excel_r214', 1)
        first, second = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 5, 5), (first, 12, 10), (second, 14, 3)], (owner, first, second))
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(owner.position))
        owner.max_health = 4
        owner.current_hp = owner.max_health if full else 0.25
        owner.current_mana = owner.max_mana() if full else 0
        command = self.skill(owner, 'lily_cut', cells=[dict(x=x, y=y) for y in (5, 6) for x in (6, 7)])
        self.assertTrue(owner.get_skill('lily_cut').can_use(board, owner, command)[0])
        self.assertEqual(board.build_queued_action(command).target_unit_ids, [])
        return board, owner, command

    def actual_lily(self, world, actor_id, command, seed):
        actor = world.get_unit(actor_id)
        lily = actor.get_skill('lily_cut')
        mana, hp = actor.current_mana, actor.current_hp
        self.assertEqual((command.get('type'), command.get('skill_code'), command.get('unit_id')),
                         ('skill', 'lily_cut', actor_id))
        self.assertEqual(world.build_queued_action(command).target_unit_ids, [])
        self.assertEqual(lily.mana_cost_for_payload(world, actor, command), 0)
        previous_rng = random.getstate()
        try:
            random.seed(seed)
            pre_draw = random.getstate()
            start = len(world.logs)
            self.play(world, command)
            self.assertNotEqual(random.getstate(), pre_draw)
        finally:
            random.setstate(previous_rng)
        lines = [line for line in world.logs[max(0, start - 8):] if '百合回复' in line]
        self.assertTrue(lines)
        self.assertEqual(lily.uses_this_turn, 1)
        self.assertFalse(any(lily.can_use(world, actor, {**command, 'payment_code': mode})[0]
                             for mode in ('free', 'paid')))
        return dict(delta_hp=actor.current_hp - hp, delta_mana=actor.current_mana - mana,
                    public_recovery=lines[-1], targets=[], shared_count=1, both_modes_closed=True)

    def standard_lily_uses_empty_legal_area_when_both_public_outcomes_recover(self):
        board, owner, hand = self.lily_board()
        self.save_board(board, owner, '30单位，百合区无敌人。猿之助只剩1/4血及0魔，公开掷到回血或回魔都会获益。两个种子从同存档真实结算。')
        expected = {}
        for seed, delta in ((1, (0, 1)), (2, (0.25, 0))):
            result = self.actual_lily(self.restore(), owner.unit_id, hand, seed)
            self.assertEqual((result['delta_hp'], result['delta_mana']), delta)
            expected[seed] = result
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_by_seed=expected, standard=choice, candidates=rows)
        self.assertEqual(choice.get('skill_code'), 'lily_cut')
        actual = {seed: self.actual_lily(self.restore(), owner.unit_id, choice, seed) for seed in expected}
        self.evidence(manual=hand, manual_by_seed=expected, standard=choice, actual_by_seed=actual, candidates=rows)
        self.assertEqual(actual, expected)

    def standard_holds_empty_lily_when_both_resources_are_full(self):
        board, owner, hand = self.lily_board(full=True)
        self.save_board(board, owner, '同样的空区可施放，但生命与魔力都满，两种公开随机恢复都没有效果。')
        actual_waste = {}
        for seed in (1, 2):
            result = self.actual_lily(self.restore(), owner.unit_id, hand, seed)
            self.assertEqual((result['delta_hp'], result['delta_mana']), (0, 0))
            actual_waste[seed] = result
        choice, rows = self.standard(board, owner)
        self.evidence(legal_empty_lily=hand, actual_empty_lily_by_seed=actual_waste, standard=choice, candidates=rows)
        self.assertEqual(choice.get('type'), 'end_turn')
        self.play(board, choice)
        self.assertEqual(owner.get_skill('lily_cut').uses_this_turn, 0)
        self.assertEqual((owner.current_hp, owner.current_mana), (owner.max_health, owner.max_mana()))

    def standard_bellflower_takes_three_certified_kills_that_rose_allows_to_evade(self):
        owner = create_hero('excel_r214', 1)
        evaders = [create_hero('excel_r164', 2) for _ in range(4)]
        reserve = create_hero('bard', 2)
        positions = ((4, 5), (6, 5), (5, 4), (5, 6))
        escapes = {enemy.unit_id: Position(x, y) for enemy, (x, y) in zip(evaders, ((3, 5), (7, 5), (5, 3), (5, 7)))}
        board = self.board([(owner, 5, 5), (reserve, 14, 9),
                            *((enemy, x, y) for enemy, (x, y) in zip(evaders, positions))],
                           (owner, *evaders, reserve))
        for enemy in evaders:
            enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.5, 0.5, 3
            enemy.physical_immunity = True
        reserve.current_mana = 0
        hand = self.skill(owner, 'bellflower_cut', cells=[dict(x=x, y=y) for x, y in positions[:3]])
        rose = self.skill(owner, 'rose_cut')
        self.assertEqual(set(board.build_queued_action(rose).target_unit_ids), escapes.keys())
        self.assertEqual(set(board.build_queued_action(hand).target_unit_ids), {unit.unit_id for unit in evaders[:3]})
        self.save_board(board, owner, '周围四名物免半血敌都自带真实收费回避，玫瑰可被他们分别闪走。铃兰只能选三格但不给回避机会，可确实消灭三名。')

        def finish(world, action):
            actor = world.get_unit(owner.unit_id)
            queued = world.build_queued_action(action)
            self.assertEqual(queued.payload.get('declared_blade_power'), 3)
            world.perform_action(action)
            used_evades = []
            for _ in range(12):
                window = world.pending_chain
                if window is None:
                    break
                uid = window.current_unit_id()
                options = {option.action_code for option in window.options_by_unit.get(uid, [])}
                if uid in escapes and 'evasion' in options:
                    world.perform_action(dict(type='chain_react', unit_id=uid, action_code='evasion', **escapes[uid].to_dict()))
                    used_evades.append(uid)
                else:
                    world.perform_action(dict(type='chain_skip'))
            self.assertIsNone(world.pending_chain)
            self.settle(world)
            cadence = next(trait for trait in actor.traits if type(trait).__name__ == 'BladeCadence')
            return dict(real_kills=sorted(escapes.keys() - world.units.keys()), actual_evasions=sorted(used_evades),
                        declared_targets=sorted(queued.target_unit_ids), cannot_evade=bool(queued.payload.get('cannot_evade')),
                        surviving_targets={uid: dict(hp=world.get_unit(uid).current_hp,
                                                     mana=world.get_unit(uid).current_mana,
                                                     position=world.get_unit(uid).position.to_dict())
                                           for uid in escapes if uid in world.units},
                        next_turn_evasions_earned=cadence.pending_evades)

        rose_result = finish(self.restore(), rose)
        self.assertFalse(rose_result['real_kills'])
        self.assertEqual(rose_result['actual_evasions'], sorted(escapes))
        self.assertEqual(rose_result['next_turn_evasions_earned'], 4)
        self.assertEqual(rose_result['surviving_targets'], {uid: dict(hp=0.5, mana=0, position=landing.to_dict())
                                                           for uid, landing in escapes.items()})
        expected = finish(board, hand)
        self.assertEqual(expected['real_kills'], sorted(unit.unit_id for unit in evaders[:3]))
        self.assertTrue(expected['cannot_evade'])
        self.assertFalse(expected['actual_evasions'])
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_result=expected, alternative_rose=rose, actual_rose_result=rose_result,
                      standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, alternative_rose=rose, actual_rose_result=rose_result,
                      standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual((choice.get('skill_code'), len(actual['real_kills']), actual['cannot_evade'], actual['actual_evasions']),
                         ('bellflower_cut', 3, True, []))
        self.assertEqual(actual['real_kills'], actual['declared_targets'])
