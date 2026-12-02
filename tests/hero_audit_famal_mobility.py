"""R163 formal Shensu and Knockback choices with a 30-unit board."""

import gzip
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_famal_common import FamalCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class FamalMobilityAudit(FamalCommonAudit):
    def shensu_opens_a_real_attack(self):
        actor, enemy = create_hero('excel_r163', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 11, 5)], (actor, enemy))
        self.assertIsNotNone(battle.pending_damage_choice)
        battle.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='7,4,1'))
        actor.current_mana, enemy.current_hp = 1, 0.25
        landing = core.Position(10, 5)
        self.assertNotIn(landing, battle.reachable_positions(actor, max_distance=actor.normal_move_distance()))
        control = self.skill(actor, 'shensu')

        def play(board, action):
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            skill = source.get_skill('shensu')
            self.play(board, action)
            self.assertEqual((source.current_mana, source.normal_move_actions_used, source.normal_move_distance()), (0, 0, 6))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            self.play(board, dict(type='move', unit_id=source.unit_id, **landing.to_dict()))
            self.assertEqual((source.position, source.normal_move_actions_used, source.normal_move_distance()), (landing, 1, 3))
            self.play(board, dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id))
            self.assertNotIn(target.unit_id, board.units)
            return dict(position=landing.to_dict(), defeated=target.unit_id, haste_uses=skill.uses_this_battle)

        self.compare(battle, actor, '正式分配范1，神速可多走至攻击位并击破距6敌人', control, play)

    def knockback_prevents_a_lethal_attack(self):
        actor = create_hero('excel_r163', 1)
        attacker, adjacent = (create_hero('bard', 2) for _ in range(2))
        battle = self.ready_board(actor, [(actor, 5, 5), (attacker, 8, 5), (adjacent, 5, 6)],
                                  (actor, attacker, adjacent))
        actor.current_hp, actor.current_mana, attacker.base_stats.attack = 0.5, 1, 10
        self.advance(battle, attacker)
        incoming = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=actor.unit_id)
        battle.perform_action(incoming)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.save_board(battle, actor, '真实致命普攻响应，震开可护身并把邻敌推开一格')

        def restore():
            return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

        skipped = restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            self.assertEqual(source.get_skill('knockback').chain_speed, 2)
            self.play(board, action)
            pushed = board.get_unit(adjacent.unit_id)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.5, 0, 0))
            self.assertEqual((source.position, pushed.position), (core.Position(5, 5), core.Position(5, 7)))
            return dict(position=pushed.position.to_dict(), hp=source.current_hp, mana=source.current_mana)

        control = dict(type='chain_react', unit_id=actor.unit_id, action_code='knockback')
        manual = play(battle, control)
        standard = restore()
        source = standard.get_unit(actor.unit_id)
        actions = standard.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(standard, source, actions, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.get('action_code'), 'knockback')
        settled = play(standard, chosen)
        self.assertEqual(settled, manual)
        atomic_json(Path('outcome.json'), dict(manual=control, standard=chosen, settled=settled))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
                    verified_components=['knockback'], samples_wall_cpu_ms=[sample], candidates=len(actions),
                    seed=self.audit_spec['seed'], selection='真实攻击窗口里的标准AI震开选择', choice=chosen))
