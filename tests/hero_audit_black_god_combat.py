"""黑神本体的穿刺与回避，使用正式动作和完整标准 AI。"""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_dao_common import DaoCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class BlackGodCombatAudit(DaoCommonAudit):
    def pierce_chooses_two_kills_and_obeys_cost_and_area_limits(self):
        actor = create_hero('excel_r164', 1)
        near, far, edge, immune, witness = (create_hero('bard', 2) for _ in range(5))
        battle = self.make_board([(actor, 1, 6), (near, 2, 5), (far, 3, 5), (edge, 0, 5),
                                  (immune, 0, 4), (witness, 1, 3)], (actor, edge))
        for enemy in battle.enemy_units(actor.player_id):
            enemy.current_mana = 0
        for target in (near, far):
            target.max_health, target.current_hp, target.base_stats.defense = 2, 0.5, 2
        for target in (edge, immune, witness):
            target.max_health = target.current_hp = 8
        edge.shields = 1
        immune.magic_immunity = True
        witness.base_stats.defense = 99
        self.use(battle, dict(type='move', unit_id=actor.unit_id, x=1, y=5))
        self.use(battle, dict(type='attack', unit_id=actor.unit_id, target_unit_id=witness.unit_id))
        self.assertEqual((actor.position, actor.normal_move_actions_used, actor.attacks_used),
                         (core.Position(1, 5), 1, 1))
        self.assertIn(witness.unit_id, battle.units)
        self.assertEqual((actor.stat('attack'), near.stat('defense'), far.stat('defense')), (3, 2, 2))
        self.assertEqual(battle.damage_rule.calculate_damage(actor.stat('attack'), near.stat('defense')), 1)

        control = self.pierce(actor, (2, 5), (3, 5))
        rejected = [self.pierce(actor, (2, 5)), self.pierce(actor, (2, 5), (3, 7)),
                    self.pierce(actor, (2, 7), (3, 7))]
        for invalid in rejected:
            with self.assertRaises(core.ActionError):
                battle.perform_action(invalid)
        self.assertEqual((actor.current_mana, actor.get_skill('pierce').uses_this_battle), (5, 0))

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            skill = source.get_skill('pierce')
            shielded, magic_immune = board.get_unit(edge.unit_id), board.get_unit(immune.unit_id)
            declaration = board.build_queued_action(action)
            self.assertCountEqual(declaration.target_unit_ids, [near.unit_id, far.unit_id])
            self.use(board, action)
            self.assertTrue(all(target.unit_id not in board.units for target in (near, far)))
            self.assertEqual((source.current_mana, skill.uses_this_turn, source.attacks_used), (3.5, 1, 1))

            clipped = self.pierce(source, (0, 5))
            self.use(board, clipped)
            self.assertEqual((shielded.current_hp, shielded.total_shields()), (8, 0))
            self.assertEqual((source.current_mana, skill.uses_this_turn), (2, 2))
            with self.assertRaises(core.ActionError):
                board.perform_action(clipped)
            self.assertEqual((source.current_mana, skill.uses_this_battle), (2, 2))

            self.advance(board, source)
            magic_immune.shields = 1
            guarded = self.pierce(source, (0, 4))
            before = source.current_mana
            self.use(board, guarded)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (before - 1.5, 1))
            self.assertEqual((magic_immune.current_hp, magic_immune.total_shields()), (8, 1))
            return dict(defeated=[near.unit_id, far.unit_id], illegal_forms=rejected, clipped=clipped,
                        third_rejected=True, next_turn_action=guarded, immune_hp=magic_immune.current_hp,
                        immune_shields=magic_immune.total_shields(), ending_mana=source.current_mana)

        self.compare(battle, actor, '已正式走过并普攻，本轮两敌在同一合法穿刺直线且全体敌军没有魔', control, play)

    def evasion_saves_black_god_and_resets_on_next_enemy_turn(self):
        actor = create_hero('excel_r164', 1)
        attacker, next_attacker = (create_hero('bard', 2) for _ in range(2))
        battle = self.make_board([(actor, 5, 5), (attacker, 6, 5), (next_attacker, 5, 4)],
                                 (attacker, next_attacker, actor))
        actor.current_hp, actor.current_mana = 0.5, 2
        attacker.base_stats.attack = next_attacker.base_stats.attack = 10
        attacker.base_attack_actions_per_turn = 3
        battle.blocked_cells.update({(4, 4), (4, 5), (4, 6), (6, 4), (6, 6)})
        origin, escape = core.Position(5, 5), core.Position(5, 6)
        attack = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=actor.unit_id)
        battle.perform_action(attack)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(battle.pending_chain.queued_action.target_unit_ids, [actor.unit_id])
        self.assertEqual(actor.get_skill('evasion').chain_speed, 2)
        self.save_board(battle, actor, '首个致命普攻挂起；黑神仅有南侧一格可回避')

        def response(cell):
            return dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion', **cell.to_dict())

        for cell in (origin, core.Position(6, 5), core.Position(5, 7), core.Position(4, 5)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(response(cell))
        self.assertEqual((actor.current_mana, actor.get_skill('evasion').uses_this_battle), (2, 0))
        skipped = self.restored()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)

        def dodge(board, payload, landing, hp, mana, uses):
            self.assertEqual(payload.get('action_code'), 'evasion')
            self.use(board, payload)
            source = board.get_unit(actor.unit_id)
            self.assertEqual((source.position, source.current_hp, source.current_mana,
                              source.normal_move_actions_used, source.get_skill('evasion').uses_this_turn),
                             (landing, hp, mana, 0, uses))
            return dict(action=payload, position=source.position.to_dict(), hp=source.current_hp,
                        mana=source.current_mana)

        manual = dodge(battle, response(escape), escape, 0.5, 1.5, 1)
        battle.perform_action(attack)
        second = dodge(battle, response(origin), origin, 0.5, 1, 2)
        self.assertEqual(attacker.attacks_used, 2)
        attacker.base_stats.attack = 1
        self.assertEqual(actor.stat('defense'), 3)
        self.assertEqual(battle.damage_rule.calculate_damage(attacker.stat('attack'), actor.stat('defense')), 0.125)
        battle.perform_action(attack)
        options = battle.reaction_snapshot_for(actor)['actions']
        self.assertNotIn('evasion', {option['action_code'] for option in options})
        self.settle(battle)
        self.assertEqual((attacker.attacks_used, actor.current_hp, actor.current_mana), (3, 0.375, 1))
        self.advance(battle, next_attacker)
        battle.perform_action(attack | {'unit_id': next_attacker.unit_id})
        self.assertIn('evasion', {option['action_code'] for option in battle.reaction_snapshot_for(actor)['actions']})
        following = dodge(battle, response(escape), escape, 0.375, 0.5, 1)

        restored = self.restored()
        reactor = restored.get_unit(actor.unit_id)
        options = restored.reaction_snapshot_for(reactor)['actions']
        wall, cpu = perf_counter(), process_time()
        decision = ai.choose_chain_reaction(restored, reactor, options, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        record = dict(attack=attack, no_reaction_destroyed=True, manual=manual, same_turn_second=second,
                      third_hit_hp=0.375, following_turn=following, standard_choice=decision)
        atomic_json(Path('outcome.json'), record)
        self.assertIsNotNone(decision)
        record['standard_result'] = dodge(restored, decision, escape, 0.5, 1.5, 1)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(record['standard_result'], manual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    verified_components=['evasion'], seed=self.audit_spec['seed'], candidates=len(options),
                    selection='正式致命普攻连锁中的黑神回避', choice=decision, samples_wall_cpu_ms=[sample]))
