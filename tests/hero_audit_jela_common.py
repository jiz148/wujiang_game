"""R188 native ranged breath and Light Wall on formal declarations."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class JelaCommonAudit(MirrorCommonAudit):
    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def area(columns, rows):
        return [dict(x=x, y=y) for x in columns for y in rows]

    def standard_uses_a_legal_remote_breath_to_defeat_two_outside_direct_range(self):
        actor, first, second, outside = (create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (first, 9, 5), (second, 9, 6), (outside, 10, 5)],
                                (actor, first, second, outside))
        actor.cannot_move, actor.current_mana = True, 3
        actor.get_skill('sky_sanctuary').uses_this_battle = 1
        for foe in (first, second, outside):
            foe.current_hp, foe.current_mana, foe.base_stats.defense = 0.25, 0, 3
        breath = actor.get_skill('remote_dragon_breath')
        cast = self.skill(actor, breath.code, cells=self.area((8, 9), (5, 6)))
        self.assertEqual(actor.targeting_range(), 3)
        self.assertTrue(all(not board.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                            for unit in (first, second)))
        self.assertCountEqual(board.build_queued_action(cast).target_unit_ids, [first.unit_id, second.unit_id])

        def resolve(world, command):
            owner, spare = (world.get_unit(unit.unit_id) for unit in (actor, outside))
            self.assertCountEqual(world.build_queued_action(command).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, command)
            self.assertNotIn(first.unit_id, world.units)
            self.assertNotIn(second.unit_id, world.units)
            self.assertEqual((owner.current_mana, spare.current_hp, owner.get_skill(breath.code).uses_this_turn),
                             (1, 0.25, 1))
            return dict(mana=owner.current_mana, enemy_hp_outside=spare.current_hp, defeated=[first.unit_id, second.unit_id])

        self.compare(board, actor, '30单位。两敌位置均在洁拉范3之外，2×2含范内格，实际一招击破两敌。',
                     cast, resolve)

    def remote_breath_cuts_to_board_edges_and_uses_the_two_use_owner_clock(self):
        actor, shielded, immune, witness = (create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 3, 5), (shielded, 0, 4), (immune, 0, 5), (witness, 8, 5)],
                                (actor, shielded, immune, witness))
        actor.base_stats.mana = actor.current_mana = 6
        shielded.max_health = shielded.current_hp = 4
        immune.max_health = immune.current_hp = 4
        shielded.base_stats.defense = 3
        shielded.shields = immune.shields = 1
        immune.magic_immunity = True
        skill = actor.get_skill('remote_dragon_breath')
        clipped = self.skill(actor, skill.code, cells=self.area((0,), (4, 5)))
        outside = self.skill(actor, skill.code, cells=self.area((8, 9), (4, 5)))
        malformed = self.skill(actor, skill.code, cells=self.area((2, 3), (6, 7))[:-1])
        for rejected in (outside, malformed):
            with self.assertRaises(core.ActionError):
                board.perform_action(rejected)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (6, 0))
        self.play(board, clipped)
        self.assertEqual((shielded.current_hp, shielded.total_shields(), immune.current_hp, immune.total_shields(),
                          actor.current_mana, skill.uses_this_turn), (4, 0, 4, 1, 4, 1))
        damage = board.damage_rule.calculate_damage(actor.stat('attack'), shielded.stat('defense'))
        self.assertEqual(damage, 0.5)
        self.play(board, clipped)
        self.assertEqual((shielded.current_hp, actor.current_mana, skill.uses_this_turn), (3.5, 2, 2))
        with self.assertRaises(core.ActionError):
            board.perform_action(clipped)
        self.assertEqual((actor.current_mana, witness.current_hp), (2, witness.max_health))
        self.advance(board, actor)
        self.assertEqual(skill.uses_this_turn, 0)
        remaining_immune_shields = immune.total_shields()
        self.play(board, clipped)
        self.assertEqual((shielded.current_hp, shielded.total_shields(), immune.current_hp, immune.total_shields(),
                          actor.current_mana, skill.uses_this_turn), (3, 0, 4, remaining_immune_shields, 0, 1))
        atomic_json(Path('outcome.json'), dict(clipped=clipped, illegal=[outside, malformed], damage=damage,
                    total_paid=6, third_in_same_turn_rejected=True, next_turn_reopened=True))

    def standard_light_wall_saves_two_targets_and_pays_for_each(self):
        actor, ally, neighbor, foe, bystander = (create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('elite_soldier', 1), ('elite_soldier', 1), ('excel_r164', 2), ('elite_soldier', 1)))
        board = self.make_board([(actor, 5, 3), (ally, 5, 4), (neighbor, 6, 4), (foe, 7, 4), (bystander, 4, 4)],
                                (foe, actor, ally))
        for unit in (ally, neighbor, bystander):
            unit.current_hp, unit.current_mana = 0.25, 0
        actor.current_mana, foe.current_mana, foe.base_stats.attack = 2, 1.5, 10
        incoming = self.skill(foe, 'pierce', cells=self.area((5, 6), (4,)))
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(actor.get_skill('light_wall').chain_speed, 2)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [ally.unit_id, neighbor.unit_id])
        control = dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall',
                       target_unit_ids=[ally.unit_id, neighbor.unit_id])
        with self.assertRaises(core.ActionError):
            board.perform_action(dict(control, target_unit_ids=[ally.unit_id, bystander.unit_id]))
        self.assertEqual(actor.current_mana, 2)
        actual_units = len(board.all_units())
        self.assertEqual(actual_units, 30)
        self.save_board(board, actor, '30单位。真实敌方穿刺会击破两名友军，光墙有2魔可为两个实际受体各提供一盾。')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(ally.unit_id, skipped.units)
        self.assertNotIn(neighbor.unit_id, skipped.units)

        def protect(world, command):
            source, first, second, uninvolved = (world.get_unit(unit.unit_id)
                                                 for unit in (actor, ally, neighbor, bystander))
            self.assertEqual(command['action_code'], 'light_wall')
            self.assertCountEqual(command['target_unit_ids'], [first.unit_id, second.unit_id])
            self.play(world, command)
            result = (source.current_mana, first.current_hp, second.current_hp, uninvolved.current_hp,
                      first.total_shields(), second.total_shields())
            self.assertEqual(result, (0, 0.25, 0.25, 0.25, 0, 0))
            return result

        manual = protect(board, control)
        world = self.restore()
        owner = world.get_unit(actor.unit_id)
        offered = world.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(world, owner, offered, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=control, standard_choice=selected))
        self.assertIsNotNone(selected)
        self.assertEqual(protect(world, selected), manual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=len(offered), choice=selected,
                    verified_components=['light_wall'], samples_wall_cpu_ms=[sample],
                    selection='正式穿刺连锁中标准AI确实为两名实际受体挡住致命伤'))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=control, standard_choice=selected,
                    saved=[ally.unit_id, neighbor.unit_id], mana_left=0, skipped_loses_both=True))

    def light_wall_checks_the_actual_reactor_geometry_and_expires_if_unused(self):
        for x, y, mana in ((8, 5, 1), (6, 6, 1), (7, 5, 0.5)):
            actor, ally, enemy = (create_hero(code, side) for code, side in (
                ('excel_r188', 1), ('elite_soldier', 1), ('bard', 2)))
            board = self.make_board([(actor, 4, 5), (ally, x, y), (enemy, x, y - 1)], (enemy, actor))
            actor.current_mana, ally.current_hp, enemy.base_stats.attack = mana, 0.25, 10
            board.perform_action(self.attack(enemy, ally))
            self.assertNotIn('light_wall', [item['action_code'] for item in board.reaction_snapshot_for(actor)['actions']])
            self.settle(board)
            self.assertEqual(actor.current_mana, mana)
            self.assertNotIn(ally.unit_id, board.units)

        actor, enemy = (create_hero(code, side) for code, side in (('excel_r188', 1), ('bard', 2)))
        board = self.make_board([(actor, 4, 5), (enemy, 5, 5)], (enemy, actor))
        actor.current_hp, actor.current_mana, enemy.base_stats.attack = 0.25, 1, 10
        board.perform_action(self.attack(enemy, actor))
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.play(board, dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall',
                             target_unit_ids=[actor.unit_id]))
        self.assertEqual((actor.current_hp, actor.current_mana, actor.total_shields()), (0.25, 0, 0))

        actor, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('excel_r164', 1), ('excel_r165', 2)))
        board = self.make_board([(actor, 5, 5), (ally, 8, 5), (enemy, 10, 5)], (enemy, actor, ally))
        actor.current_mana, ally.current_mana, enemy.current_mana = 1, 1, 2
        incoming = self.skill(enemy, 'remote_dragon_breath', cells=self.area((8, 9), (5, 6)))
        board.perform_action(incoming)
        shield = dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall', target_unit_ids=[ally.unit_id])
        evade = dict(type='chain_react', unit_id=ally.unit_id, action_code='evasion', x=8, y=4)
        offered = {actor.unit_id: shield, ally.unit_id: evade}
        hp = ally.current_hp
        while offered:
            self.assertIsNotNone(board.pending_chain)
            player = board.pending_chain.current_unit_id()
            self.assertIn(player, offered)
            board.perform_action(offered.pop(player))
        self.settle(board)
        self.assertTrue(any(f'{ally.name} 获得了 1 层临时护盾' in log for log in board.logs))
        self.assertEqual((actor.current_mana, ally.current_hp, ally.total_shields(), ally.position),
                         (0, hp, 0, core.Position(8, 4)))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, shield=shield, evade=evade,
                    removed_unused_shield=True, self_guard=True, range_line_mana_rejected=True))
