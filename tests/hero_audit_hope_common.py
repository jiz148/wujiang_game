"""R175 common skills, with fixed boards for standard AI and timing."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from hero_audit_protection import Protection
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class HopeCommonAudit(MirrorCommonAudit):
    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def cells(*points):
        return [dict(x=x, y=y) for x, y in points]

    def drain_wins_mana_and_can_be_stopped(self):
        actor = create_hero('excel_r175', 1)
        charged, empty, outside = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([(actor, 5, 5), (charged, 6, 5), (empty, 5, 6), (outside, 7, 5)],
                                (actor, outside))
        for target in (charged, empty):
            target.max_health = target.current_hp = 4
        self.play(board, self.skill(actor, 'hope_victory_sword'))
        actor.current_mana, actor.cannot_move, actor.cannot_attack = 0, True, True
        charged.current_mana, empty.current_mana, outside.current_mana = 1.5, 0, 2
        control = self.skill(actor, 'drain_mana', target_unit_id=charged.unit_id)
        original_hp = charged.current_hp
        with self.assertRaises(core.ActionError):
            board.perform_action(control | dict(target_unit_id=outside.unit_id))
        self.assertEqual((actor.current_mana, outside.current_mana), (0, 2))

        def settle(world, action):
            owner, target, decoy = [world.get_unit(u.unit_id) for u in (actor, charged, empty)]
            self.assertEqual(action.get('target_unit_id'), target.unit_id)
            self.play(world, action)
            skill = owner.get_skill('drain_mana')
            self.assertEqual((owner.current_mana, target.current_mana, target.current_hp, decoy.current_mana,
                              skill.uses_this_turn), (1, 0.5, original_hp, 0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.advance(world, owner)
            owner.current_mana, target.current_mana = owner.max_mana() - 0.25, 0.5
            self.play(world, control)
            self.assertEqual((owner.current_mana, target.current_mana, target.current_hp,
                              skill.uses_this_turn), (owner.max_mana(), 0, original_hp, 1))
            return dict(target=target.unit_id, hp=target.current_hp, capped_mana=owner.current_mana)

        self.compare(board, actor, '必胜之剑已用，霍普零魔，范内有魔与无魔目标可区分', control, settle)
        defended = self.restore()
        owner, target = [defended.get_unit(u.unit_id) for u in (actor, charged)]
        target.shields = 1
        self.play(defended, control)
        self.assertEqual((owner.current_mana, target.current_mana, target.current_hp, target.total_shields()),
                         (0, 1.5, original_hp, 0))

    def harden_prevents_defeat_and_expires_on_owner_clock(self):
        actor, enemy = create_hero('excel_r175', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 8, 5)], (actor, enemy))
        self.play(board, self.skill(actor, 'hope_victory_sword'))
        actor.current_mana, actor.current_hp, actor.cannot_move = 1, 0.5, True
        defense = actor.stat('defense')
        enemy.base_stats.attack, enemy.current_mana = defense, 0
        cast, incoming = self.skill(actor, 'harden'), self.attack(enemy, actor)

        def settle(world, action):
            owner, attacker = [world.get_unit(u.unit_id) for u in (actor, enemy)]
            self.play(world, action)
            status = owner.get_status('变硬')
            self.assertEqual((owner.current_mana, owner.stat('defense'), status.duration), (0, defense + 1, 2))
            owner.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.assertEqual(owner.current_mana, 1)
            owner.current_mana = 0
            self.advance(world, attacker)
            self.play(world, incoming)
            self.assertEqual((owner.current_hp, status.duration), (0.25, 2))
            self.advance(world, owner)
            self.assertEqual((owner.stat('defense'), status.duration), (defense + 1, 1))
            owner.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.advance(world, owner)
            self.assertFalse(owner.has_status('变硬'))
            self.assertEqual(owner.stat('defense'), defense)
            self.play(world, cast)
            self.assertEqual((owner.current_mana, owner.stat('defense')), (0, defense + 1))
            return dict(hp=owner.current_hp, expired_then_recast=True)

        self.compare(board, actor, '霍普已用必胜之剑且无法移动，守加一可活过真实下一敌将普攻', cast, settle)
        baseline = self.restore()
        self.advance(baseline, baseline.get_unit(enemy.unit_id))
        self.play(baseline, incoming)
        self.assertNotIn(actor.unit_id, baseline.units)

    def leap_crosses_ally_and_reaches_attack(self):
        actor, ally, enemy = [create_hero(code, side) for code, side in (
            ('excel_r175', 1), ('elite_soldier', 1), ('elite_soldier', 2))]
        board = self.make_board([(actor, 5, 5), (ally, 6, 5), (enemy, 9, 5)], (actor, enemy))
        board.blocked_cells.update((x, y) for x in range(4, 10) for y in (4, 6))
        board.blocked_cells.add((4, 5))
        actor.current_mana, enemy.current_hp, enemy.current_mana = 1, 0.25, 0
        leap, attack = self.skill(actor, 'fly_leap', x=8, y=5), self.attack(actor, enemy)
        for illegal in (dict(type='move', unit_id=actor.unit_id, x=8, y=5),
                        self.skill(actor, 'fly_leap', x=7, y=5), attack):
            with self.assertRaises(core.ActionError):
                board.perform_action(illegal)
        self.assertEqual((actor.position, actor.current_mana), (core.Position(5, 5), 1))

        def settle(world, action):
            owner, witness = [world.get_unit(u.unit_id) for u in (actor, ally)]
            skill = owner.get_skill('fly_leap')
            self.play(world, action)
            self.assertEqual((owner.position, witness.position, owner.current_mana, skill.uses_this_turn),
                             (core.Position(8, 5), core.Position(6, 5), 0, 1))
            owner.current_mana = 1
            back = self.skill(owner, 'fly_leap', x=5, y=5)
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (1, 1))
            self.play(world, attack)
            self.assertNotIn(enemy.unit_id, world.units)
            self.advance(world, owner)
            self.play(world, back)
            self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn),
                             (core.Position(5, 5), 0, 1))
            return dict(landing=action['x'], defeated=enemy.unit_id)

        self.compare(board, actor, '友军封住窄路，霍普能飞过同伴到唯一致命普攻落点', leap, settle)

    def pierce_hits_two_cells_and_keeps_its_limits(self):
        actor = create_hero('excel_r175', 1)
        first, second, shielded, edge = [create_hero('elite_soldier', 2) for _ in range(4)]
        friend = create_hero('elite_soldier', 1)
        board = self.make_board([(actor, 1, 5), (first, 2, 6), (second, 3, 7), (shielded, 1, 7),
                                 (edge, 0, 5), (friend, 1, 4)], (actor, shielded))
        actor.current_mana, actor.cannot_move = 4, True
        first.current_hp = second.current_hp = 0.25
        shielded.shields = 1
        control = self.skill(actor, 'pierce', cells=self.cells((2, 6), (3, 7)))
        into_shield = self.skill(actor, 'pierce', cells=self.cells((1, 6), (1, 7)))
        for illegal in (self.skill(actor, 'pierce', target_unit_id=first.unit_id),
                        self.skill(actor, 'pierce', cells=self.cells((2, 6))),
                        self.skill(actor, 'pierce', cells=self.cells((3, 7), (4, 8)))):
            with self.assertRaises(core.ActionError):
                board.perform_action(illegal)
        self.assertEqual((actor.current_mana, actor.get_skill('pierce').uses_this_turn), (4, 0))

        def settle(world, action):
            owner, shield, off_line_ally = [world.get_unit(u.unit_id) for u in (actor, shielded, friend)]
            skill = owner.get_skill('pierce')
            entry = world.build_queued_action(action)
            self.assertCountEqual(entry.target_unit_ids, (first.unit_id, second.unit_id))
            self.assertFalse(entry.payload['ignore_shield'])
            self.play(world, action)
            self.assertTrue(all(u.unit_id not in world.units for u in (first, second)))
            self.assertEqual((owner.current_mana, off_line_ally.current_hp, skill.uses_this_turn), (2.5, 1, 1))
            self.play(world, into_shield)
            self.assertEqual((owner.current_mana, shield.current_hp, shield.total_shields(), skill.uses_this_turn),
                             (1, 1, 0, 2))
            owner.current_mana = 3
            with self.assertRaises(core.ActionError):
                world.perform_action(into_shield)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (3, 2))
            self.advance(world, owner)
            owner.current_mana = 1
            clipped = self.skill(owner, 'pierce', cells=self.cells((0, 5)))
            with self.assertRaises(core.ActionError):
                world.perform_action(clipped)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (1, 0))
            owner.current_mana = 1.5
            world.get_unit(edge.unit_id).current_hp = 0.25
            self.assertEqual(world.build_queued_action(clipped).target_unit_ids, [edge.unit_id])
            self.play(world, clipped)
            self.assertNotIn(edge.unit_id, world.units)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 1))
            return dict(victims=sorted(entry.target_unit_ids), clipped=edge.unit_id, mana=owner.current_mana)

        self.compare(board, actor, '穿刺能同时击破斜线两名敌人，另有盾与地图边缘对照', control, settle)

    def protection_saves_hope_in_real_consecutive_windows(self):
        Protection.successive(self)
        board = self.restore()
        owner = board.get_unit(board.pending_chain.current_unit_id())
        self.assertEqual(owner.hero_code, 'excel_r175')
        options = board.reaction_snapshot_for(owner)['actions']
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(owner.unit_id, skipped.units)
        before = owner.current_hp, owner.current_mana
        wall, cpu = perf_counter(), process_time()
        action = ai.choose_chain_reaction(board, owner, options, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(before=before, standard=action, skip_destroyed=True))
        self.assertEqual((action or {}).get('action_code'), 'protection')
        self.play(board, action)
        self.assertEqual((owner.current_hp, owner.current_mana, owner.protection_shields),
                         (before[0], before[1] - 1, 1))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(options), choice=action,
                    verified_components=['protection'], samples_wall_cpu_ms=[sample],
                    selection='30单位真实致命区域攻击中，标准AI为霍普发动保护'))
