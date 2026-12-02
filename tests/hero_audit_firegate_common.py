"""R182 shared movement and Protection on two signed 30-unit boards."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_yaichi_fence import YaichiFenceAudit
from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import AttackCountTrait, PierceSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class FiregateCommonAudit(YaichiFenceAudit):
    compare = ZiyanCommonAudit.compare

    def leap_opens_the_real_attack_without_using_normal_movement(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('elite_soldier', 1), ('elite_soldier', 2)))
        start, obstacle, landing = (core.Position(x, 4) for x in (2, 3, 5))
        enemy_x = landing.x + actor.targeting_range()
        board = self.board([(actor, start.x, start.y), (ally, obstacle.x, obstacle.y),
                            (enemy, enemy_x, 4)], (actor, enemy), width=12, height=11, thirty=True)
        open_cells = {unit.position for unit in board.all_units()}
        open_cells.update(core.Position(x, 4) for x in range(start.x, enemy_x + 1))
        board.blocked_cells.update((x, y) for x in range(board.width) for y in range(board.height)
                                   if core.Position(x, y) not in open_cells)
        enemy.current_hp, enemy.current_mana = 0.25, 0
        enemy.base_stats.defense = 1
        actor.current_mana = 0.75
        for code in ('firegate_divine_fire', 'firegate_bomb_whip'):
            skill = actor.get_skill(code)
            skill.sync_turn_scope(board)
            skill.uses_this_turn = 1
        jump = self.skill(actor, 'fly_leap', **landing.to_dict())
        attack = self.attack(actor, enemy)
        with self.assertRaises(core.ActionError):
            board.perform_action(jump)
        self.assertEqual((actor.position, actor.current_mana), (start, 0.75))
        actor.current_mana = 1
        for wrong in (jump | {'x': 4}, jump | {'x': 6}, self.walk(actor, 5, 4), attack):
            with self.assertRaises(core.ActionError):
                board.perform_action(wrong)
        self.assertEqual((actor.position, actor.current_mana, ally.position), (start, 1, obstacle))

        def follow(world, action):
            owner, friend = (world.get_unit(unit.unit_id) for unit in (actor, ally))
            skill = owner.get_skill('fly_leap')
            self.assertEqual(action.get('skill_code'), skill.code)
            self.play(world, action)
            self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn,
                              owner.normal_move_actions_used, friend.position), (landing, 0, 1, 0, obstacle))
            owner.gain_mana(1)
            back = self.skill(owner, 'fly_leap', **start.to_dict())
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.assertEqual((owner.position, owner.current_mana), (landing, 1))
            self.play(world, attack)
            self.assertNotIn(enemy.unit_id, world.units)
            self.advance(world, owner)
            self.play(world, back)
            self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn), (start, 0, 1))
            return dict(landing=landing.to_dict(), defeated=enemy.unit_id, returned=owner.position.to_dict())

        self.compare(board, actor, '唯一通道被友军堵住；飞跃三格可越过友军并进入真实击破射程。', jump, follow)

    def protection_preserves_firegate_in_a_real_lethal_window_and_refreshes(self):
        actor, ally, first, second = (create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('elite_soldier', 1), ('bard', 2), ('bard', 2)))
        first.skills.append(PierceSkill().bind(first))
        first.traits.append(AttackCountTrait(2).bind(first))
        for foe in (first, second):
            foe.base_stats.attack, foe.base_stats.attack_range = 10, 4
        board = self.board([(actor, 4, 4), (ally, 4, 5), (first, 3, 4), (second, 4, 2)],
                           (first, second, actor, ally), thirty=True)
        actor.current_hp, actor.current_mana = 0.25, 2
        ally.max_health = ally.current_hp = 8
        ally.current_mana = 0
        incoming = self.skill(first, 'pierce', cells=[core.Position(4, y).to_dict() for y in (4, 5)])
        response = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, (actor.unit_id, ally.unit_id))
        self.assertEqual(actor.get_skill('protection').chain_speed, 2)
        self.save_board(board, actor, '30单位，真实穿刺将击破火门并命中友军，第二敌将可在自己的回合再发动攻击。')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)

        def defend(world, action):
            owner, friend = (world.get_unit(unit.unit_id) for unit in (actor, ally))
            self.assertEqual((action.get('action_code'), action.get('unit_id')), ('protection', owner.unit_id))
            self.play(world, action)
            skill = owner.get_skill('protection')
            self.assertEqual((owner.current_hp, owner.current_mana, owner.protection_shields, skill.uses_this_turn),
                             (0.25, 1, 1, 1))
            self.assertLess(friend.current_hp, 8)
            self.assertEqual(friend.total_shields(), 0)
            return dict(hp=owner.current_hp, mana=owner.current_mana, shields=owner.protection_shields,
                        ally_hp=friend.current_hp)

        control = defend(board, response)
        exhausted = snapshots.loads(snapshots.dumps(board))
        spent, source = (exhausted.get_unit(unit.unit_id) for unit in (actor, first))
        self.play(exhausted, self.attack(source, spent))
        self.assertEqual((spent.current_hp, spent.current_mana, spent.total_shields()), (0.25, 1, 0))
        exhausted.perform_action(self.attack(source, spent))
        self.assertNotIn('protection', [option['action_code'] for option in
                                        exhausted.reaction_snapshot_for(spent)['actions']])
        self.settle(exhausted)
        self.assertNotIn(actor.unit_id, exhausted.units)

        self.advance(board, second)
        self.assertEqual(actor.total_shields(), 0)
        board.perform_action(self.attack(second, actor))
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.play(board, response)
        self.assertEqual((actor.current_hp, actor.current_mana, actor.protection_shields,
                          actor.get_skill('protection').uses_this_turn), (0.25, 0, 1, 1))
        self.advance(board, actor)
        self.assertEqual(actor.total_shields(), 0)

        trial = self.restore()
        owner = trial.get_unit(actor.unit_id)
        options = trial.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(trial, owner, options, 'standard') or {'type': 'chain_skip'}
        duration = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        record = dict(manual=response, control=control, standard_choice=choice, skip_defeated=True,
                      exhausted_defeated=True, refreshed=True)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(defend(trial, choice), control)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(trial.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(options), choice=choice,
                    verified_components=['protection'], samples_wall_cpu_ms=[duration],
                    selection='真实致命穿刺窗口中，完整标准AI实际付魔保护自己'))
