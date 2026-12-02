"""R181 paid pierce, reactive evasion, and the independently granted free pierce."""

from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_yaichi_fence import YaichiFenceAudit
from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import AttackCountTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class IroCommonAudit(YaichiFenceAudit):
    cells = staticmethod(ZiyanCommonAudit.cells)
    compare = ZiyanCommonAudit.compare

    def paid_pierce_uses_skill_defenses_cost_and_true_two_cell_selection(self):
        actor = create_hero('excel_r181', 1)
        near, far, ward, immune, edge = (create_hero('elite_soldier', 2) for _ in range(5))
        board = self.board([(actor, 1, 3), (near, 2, 3), (far, 3, 3), (ward, 1, 4),
                            (immune, 1, 5), (edge, 0, 3)], (actor, ward), thirty=True)
        actor.cannot_move = True
        actor.get_skill('iro_eye').cooldown_remaining = 2
        actor.current_mana = 3
        for unit in (near, far, ward, immune, edge):
            unit.current_mana = 0
            unit.base_stats.attack = unit.base_stats.defense = 2
        near.current_hp = far.current_hp = edge.current_hp = 0.25
        ward.max_health = ward.current_hp = immune.max_health = immune.current_hp = 8
        ward.shields = immune.shields = 1
        immune.magic_immunity = True

        basic = board.build_queued_action(self.attack(actor, ward))
        self.assertTrue(basic.payload['ignore_shield'])
        actor.attacks_used = actor.attack_actions_per_turn()
        cast = self.skill(actor, 'pierce', cells=self.cells((2, 3), (3, 3)))
        south = self.skill(actor, 'pierce', cells=self.cells((1, 4), (1, 5)))
        clipped = self.skill(actor, 'pierce', cells=self.cells((0, 3)))
        for invalid in (self.cells((2, 3)), self.cells((3, 3), (4, 3)), self.cells((2, 3), (2, 5))):
            with self.assertRaises(core.ActionError):
                board.perform_action(cast | {'cells': invalid})
        self.assertEqual((len(board.all_units()), actor.current_mana, actor.get_skill('pierce').uses_this_turn), (30, 3, 0))

        def settle(world, action):
            owner, shielded, magic = (world.get_unit(unit.unit_id) for unit in (actor, ward, immune))
            skill = owner.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), 'pierce')
            queued = world.build_queued_action(action)
            self.assertCountEqual(queued.target_cells, [core.Position(2, 3), core.Position(3, 3)])
            self.assertCountEqual(queued.target_unit_ids, (near.unit_id, far.unit_id))
            self.play(world, action)
            self.assertNotIn(near.unit_id, world.units)
            self.assertNotIn(far.unit_id, world.units)
            self.assertEqual((owner.current_mana, owner.attacks_used, skill.uses_this_turn), (1.5, 1, 1))

            guarded = world.build_queued_action(south)
            self.assertCountEqual(guarded.target_unit_ids, (shielded.unit_id, magic.unit_id))
            self.assertFalse(guarded.payload.get('ignore_shield') or guarded.payload.get('half_ignore_shield'))
            self.play(world, south)
            self.assertEqual((shielded.current_hp, shielded.total_shields(), magic.current_hp, magic.total_shields()),
                             (8, 0, 8, 1))
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 2))
            owner.current_mana = 1.5
            with self.assertRaises(core.ActionError):
                world.perform_action(clipped)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (1.5, 2))

            self.advance(world, owner)
            owner.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(clipped)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (1, 0))
            owner.gain_mana(0.5)
            self.assertEqual(world.build_queued_action(clipped).target_cells, [core.Position(0, 3)])
            self.play(world, clipped)
            self.assertNotIn(edge.unit_id, world.units)
            self.assertEqual((owner.current_mana, owner.attacks_used, skill.uses_this_turn), (0, 0, 1))
            return dict(defeated=sorted(queued.target_unit_ids), ward_hp=shielded.current_hp, edge_defeated=True)

        self.compare(board, actor, '30单位，近远两格可同次击破，普攻已用。另有弱攻守普通盾、魔免与棋边对照。', cast, settle)

    def evasion_handles_real_lethal_attacks_and_resets_after_turn_change(self):
        actor, attacker, occupied = (create_hero(code, side) for code, side in (
            ('excel_r181', 1), ('bard', 2), ('elite_soldier', 1)))
        attacker.traits.append(AttackCountTrait(3).bind(attacker))
        attacker.base_stats.attack, attacker.base_stats.attack_range = 10, 4
        board = self.board([(actor, 0, 3), (attacker, 3, 3), (occupied, 0, 2)], (attacker, actor), thirty=True)
        actor.current_hp, actor.current_mana = 0.25, 0.5
        attack = self.attack(attacker, actor)
        board.perform_action(attack)
        pending = board.pending_chain.queued_action
        skill = actor.get_skill('evasion')
        self.assertEqual((pending.target_cells, skill.chain_speed), ([core.Position(0, 3)], 2))
        cells = skill.reaction_preview(board, actor, pending)['cells']
        self.assertIn(dict(x=1, y=3), cells)
        for x, y in ((-1, 3), (0, 3), (0, 2), (2, 3)):
            self.assertNotIn(dict(x=x, y=y), cells)
        self.save_board(board, actor, '30单位，边格伊郎将被普攻击破，相邻棋边、占用与距离均有对照。')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)

        manual = dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion', x=1, y=3)
        self.play(board, manual)
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana, skill.uses_this_turn),
                         (core.Position(1, 3), 0.25, 0, 1))
        actor.current_mana = 1
        board.perform_action(attack)
        self.play(board, manual | {'x': 0})
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana, skill.uses_this_turn),
                         (core.Position(0, 3), 0.25, 0.5, 2))
        actor.shields = 1
        board.perform_action(attack)
        self.assertNotIn('evasion', [option['action_code'] for option in board.reaction_snapshot_for(actor)['actions']])
        self.settle(board)
        self.assertEqual((actor.current_hp, actor.total_shields(), actor.current_mana), (0.25, 0, 0.5))
        self.advance(board, actor)
        self.advance(board, attacker)
        board.perform_action(attack)
        self.play(board, manual)
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana, skill.uses_this_turn),
                         (core.Position(1, 3), 0.25, 0, 1))

        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        options = restored.reaction_snapshot_for(owner)['actions']
        actual_units = len(restored.all_units())
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(restored, owner, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=chosen, skip_defeated=True, later_reused=True))
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.get('action_code'), 'evasion')
        self.play(restored, chosen)
        self.assertEqual((actual_units, owner.position.distance_to(core.Position(0, 3)), owner.current_hp,
                          owner.current_mana, owner.get_skill('evasion').uses_this_turn), (30, 1, 0.25, 0, 1))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=len(options), verified_components=['evasion'],
                    samples_wall_cpu_ms=[elapsed], selection='真实致命普攻中的一格回避', choice=chosen))

    def sword_bond_prefers_the_equivalent_free_action_and_renews_independently(self):
        actor = create_hero('excel_r181', 1)
        first, second, ward = (create_hero('elite_soldier', 2) for _ in range(3))
        sponsors = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047')]
        board = self.board([(actor, 4, 3), (first, 3, 3), (second, 2, 3), (ward, 4, 5),
                            (sponsors[0], 6, 0), (sponsors[1], 6, 1)], (actor, ward), thirty=True)
        swords = [actor, *sponsors]
        self.assertTrue(all(unit.role == '剑士' for unit in swords))
        roster = [SimpleNamespace(code=unit.hero_code) for unit in swords]
        tags = {unit.hero_code: {name: getattr(unit, name) for name in ('role', 'race', 'attribute')} for unit in swords}

        def sword_tier(members):
            return next(row for row in synergy_counts(members, tags) if (row['category'], row['name']) == ('role', '剑士'))

        free_code = 'chess_synergy_pierce'
        self.assertEqual((sword_tier(roster[:2])['tier'], sword_tier(roster)['tier']), (0, 1))
        self.assertNotIn(free_code, actor.skill_map())
        field = SynergyField({1: [sword_tier(roster)]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(free_code, actor.skill_map())
        self.assertNotIn(free_code, first.skill_map())
        actor.current_mana, actor.cannot_move = 1.5, True
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.get_skill('iro_eye').cooldown_remaining = 2
        for unit in (first, second, ward):
            unit.current_mana, unit.current_hp, unit.base_stats.defense = 0, 0.25, 1
        ward.shields = 1
        good = self.skill(actor, free_code, cells=self.cells((3, 3), (2, 3)))
        paid_equivalent = good | {'skill_code': 'pierce'}
        free_later = self.skill(actor, free_code, cells=self.cells((4, 4), (4, 5)))
        paid_later = free_later | {'skill_code': 'pierce'}
        self.assertEqual(len(board.all_units()), 30)
        self.assertTrue(actor.get_skill('pierce').can_use(board, actor, paid_equivalent)[0])
        self.assertTrue(actor.get_skill(free_code).can_use(board, actor, good)[0])
        self.assertCountEqual(board.build_queued_action(paid_equivalent).target_unit_ids,
                              board.build_queued_action(good).target_unit_ids)

        def settle(world, action):
            owner, protected = (world.get_unit(unit.unit_id) for unit in (actor, ward))
            free, paid = owner.get_skill(free_code), owner.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), free_code)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, (first.unit_id, second.unit_id))
            self.play(world, action)
            self.assertNotIn(first.unit_id, world.units)
            self.assertNotIn(second.unit_id, world.units)
            self.assertEqual((owner.current_mana, free.uses_this_turn, paid.uses_this_turn), (1.5, 1, 0))
            with self.assertRaises(core.ActionError):
                world.perform_action(free_later)
            self.assertEqual((protected.current_hp, protected.total_shields()), (0.25, 1))
            self.play(world, paid_later)
            self.assertEqual((owner.current_mana, free.uses_this_turn, paid.uses_this_turn,
                              protected.current_hp, protected.total_shields()), (0, 1, 1, 0.25, 0))
            self.advance(world, owner)
            self.assertTrue(free.can_use(world, owner, free_later)[0])
            self.assertEqual((owner.current_mana, free.uses_this_turn), (0, 0))
            self.play(world, free_later)
            self.assertNotIn(ward.unit_id, world.units)
            self.assertEqual((owner.current_mana, free.uses_this_turn), (0, 1))
            return dict(victims=sorted((first.unit_id, second.unit_id)), free_next_turn=True, mana=owner.current_mana)

        self.compare(board, actor, '30单位，同线两个可击破敌人，免费穿刺和1.5魔普通穿刺均合法。', good, settle)
