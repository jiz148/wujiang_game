"""R183 shared skills in signed ordinary and defensive battles."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_yaichi_fence import YaichiFenceAudit
from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class NizoKnockbackReceipt(core.Trait):
    def __init__(self):
        super().__init__('审计见证', '记录实际震开移动开始时二藏的护盾层数。')
        self.pushes = []

    def on_unit_moved(self, battle, context):
        if 'knockback' in context.tags:
            self.pushes.append((context.unit.unit_id, self.owner.total_shields()))


class NizoCommonAudit(YaichiFenceAudit):
    cells = staticmethod(ZiyanCommonAudit.cells)
    compare = ZiyanCommonAudit.compare

    def pierce_preserves_the_two_native_attacks_and_uses_its_own_limits(self):
        owner = create_hero('excel_r183', 1)
        near, far, ward, immune, edge = (create_hero('elite_soldier', 2) for _ in range(5))
        board = self.board([(owner, 1, 3), (near, 2, 3), (far, 3, 3), (ward, 1, 4),
                            (immune, 1, 5), (edge, 0, 3)], (owner, ward), width=10, height=10, thirty=True)
        owner.current_mana, owner.cannot_move = 3, True
        owner.get_skill('nizo_burst').cooldown_remaining = owner.get_skill('nizo_justice').cooldown_remaining = 2
        for unit in (near, far, ward, immune, edge):
            unit.current_mana, unit.base_stats.defense = 0, 2
        near.current_hp = far.current_hp = edge.current_hp = 0.25
        ward.max_health = ward.current_hp = immune.max_health = immune.current_hp = 8
        ward.shields = immune.shields = 1
        immune.magic_immunity = True
        owner.attacks_used = owner.attack_actions_per_turn()

        pierce = owner.get_skill('pierce')
        east = self.skill(owner, 'pierce', cells=self.cells((2, 3), (3, 3)))
        south = self.skill(owner, 'pierce', cells=self.cells((1, 4), (1, 5)))
        west = self.skill(owner, 'pierce', cells=self.cells((0, 3)))
        self.assertEqual((len(board.all_units()), owner.attacks_used, pierce.uses_this_turn), (30, 2, 0))
        for invalid in (self.cells((2, 3)), self.cells((3, 3), (4, 3)), self.cells((2, 3), (2, 5))):
            with self.assertRaises(core.ActionError):
                board.perform_action(east | {'cells': invalid})
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(owner, 'pierce', target_unit_id=near.unit_id))
        self.assertEqual((owner.current_mana, pierce.uses_this_turn), (3, 0))

        def settle(world, action):
            actor, shielded, magic = (world.get_unit(unit.unit_id) for unit in (owner, ward, immune))
            skill = actor.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), 'pierce')
            declared = world.build_queued_action(action)
            self.assertCountEqual(declared.target_cells, [core.Position(2, 3), core.Position(3, 3)])
            self.assertCountEqual(declared.target_unit_ids, [near.unit_id, far.unit_id])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (near, far)))
            self.assertEqual((actor.current_mana, actor.attacks_used, skill.uses_this_turn), (1.5, 2, 1))

            opposed = world.build_queued_action(south)
            self.assertCountEqual(opposed.target_unit_ids, [ward.unit_id, immune.unit_id])
            self.assertFalse(opposed.payload.get('ignore_shield') or opposed.payload.get('half_ignore_shield'))
            self.play(world, south)
            self.assertEqual((shielded.current_hp, shielded.total_shields(), magic.current_hp, magic.total_shields()),
                             (8, 0, 8, 1))
            self.assertEqual((actor.current_mana, skill.uses_this_turn), (0, 2))
            actor.current_mana = 1.5
            with self.assertRaises(core.ActionError):
                world.perform_action(west)
            self.assertEqual((actor.current_mana, skill.uses_this_turn), (1.5, 2))

            self.advance(world, actor)
            actor.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(west)
            self.assertEqual((actor.current_mana, skill.uses_this_turn), (1, 0))
            actor.gain_mana(0.5)
            self.assertEqual(world.build_queued_action(west).target_cells, [core.Position(0, 3)])
            self.play(world, west)
            self.assertNotIn(edge.unit_id, world.units)
            self.assertEqual((actor.current_mana, actor.attacks_used, skill.uses_this_turn), (0, 0, 1))
            return dict(defeated=sorted(declared.target_unit_ids), shielded_hp=shielded.current_hp, edge_defeated=True)

        self.compare(board, owner, '30单位，二藏两次普攻已用，东侧穿刺可同时击破近远两敌；南侧护盾与魔免、棋边均有实测。', east, settle)

    def knockback_saves_nizo_from_the_committed_melee_with_a_real_shield(self):
        owner, attacker, friend, enemy, immune, terrain, blocked, obstacle = (
            create_hero(code, side) for code, side in (
                ('excel_r183', 1), ('bard', 2), ('elite_soldier', 1), ('elite_soldier', 2),
                ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 1), ('elite_soldier', 1)))
        board = self.board([(owner, 5, 3), (attacker, 6, 3), (friend, 4, 3), (enemy, 5, 4),
                            (immune, 5, 2), (terrain, 6, 2), (blocked, 4, 4), (obstacle, 3, 5)],
                           (attacker, owner), width=10, height=10, thirty=True)
        board.blocked_cells.add((7, 1))
        owner.current_hp, owner.current_mana = 0.25, 1
        attacker.base_stats.attack, attacker.base_stats.attack_range = 12, 1
        attacker.current_mana = 0
        immune.magic_immunity = True
        owner.traits.append(NizoKnockbackReceipt().bind(owner))

        board.perform_action(self.attack(attacker, owner))
        pending = board.pending_chain.queued_action
        self.assertEqual(pending.target_cells, [core.Position(5, 3)])
        self.assertEqual(pending.target_unit_ids, [owner.unit_id])
        self.assertEqual(board.declared_source_position(pending.payload), core.Position(6, 3))
        self.assertEqual((board.pending_chain.current_unit_id(), owner.get_skill('knockback').chain_speed),
                         (owner.unit_id, 2))
        manual = dict(type='chain_react', unit_id=owner.unit_id, action_code='knockback')
        self.save_board(board, owner, '30单位，二藏将被近身普攻击破；反应推人与原宣言仍命中、盾先于位移皆有实测。')

        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(owner.unit_id, skipped.units)

        poor = self.restore()
        poor_actor = poor.get_unit(owner.unit_id)
        poor_actor.current_mana = 0.5
        with self.assertRaises(core.ActionError):
            poor.perform_action(manual)
        self.assertEqual((poor_actor.current_mana, poor_actor.get_skill('knockback').uses_this_turn), (0.5, 0))

        def play(world, action):
            nizo = world.get_unit(owner.unit_id)
            self.assertEqual(action.get('action_code'), 'knockback')
            self.play(world, action)
            pushes = next(trait for trait in nizo.traits if isinstance(trait, NizoKnockbackReceipt)).pushes
            self.assertCountEqual(pushes, [(unit.unit_id, 1) for unit in (attacker, friend, enemy)])
            destinations = {unit.unit_id: world.get_unit(unit.unit_id).position for unit in
                            (attacker, friend, enemy, immune, terrain, blocked, obstacle)}
            self.assertEqual(destinations, {unit.unit_id: core.Position(x, y) for unit, x, y in (
                (attacker, 7, 3), (friend, 3, 3), (enemy, 5, 5), (immune, 5, 2), (terrain, 6, 2),
                (blocked, 4, 4), (obstacle, 3, 5))})
            self.assertEqual((nizo.position, nizo.current_hp, nizo.current_mana, nizo.total_shields(),
                              nizo.get_skill('knockback').uses_this_turn), (core.Position(5, 3), 0.25, 0, 0, 1))
            return dict(hp=nizo.current_hp, pushed={unit_id: destinations[unit_id].to_dict() for unit_id, _ in pushes})

        expected = play(board, manual)
        restored = self.restore()
        ai_owner = restored.get_unit(owner.unit_id)
        options = restored.reaction_snapshot_for(ai_owner)['actions']
        actual_units = len(restored.all_units())
        self.assertEqual(actual_units, 30)
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(restored, ai_owner, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=manual, control=expected, standard_choice=selected, skip_defeated=True))
        self.assertIsNotNone(selected)
        self.assertEqual(play(restored, selected), expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=len(options), verified_components=['knockback'],
                    samples_wall_cpu_ms=[elapsed], selection='真实致命近身普攻的震开', choice=selected))

    def knockback_active_skill_trigger_leaves_a_shield_until_the_same_turn_ends(self):
        owner, source, friend, edge = (create_hero('excel_r183', 1), create_hero('elite_soldier', 2),
                                       create_hero('elite_soldier', 1), create_hero('elite_soldier', 1))
        board = self.board([(owner, 1, 3), (source, 4, 3), (friend, 1, 4), (edge, 0, 3)], (source, owner))
        source.base_stats.attack = 12
        owner.current_hp, owner.current_mana = 0.25, 1
        self.assertTrue(owner.magic_immunity)
        beam = self.skill(source, 'machine_gun', cells=self.cells((3, 3), (2, 3), (1, 3)))
        board.perform_action(beam)
        incoming = board.pending_chain.queued_action
        self.assertEqual((incoming.action_type, incoming.payload['skill_code'], incoming.target_unit_ids),
                         ('skill', 'machine_gun', [owner.unit_id]))
        options = board.reaction_snapshot_for(owner)['actions']
        self.assertIn('knockback', {option['action_code'] for option in options})
        self.play(board, dict(type='chain_react', unit_id=owner.unit_id, action_code='knockback'))
        self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields()), (0.25, 0, 1))
        self.assertEqual((friend.position, edge.position), (core.Position(1, 5), core.Position(0, 3)))
        self.assertIs(board.current_turn_unit(), source)
        self.play(board, dict(type='end_turn'))
        self.assertIs(board.current_turn_unit(), owner)
        self.assertEqual((owner.current_hp, owner.total_shields()), (0.25, 0))
        atomic_json(Path('outcome.json'), dict(skill='machine_gun', protected_hp=owner.current_hp,
                    edge=edge.position.to_dict(), pushed=friend.position.to_dict(), shield_before_end=1, shield_after_end=0))
