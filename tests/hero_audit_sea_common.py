"""R176's damaging areas and shared reaction on controlled real boards."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AreaReactionEntrant(core.Trait):
    def __init__(self, code, evader, entrant):
        super().__init__('区域声明受体对照')
        self.code = code
        self.evader_id = evader.unit_id
        self.entrant_id = entrant.unit_id
        self.original_cell = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == self.code and reaction.actor_id == self.evader_id
                and reaction.payload.get('action_code') == 'evasion'):
            battle.move_unit(battle.get_unit(self.entrant_id), self.original_cell, via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, max_distance=1)


class SeaCommonAudit(MirrorCommonAudit):
    wave = 'sea_emperor_wave'
    bomb = 'water_dragon_bomb'

    @staticmethod
    def rectangle(x, y, width, height):
        return [dict(x=column, y=row) for column in range(x, x + width) for row in range(y, y + height)]

    def wave_hits_remote_targets_with_paid_and_clipped_limits(self):
        actor = create_hero('excel_r176', 1)
        first, second, shielded, immune, edge = [create_hero('elite_soldier', 2) for _ in range(5)]
        ally = create_hero('elite_soldier', 1)
        board = self.make_board([(actor, 2, 5), (first, 5, 6), (second, 6, 7), (shielded, 3, 7),
                                 (immune, 4, 8), (edge, 0, 4), (ally, 4, 6)], (actor, edge))
        self.play(board, self.skill(actor, self.bomb, cells=self.rectangle(0, 0, 5, 3)))
        actor.current_mana, actor.cannot_move = 5, True
        for target in (first, second, shielded, immune, edge):
            target.base_stats.defense = 2
        shielded.shields = immune.shields = 1
        immune.magic_immunity = True
        control = self.skill(actor, self.wave, cells=self.rectangle(5, 6, 2, 2))
        defenses = self.skill(actor, self.wave, cells=self.rectangle(3, 7, 2, 2))
        edge_cast = self.skill(actor, self.wave, cells=self.rectangle(0, 4, 1, 2))
        self.assertFalse(board.unit_target_in_range_and_line(actor, first, actor.targeting_range()))
        self.assertGreater(board.distance_between_units(actor, second), actor.targeting_range())
        for invalid in (self.skill(actor, self.wave, cells=self.rectangle(5, 6, 1, 2)),
                        self.skill(actor, self.wave, cells=self.rectangle(6, 6, 2, 2))):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((actor.current_mana, actor.get_skill(self.wave).uses_this_turn), (5, 0))

        def settle(world, action):
            owner, with_shield, magic_immune, friend = [world.get_unit(u.unit_id)
                                                       for u in (actor, shielded, immune, ally)]
            skill = owner.get_skill(self.wave)
            queued = world.build_queued_action(action)
            self.assertCountEqual(queued.target_unit_ids, [first.unit_id, second.unit_id])
            self.assertEqual(len(queued.target_cells), 4)
            self.play(world, action)
            self.assertTrue(all(target.unit_id not in world.units for target in (first, second)))
            self.assertEqual((owner.current_mana, skill.uses_this_turn, friend.current_hp), (3, 1, 1))
            self.play(world, defenses)
            self.assertEqual((with_shield.current_hp, with_shield.total_shields(),
                              magic_immune.current_hp, magic_immune.total_shields()), (1, 0, 1, 1))
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (1, 2))
            owner.current_mana = 2
            with self.assertRaises(core.ActionError):
                world.perform_action(edge_cast)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (2, 2))
            self.advance(world, owner)
            owner.current_mana = 1.5
            with self.assertRaises(core.ActionError):
                world.perform_action(edge_cast)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (1.5, 0))
            owner.current_mana = 2
            self.assertEqual(world.build_queued_action(edge_cast).target_unit_ids, [edge.unit_id])
            self.play(world, edge_cast)
            self.assertNotIn(edge.unit_id, world.units)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 1))
            return dict(destroyed=sorted(queued.target_unit_ids), clipped=edge.unit_id, mana=owner.current_mana)

        self.compare(board, actor, '水龙弹已用，完整远程水波炮可同时击破范外边格和非直线敌人', control, settle)

    def bomb_chooses_the_full_long_rectangle_once(self):
        actor = create_hero('excel_r176', 1)
        near, distant, vertical_only = [create_hero('elite_soldier', 2) for _ in range(3)]
        board = self.make_board([(actor, 5, 5), (near, 8, 4), (distant, 12, 6), (vertical_only, 9, 8)],
                                (actor, distant))
        actor.current_mana, actor.cannot_move = 0, True
        near.base_stats.defense = distant.base_stats.defense = 2
        vertical_only.base_stats.defense = 3
        vertical_only.max_health = vertical_only.current_hp = 4
        control = self.skill(actor, self.bomb, cells=self.rectangle(8, 4, 5, 3))
        vertical = self.skill(actor, self.bomb, cells=self.rectangle(8, 4, 3, 5))
        patterns = actor.get_skill(self.bomb).preview(board, actor)['selection']['patterns']
        self.assertEqual({len(pattern) for pattern in patterns}, {15})
        self.assertEqual({len({cell['x'] for cell in pattern}) for pattern in patterns}, {3, 5})
        self.assertGreater(board.distance_between_units(actor, distant), actor.targeting_range())
        for invalid in (self.skill(actor, self.bomb, cells=self.rectangle(0, 0, 3, 4)),
                        self.skill(actor, self.bomb, cells=self.rectangle(11, 0, 5, 3))):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual(actor.get_skill(self.bomb).uses_this_battle, 0)

        def settle(world, action):
            owner, witness = [world.get_unit(u.unit_id) for u in (actor, vertical_only)]
            skill = owner.get_skill(self.bomb)
            queued = world.build_queued_action(action)
            self.assertCountEqual(queued.target_cells, [core.Position(**cell) for cell in control['cells']])
            self.assertCountEqual(queued.target_unit_ids, [near.unit_id, distant.unit_id])
            self.play(world, action)
            self.assertTrue(all(target.unit_id not in world.units for target in (near, distant)))
            self.assertEqual((witness.current_hp, owner.current_mana, skill.uses_this_battle), (4, 0, 1))
            self.advance(world, owner)
            with self.assertRaises(core.ActionError):
                world.perform_action(vertical)
            self.assertEqual((witness.current_hp, skill.uses_this_battle), (4, 1))
            return dict(destroyed=sorted(queued.target_unit_ids), vertical_target_hp=witness.current_hp, uses=1)

        self.compare(board, actor, '零魔，只有范内锚定的完整横向3×5能同时击破跨度四格的两敌', control, settle)
        alternate = self.restore()
        queued = alternate.build_queued_action(vertical)
        self.assertCountEqual(queued.target_unit_ids, [near.unit_id, vertical_only.unit_id])
        self.play(alternate, vertical)
        self.assertNotIn(near.unit_id, alternate.units)
        self.assertIn(distant.unit_id, alternate.units)
        self.assertEqual((alternate.get_unit(vertical_only.unit_id).current_hp,
                          alternate.get_unit(actor.unit_id).current_mana), (3.5, 0))

    def areas_keep_only_declared_recipients_still_inside(self):
        outcomes = {}
        for code, cells in ((self.wave, self.rectangle(5, 5, 2, 2)),
                            (self.bomb, self.rectangle(2, 4, 5, 3))):
            actor, evader, entrant, staying, ally = [create_hero(hero, side) for hero, side in (
                ('excel_r176', 1), ('excel_r168', 2), ('elite_soldier', 2),
                ('elite_soldier', 2), ('elite_soldier', 1))]
            board = self.make_board([(actor, 3, 5), (evader, 6, 5), (entrant, 7, 4),
                                     (staying, 6, 6), (ally, 5, 6)], (actor, evader))
            actor.traits.append(AreaReactionEntrant(code, evader, entrant).bind(actor))
            for target in (evader, entrant, staying, ally):
                target.max_health = target.current_hp = 4
                target.base_stats.defense = 3
                target.current_mana = 0
            actor.current_mana, evader.current_mana = 2, 0.5
            action = self.skill(actor, code, cells=cells)
            board.perform_action(action)
            self.assertIsNotNone(board.pending_chain)
            queued = board.pending_chain.queued_action
            self.assertCountEqual(queued.payload['declared_breath_target_ids'],
                                  [evader.unit_id, staying.unit_id, ally.unit_id])
            self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
            reaction = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=7, y=5)
            self.play(board, reaction)
            self.assertEqual((evader.position, entrant.position), (core.Position(7, 5), core.Position(6, 5)))
            self.assertEqual((evader.current_hp, entrant.current_hp, staying.current_hp, ally.current_hp),
                             (4, 4, 3.5, 3.5))
            self.assertEqual(actor.current_mana, 0 if code == self.wave else 2)
            outcomes[code] = dict(action=action, reaction=reaction, declared=queued.target_unit_ids,
                                  evader_hp=evader.current_hp, entrant_hp=entrant.current_hp,
                                  staying_hp=staying.current_hp, ally_hp=ally.current_hp)
        atomic_json(Path('outcome.json'), outcomes)

    def knockback_shields_and_pushes_in_the_real_enemy_window(self):
        actor, attacker, adjacent, friend, obstructed = [create_hero(hero, side) for hero, side in (
            ('excel_r176', 1), ('bard', 2), ('elite_soldier', 2),
            ('elite_soldier', 1), ('elite_soldier', 2))]
        board = self.make_board([(actor, 5, 5), (attacker, 8, 5), (adjacent, 5, 6),
                                 (friend, 4, 5), (obstructed, 6, 4)], (actor, attacker))
        actor.current_hp, actor.current_mana, attacker.base_stats.attack = 0.5, 1, 10
        board.blocked_cells.add((7, 3))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(actor, 'knockback'))
        self.advance(board, attacker)
        attack = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=actor.unit_id)
        board.perform_action(attack)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.save_board(board, actor, '敌人真实致命普攻，震开可护命且区分双方邻位及其外侧障碍')
        control = dict(type='chain_react', unit_id=actor.unit_id, action_code='knockback')
        skipped = self.restore()
        skipped.get_unit(actor.unit_id).current_mana = 0
        with self.assertRaises(core.ActionError):
            skipped.perform_action(control)
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)

        def settle(world, action):
            owner = world.get_unit(actor.unit_id)
            skill = owner.get_skill('knockback')
            self.assertEqual(skill.chain_speed, 2)
            self.play(world, action)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), skill.uses_this_turn),
                             (0.5, 0, 0, 1))
            positions = [world.get_unit(u.unit_id).position for u in (actor, adjacent, friend, obstructed)]
            self.assertEqual(positions, [core.Position(5, 5), core.Position(5, 7),
                                         core.Position(3, 5), core.Position(6, 4)])
            return dict(hp=owner.current_hp, mana=owner.current_mana, seats=[p.to_dict() for p in positions])

        manual = settle(board, control)
        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        options = restored.reaction_snapshot_for(owner)['actions']
        started, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(restored, owner, options, 'standard')
        sample = [(perf_counter() - started) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=selected))
        self.assertEqual((selected or {}).get('action_code'), 'knockback')
        settled = settle(restored, selected)
        self.assertEqual(settled, manual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(options), choice=selected,
                    verified_components=['knockback'], samples_wall_cpu_ms=[sample],
                    selection='真实敌方致命普攻窗口中，标准AI发动震开'))

        immune, outside_attacker, edge_ally = [create_hero(hero, side) for hero, side in (
            ('excel_r176', 1), ('bard', 2), ('elite_soldier', 1))]
        edge = self.make_board([(immune, 1, 5), (outside_attacker, 4, 5), (edge_ally, 0, 5)],
                               (outside_attacker, immune))
        immune.physical_immunity, immune.current_mana = True, 1
        edge.perform_action(dict(type='attack', unit_id=outside_attacker.unit_id, target_unit_id=immune.unit_id))
        self.assertEqual(edge.pending_chain.current_unit_id(), immune.unit_id)
        self.play(edge, dict(control, unit_id=immune.unit_id))
        self.assertEqual((immune.total_shields(), edge_ally.position), (1, core.Position(0, 5)))
        self.play(edge, dict(type='end_turn'))
        self.assertEqual(immune.total_shields(), 0)
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=selected, settled=settled,
                    untouched_edge_ally=edge_ally.position.to_dict(), unused_shield_after_end=immune.total_shields()))
