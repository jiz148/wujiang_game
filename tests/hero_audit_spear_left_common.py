"""R179 common and granted abilities through formal declarations."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_sword_synergy import Swords
from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import AttackCountTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SpearLeftCommonAudit(ZiyanCommonAudit):
    def large_pierce_reaches_the_third_cell_at_normal_cost(self):
        actor = create_hero('excel_r179', 1)
        near, far, shield, outside = (create_hero('elite_soldier', 2) for _ in range(4))
        battle = self.make_board([(actor, 5, 5), (near, 6, 5), (far, 8, 5),
                                  (shield, 5, 7), (outside, 9, 5)], (actor, outside))
        actor.current_mana, actor.cannot_move = 4, True
        near.current_hp = far.current_hp = 0.25
        shield.shields = 1
        cast = self.skill(actor, 'large_pierce', cells=self.cells((6, 5), (7, 5), (8, 5)))
        shield_cast = self.skill(actor, 'large_pierce', cells=self.cells((5, 6), (5, 7), (5, 8)))
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast | {'cells': cast['cells'][:2]})

        def resolve(world, action):
            owner, ward, witness = (world.get_unit(unit.unit_id) for unit in (actor, shield, outside))
            skill = owner.get_skill('large_pierce')
            self.assertEqual(action.get('skill_code'), skill.code)
            declaration = world.build_queued_action(action)
            self.assertCountEqual(declaration.target_cells, [core.Position(x, 5) for x in (6, 7, 8)])
            self.assertCountEqual(declaration.target_unit_ids, (near.unit_id, far.unit_id))
            witness_hp, shield_hp = witness.current_hp, ward.current_hp
            self.play(world, action)
            self.assertNotIn(near.unit_id, world.units)
            self.assertNotIn(far.unit_id, world.units)
            self.assertEqual((owner.current_mana, skill.uses_this_turn, witness.current_hp), (2.5, 1, witness_hp))
            self.play(world, shield_cast)
            self.assertEqual((owner.current_mana, ward.total_shields(), ward.current_hp, skill.uses_this_turn),
                             (1.0, 0, shield_hp, 2))
            owner.current_mana = 2
            with self.assertRaises(core.ActionError):
                world.perform_action(shield_cast)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (2, 2))
            return dict(cells=[cell.to_dict() for cell in declaration.target_cells], hp=ward.current_hp)

        self.compare(battle, actor, '同一直线外三格的敌人只能被大穿刺即时击破，另有普通盾对照', cast, resolve)
        edge_actor, edge_foe = create_hero('excel_r179', 1), create_hero('elite_soldier', 2)
        edge = self.make_board([(edge_actor, 1, 3), (edge_foe, 0, 3)], (edge_actor, edge_foe))
        edge_foe.current_hp = 0.25
        clipped = self.skill(edge_actor, 'large_pierce', cells=self.cells((0, 3)))
        self.assertEqual(edge.build_queued_action(clipped).target_cells, [core.Position(0, 3)])
        self.play(edge, clipped)
        self.assertNotIn(edge_foe.unit_id, edge.units)

    def shensu_reaches_the_only_immediate_spear_line(self):
        actor, target = create_hero('excel_r179', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 4, 5), (target, 13, 5)], (actor, target))
        actor.current_mana, target.current_hp = 1, 0.25
        for unit in board.enemy_units(actor.player_id):
            if unit is not target:
                unit.physical_immunity = True
        start = actor.position
        landing = core.Position(11, 5)
        base_movement = actor.normal_move_distance()
        self.assertNotIn(landing, board.reachable_positions(actor, max_distance=base_movement))
        manual = self.skill(actor, 'shensu')

        def resolve(world, action):
            owner, victim = (world.get_unit(unit.unit_id) for unit in (actor, target))
            self.assertEqual(action.get('skill_code'), 'shensu')
            self.play(world, action)
            self.assertEqual((owner.position, owner.current_mana, owner.normal_move_distance()), (start, 0, base_movement + 3))
            owner.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(manual)
            self.play(world, dict(type='move', unit_id=owner.unit_id, **landing.to_dict()))
            self.assertEqual((owner.position, owner.normal_move_distance(), owner.normal_move_actions_used), (landing, base_movement, 1))
            self.play(world, dict(type='attack', unit_id=owner.unit_id, cells=self.cells((12, 5))))
            self.assertNotIn(target.unit_id, world.units)
            return dict(position=owner.position.to_dict(), target=target.unit_id)

        self.compare(board, actor, '差七格进入两格枪线，速攻最多六格，神速普通移动实际击破', manual, resolve)

    def evasion_uses_real_windows_with_exact_step_and_twice_per_turn(self):
        actor, attacker = create_hero('excel_r179', 1), create_hero('bard', 2)
        occupied = create_hero('elite_soldier', 1)
        attacker.traits.append(AttackCountTrait(3).bind(attacker))
        board = self.make_board([(actor, 5, 5), (attacker, 6, 5), (occupied, 4, 5)], (attacker, actor))
        attacker.base_stats.attack, attacker.base_stats.attack_range = 10, 3
        actor.current_hp, actor.current_mana = 0.25, 2
        dance = actor.get_skill('spear_dance')
        dance.sync_turn_scope(board)
        dance.uses_this_turn = 1

        def attack(world):
            return world.perform_action(dict(type='attack', unit_id=attacker.unit_id, target_unit_id=actor.unit_id))

        attack(board)
        actions = board.reaction_snapshot_for(actor)['actions']
        self.assertNotIn('spear_dance', [option['action_code'] for option in actions])
        self.assertIn('evasion', [option['action_code'] for option in actions])
        self.assertEqual(actor.get_skill('evasion').chain_speed, 2)
        preview_cells = actor.get_skill('evasion').reaction_preview(board, actor, board.pending_chain.queued_action)['cells']
        self.assertNotIn(dict(x=4, y=5), preview_cells)
        self.assertNotIn(dict(x=5, y=5), preview_cells)
        self.assertNotIn(dict(x=3, y=5), preview_cells)
        self.save_board(board, actor, '两次可付费回避，收枪舞步本轮已用，来袭真实致命')
        command = dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion', x=5, y=6)

        def resolve(world, action):
            owner = world.get_unit(actor.unit_id)
            before = owner.position
            self.assertEqual(action.get('action_code'), 'evasion')
            self.play(world, action)
            self.assertEqual(owner.position.distance_to(before), 1)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.get_skill('evasion').uses_this_turn), (0.25, 1.5, 1))

        resolve(board, command)
        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        reactions = restored.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(restored, owner, reactions, 'standard')
        elapsed = ((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000)
        atomic_json(Path('outcome.json'), dict(manual=command, standard=selected))
        self.assertIsNotNone(selected)
        resolve(restored, selected)
        attack(board)
        self.play(board, command | dict(x=5, y=5))
        self.assertEqual((actor.current_hp, actor.current_mana, actor.get_skill('evasion').uses_this_turn), (0.25, 1, 2))
        attack(board)
        if board.pending_chain is not None:
            self.assertNotIn('evasion', [option['action_code'] for option in board.reaction_snapshot_for(actor)['actions']])
        self.settle(board)
        self.assertNotIn(actor.unit_id, board.units)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    candidates=len(reactions), seed=self.audit_spec['seed'], verified_components=['evasion'],
                    choice=selected, samples_wall_cpu_ms=[elapsed], selection='实际致命来袭时的标准回避'))

    def sword_bond_creates_a_free_legal_spear_choice(self):
        Swords.granted_pierce(self)
        restored = self.restore()
        actor = restored.current_turn_unit()
        actor.cannot_move = True
        actor.attacks_used = actor.attack_actions_per_turn()
        manual = self.skill(actor, 'chess_synergy_pierce', cells=self.cells((3, 3), (2, 3)))

        def resolve(world, action):
            owner = world.get_unit(actor.unit_id)
            mana = owner.current_mana
            self.assertEqual(action.get('skill_code'), 'chess_synergy_pierce')
            victims = world.build_queued_action(action).target_unit_ids
            self.assertEqual(len(victims), 2)
            self.play(world, action)
            self.assertTrue(all(uid not in world.units for uid in victims))
            self.assertEqual((owner.current_mana, owner.get_skill('large_pierce').uses_this_turn,
                              owner.get_skill('chess_synergy_pierce').uses_this_turn), (mana, 0, 1))
            return dict(victims=sorted(victims), mana=owner.current_mana)

        self.compare(restored, actor, '已用普攻且不能移动，免费穿刺与付费大穿刺均能击破同线两敌', manual, resolve)
