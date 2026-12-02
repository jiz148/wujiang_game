"""R164 ordinary and clone Mana Drain through the real action entry point."""

import gzip
import random
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class BlackGodDrainAudit(GreatGodChoices):
    @staticmethod
    def drain(actor, victim):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='drain_mana', target_unit_id=victim.unit_id)

    def root_drains_at_four_and_respects_a_new_turn_shield(self):
        actor, near, far = (create_hero(code, side) for code, side in
                            (('excel_r164', 1), ('bard', 2), ('bard', 2)))
        actor.current_mana, actor.cannot_move, actor.cannot_attack = 1, True, True
        battle = self.make_board([(actor, 4, 5), (near, 8, 5), (far, 9, 5)], (actor, near, far))
        for other in battle.enemy_units(actor.player_id):
            other.current_mana = 3 if other in (near, far) else 0
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.drain(actor, far))
        self.assertEqual((actor.current_mana, far.current_mana), (1, 3))

        def play(board, action):
            source, victim, outside = (board.get_unit(unit.unit_id) for unit in (actor, near, far))
            victim_hp = victim.current_hp
            self.assertEqual(action['target_unit_id'], victim.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.current_mana, victim.current_mana, victim.current_hp, outside.current_mana),
                             (2, 2, victim_hp, 3))
            with self.assertRaises(core.ActionError):
                board.perform_action(action)
            self.assertEqual((source.current_mana, source.get_skill('drain_mana').uses_this_turn), (2, 1))

            self.advance(board, source)
            victim.shields = 1
            before = victim.current_mana
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((victim.total_shields(), victim.current_mana, source.current_mana), (0, before, 2))
            return dict(mana=source.current_mana, enemy_mana=victim.current_mana, enemy_shields=victim.total_shields())

        self.compare(battle, actor, '黑神无法走位，低于分身与穿刺费用，唯有四格内敌方可吸魔', self.drain(actor, near), play)

    def clones_and_true_body_take_the_appropriate_actions(self):
        root = create_hero('excel_r164', 1)
        enemy = create_hero('bard', 2)
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        root.current_mana = 1.5
        battle.add_unit(root, core.Position(2, 5))
        battle.add_unit(enemy, core.Position(10, 5))
        for index in range(22):
            soldier = create_hero('elite_soldier', 1 + index % 2)
            soldier.current_mana = 0
            battle.add_unit(soldier, core.Position(1 + index % 13, 12 + index // 13))
        battle.configure_turn_order([root.unit_id, enemy.unit_id])
        battle.start_battle()
        random.seed(2)
        battle.chess_rng.seed(2)
        positions = [(6, 5), (2, 4), (3, 4), (4, 4), (3, 5), (4, 6)]
        battle.perform_action(dict(type='skill', unit_id=root.unit_id, skill_code='black_god_split',
                                   cells=[dict(x=x, y=y) for x, y in positions]))
        self.settle(battle)
        self.advance(battle, root)
        clones = [unit for unit in battle.player_units(root.player_id)
                  if getattr(unit, 'black_god_source_id', None) == root.unit_id]
        source = next(unit for unit in clones if unit.position == core.Position(6, 5))
        self.assertEqual((root.position, root.current_mana, len(clones)), (core.Position(2, 5), 0, 6))
        self.assertTrue(all(unit.turn_ready for unit in clones))
        self.assertFalse(battle.unit_target_in_range_and_line(root, enemy, root.targeting_range()))
        enemy.current_mana = 3
        root.cannot_move = True
        payload = self.drain(source, enemy)
        self.save_board(battle, root, '黑神本人轮已有六个正式分身，唯一分身能实际吸魔；本体无魔且不能移动')
        positions_before = {unit.unit_id: unit.position for unit in clones}

        def play(board, action):
            owner = board.get_unit(root.unit_id)
            caster, victim = board.get_unit(source.unit_id), board.get_unit(enemy.unit_id)
            self.assertEqual((action['unit_id'], action['target_unit_id']), (caster.unit_id, victim.unit_id))
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((caster.current_mana, owner.current_mana, victim.current_mana), (1, 0, 2))
            with self.assertRaises(core.ActionError):
                board.perform_action(action)
            self.assertEqual(caster.get_skill('drain_mana').uses_this_turn, 1)
            return dict(caster=caster.unit_id, target=victim.unit_id, mana=caster.current_mana, enemy_mana=victim.current_mana)

        manual = play(battle, payload)
        restore = lambda: CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        paired = restore()
        start_wall, start_cpu = perf_counter(), process_time()
        action, _ = ai.choose_turn_bundle_action(paired, list(paired.current_turn_bundle_units()), 'standard')
        elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=action))
        self.assertEqual(action.get('skill_code'), 'drain_mana')
        self.assertEqual(play(paired, action), manual)

        advance_board = restore()
        owner, target = advance_board.get_unit(root.unit_id), advance_board.get_unit(enemy.unit_id)
        owner.cannot_move = False
        target.current_mana = 0
        start_distance = advance_board.distance_between_units(owner, target)
        progress, _ = ai.choose_turn_bundle_action(advance_board, list(advance_board.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=action, no_mana_enemy_choice=progress))
        self.assertEqual((progress.get('type'), progress.get('unit_id')), ('move', owner.unit_id))
        advance_board.perform_action(progress)
        self.settle(advance_board)
        self.assertLess(advance_board.distance_between_units(owner, target), start_distance)
        self.assertEqual({uid: advance_board.get_unit(uid).position for uid in positions_before}, positions_before)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=seed,
                    verified_components=['BlackGodCloneDrainTrait'], samples_wall_cpu_ms=[elapsed],
                    selection='分身真实进攻轮标准AI定向吸魔', choice=action))
