"""R180 shared uses with signed native-choice and formal settlement evidence."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import AttackCountTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class YaichiCommonAudit(ZiyanCommonAudit):
    def remote_pierce_uses_two_cells_with_one_in_range(self):
        actor = create_hero('excel_r180', 1)
        near, far, ward, immune = (create_hero('elite_soldier', 2) for _ in range(4))
        board = self.make_board([(actor, 5, 5), (near, 9, 5), (far, 10, 5),
                                 (ward, 5, 8), (immune, 5, 9)], (actor, near))
        actor.cannot_move = True
        actor.get_skill('yaichi_wood_bow').cooldown_remaining = 2
        actor.get_skill('yaichi_teleport').cooldown_remaining = 3
        near.current_hp = far.current_hp = 0.25
        for target in (ward, immune):
            target.current_hp = target.max_health = 8
            target.shields = 1
        immune.magic_immunity = True
        manual = self.skill(actor, 'remote_pierce', cells=self.cells((9, 5), (10, 5)))
        vertical = self.skill(actor, 'remote_pierce', cells=self.cells((5, 8), (5, 9)))
        self.assertIn(near.unit_id, board.basic_attack_preview_for_payload(actor)['target_unit_ids'])
        self.assertNotIn(far.unit_id, board.basic_attack_preview_for_payload(actor)['target_unit_ids'])
        with self.assertRaises(core.ActionError):
            board.perform_action(manual | {'cells': self.cells((10, 5), (11, 5))})
        self.assertEqual(actor.current_mana, 4)

        def resolve(world, action):
            owner, shielded, magic = (world.get_unit(unit.unit_id) for unit in (actor, ward, immune))
            skill = owner.get_skill('remote_pierce')
            self.assertEqual(action.get('skill_code'), skill.code)
            declaration = world.build_queued_action(action)
            self.assertCountEqual(declaration.target_unit_ids, (near.unit_id, far.unit_id))
            self.assertCountEqual(declaration.target_cells, [core.Position(9, 5), core.Position(10, 5)])
            self.play(world, action)
            self.assertNotIn(near.unit_id, world.units)
            self.assertNotIn(far.unit_id, world.units)
            self.assertEqual((owner.current_mana, owner.attacks_used, skill.uses_this_turn), (2.5, 0, 1))
            self.play(world, vertical)
            self.assertEqual((owner.current_mana, shielded.current_hp, shielded.total_shields(),
                              magic.current_hp, magic.total_shields(), skill.uses_this_turn), (1, 8, 0, 8, 1, 2))
            owner.current_mana = 2
            with self.assertRaises(core.ActionError):
                world.perform_action(vertical)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (2, 2))
            self.advance(world, owner)
            owner.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(vertical)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (1, 0))
            owner.gain_mana(0.5)
            self.play(world, vertical)
            self.assertLess(shielded.current_hp, 8)
            self.assertEqual((owner.current_mana, magic.current_hp, magic.total_shields(), skill.uses_this_turn),
                             (0, 8, 0, 1))
            return dict(victims=sorted(declaration.target_unit_ids), mana=owner.current_mana, ward_hp=shielded.current_hp)

        self.compare(board, actor, '相邻的一个残血目标在范边缘，第二个在范外。保留普通盾和魔免对照', manual, resolve)

    def shensu_reaches_the_ranged_attack_that_otherwise_cannot_land(self):
        actor, target = create_hero('excel_r180', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 4, 5), (target, 15, 5)], (actor, target))
        actor.current_mana, target.current_hp = 1, 0.25
        actor.get_skill('yaichi_wood_bow').cooldown_remaining = 2
        actor.get_skill('yaichi_teleport').cooldown_remaining = 3
        landing = core.Position(11, 5)
        base = actor.normal_move_distance()
        self.assertNotIn(landing, board.reachable_positions(actor, max_distance=base))
        control = self.skill(actor, 'shensu')

        def resolve(world, action):
            owner = world.get_unit(actor.unit_id)
            self.assertEqual(action.get('skill_code'), 'shensu')
            self.play(world, action)
            self.assertEqual((owner.position, owner.current_mana, owner.normal_move_distance()),
                             (core.Position(4, 5), 0, base + 3))
            owner.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.play(world, dict(type='move', unit_id=owner.unit_id, **landing.to_dict()))
            self.assertEqual((owner.position, owner.normal_move_distance(), owner.normal_move_actions_used), (landing, base, 1))
            self.play(world, dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id))
            self.assertNotIn(target.unit_id, world.units)
            return dict(target=target.unit_id, landing=landing.to_dict())

        self.compare(board, actor, '原最大移动四格，神速七格后才能进入唯一范4击破线', control, resolve)

    def evasion_works_at_the_edge_twice_against_real_attacks(self):
        actor, attacker = create_hero('excel_r180', 1), create_hero('bard', 2)
        occupied = create_hero('elite_soldier', 1)
        attacker.traits.append(AttackCountTrait(3).bind(attacker))
        attacker.base_stats.attack, attacker.base_stats.attack_range = 10, 4
        board = self.make_board([(actor, 0, 5), (attacker, 3, 5), (occupied, 0, 4)], (attacker, actor))
        actor.current_hp, actor.current_mana = 0.25, 0.5
        actor.get_skill('yaichi_teleport').cooldown_remaining = 3
        attack = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=actor.unit_id)
        board.perform_action(attack)
        pending = board.pending_chain.queued_action
        skill = actor.get_skill('evasion')
        self.assertEqual(pending.target_cells, [core.Position(0, 5)])
        self.assertEqual(skill.chain_speed, 2)
        cells = skill.reaction_preview(board, actor, pending)['cells']
        for x, y in ((-1, 5), (0, 5), (0, 4), (2, 5)):
            self.assertNotIn(dict(x=x, y=y), cells)
        self.save_board(board, actor, '零号边格的真实致命攻击；可朝来源接近一格，另设原地、占用和两格反例')
        manual = dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion', x=1, y=5)
        self.play(board, manual)
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana, skill.uses_this_turn),
                         (core.Position(1, 5), 0.25, 0, 1))
        actor.current_mana = 1
        board.perform_action(attack)
        self.play(board, manual | dict(x=0))
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana, skill.uses_this_turn),
                         (core.Position(0, 5), 0.25, 0.5, 2))
        board.perform_action(attack)
        self.assertNotIn('evasion', [option['action_code'] for option in board.reaction_snapshot_for(actor)['actions']])
        self.settle(board)
        self.assertNotIn(actor.unit_id, board.units)

        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        options = restored.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(restored, owner, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=chosen, third_defeated=True))
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.get('action_code'), 'evasion')
        self.play(restored, chosen)
        self.assertEqual((owner.position.distance_to(core.Position(0, 5)), owner.current_hp, owner.current_mana), (1, 0.25, 0))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(options), verified_components=['evasion'],
                    samples_wall_cpu_ms=[elapsed], selection='真实致命普攻中的一格回避', choice=chosen))
