"""R184 clan assembly through real declarations, placement, and standard AI."""

from pathlib import Path

from hero_audit_iro_eye_choices import IroEyeChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AshigaruGatherAudit(IroEyeChoices):
    gather = 'ashigaru_gather'

    def assembly(self, actor, *placements):
        return self.skill(actor, self.gather, placements=[
            dict(id=target.unit_id, x=x, y=y) for target, x, y in placements
        ])

    @staticmethod
    def candidate_ids(preview):
        return {candidate['id'] for candidate in preview['selection']['candidates']}

    @staticmethod
    def record_positions(units):
        return {unit.unit_id: unit.position.to_dict() if unit.position is not None else None for unit in units}

    def standard_gathers_both_distant_allies_into_an_actual_ranged_kill(self):
        actor, archer, swordsman, enemy_clan = (create_hero(code, side) for code, side in (
            ('excel_r184', 1), ('excel_r180', 1), ('excel_r181', 1), ('excel_r181', 2)))
        foes = [create_hero('bard', 2) for _ in range(3)]
        board = self.allied_board(actor, [(actor, 5, 5), (archer, 14, 1), (swordsman, 14, 8),
                                          (enemy_clan, 12, 9), *((unit, 8, 4 + i) for i, unit in enumerate(foes))],
                                  (actor, archer, foes[0], swordsman, enemy_clan))
        actor.current_mana = 0
        for unit in foes:
            unit.current_hp, unit.current_mana = 0.125, 0
        self.assertGreater(board.distance_between_units(actor, archer), actor.targeting_range())
        self.assertTrue(all(board.distance_between_units(archer, foe) > archer.targeting_range() for foe in foes))
        skill = actor.get_skill(self.gather)
        self.assertEqual(self.candidate_ids(skill.preview(board, actor)), {
            archer.unit_id, swordsman.unit_id, enemy_clan.unit_id})
        manual = self.assembly(actor, (archer, 6, 5), (swordsman, 5, 6))
        self.save_board(board, actor, '两名远端同族有合法不同邻格。每个可能的弓手落格均面向一名真实残血敌人。另有合法敌方同族予取舍。')
        observed = {}
        for mode in ('manual', 'standard'):
            world = board if mode == 'manual' else self.restore()
            source, ranged, second, opposing = (world.get_unit(unit.unit_id) for unit in (actor, archer, swordsman, enemy_clan))
            chosen = manual if mode == 'manual' else ai.choose_turn_bundle_action(
                world, world.current_turn_bundle_units(), 'standard')[0]
            observed[mode] = dict(action=chosen)
            atomic_json(Path('outcome.json'), observed)
            self.assertEqual(chosen.get('skill_code'), self.gather)
            self.assertCountEqual([item['id'] for item in chosen['placements']], [ranged.unit_id, second.unit_id])
            receipt = world.build_queued_action(chosen)
            self.assertFalse(receipt.hostile)
            self.assertCountEqual(receipt.target_unit_ids, [ranged.unit_id, second.unit_id])
            self.play(world, chosen)
            skill = source.get_skill(self.gather)
            self.assertEqual((source.current_mana, skill.cooldown_remaining, source.position), (0, 3, core.Position(5, 5)))
            self.assertNotEqual(ranged.position, second.position)
            self.assertEqual((source.position.distance_to(ranged.position), source.position.distance_to(second.position),
                              opposing.position), (1, 1, core.Position(12, 9)))
            self.advance(world, ranged)
            target = world.get_unit(foes[ranged.position.y - 4].unit_id)
            strike = dict(type='attack', unit_id=ranged.unit_id, target_unit_id=target.unit_id)
            self.play(world, strike)
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual(ranged.normal_move_actions_used, 0)
            for remaining in (2, 1, 0):
                self.advance(world, source)
                self.assertEqual(skill.cooldown_remaining, remaining)
                landing = next(cell for cell in world.neighbors(source.position)
                               if cell != ranged.position and world.can_place_unit(ranged, cell, mover=ranged))
                recast = self.assembly(source, (ranged, landing.x, landing.y))
                if remaining:
                    with self.assertRaises(core.ActionError):
                        world.perform_action(recast)
            self.play(world, recast)
            self.assertEqual((ranged.position, skill.uses_this_battle, source.current_mana), (landing, 2, 0))
            observed[mode].update(landings=self.record_positions((ranged, second, opposing)), lethal=strike, recast=recast)
            atomic_json(Path('outcome.json'), observed)

    def gather_affects_named_bodies_on_both_sides_with_normal_defenses(self):
        actor, ally, ordinary, warded, immune, outsider = (create_hero(code, side) for code, side in (
            ('excel_r184', 1), ('excel_r181', 1), ('excel_r181', 2), ('bard', 2), ('excel_r183', 2), ('bard', 2)))
        warded.name = '紫炎守卫'
        clone = StandardCloneSummon(1, ally)
        clone.summoner_id = ally.unit_id
        grunt = create_hero('bard', 1)
        grunt.name, grunt.is_summon, grunt.summoner_id = '六武冢哨兵', True, ally.unit_id
        board = self.allied_board(actor, [(actor, 5, 5), (ally, 12, 2), (ordinary, 12, 4), (warded, 12, 5),
                                          (immune, 12, 6), (clone, 12, 7), (grunt, 12, 8),
                                          (outsider, 5, 4)], (actor, ordinary))
        actor.current_mana, ordinary.current_mana, warded.current_mana = 0, 2, 0
        warded.shields = 1
        before = self.record_positions((actor, ally, ordinary, warded, immune, clone, grunt, outsider))
        offered = actor.get_skill(self.gather).preview(board, actor)
        self.assertEqual(self.candidate_ids(offered), {unit.unit_id for unit in (ally, ordinary, warded, immune, clone, grunt)})
        self.assertTrue(immune.magic_immunity)
        for bad in (self.assembly(actor), self.assembly(actor, (actor, 4, 4)),
                    self.assembly(actor, (outsider, 4, 4)), self.assembly(actor, (ally, 3, 5)),
                    self.assembly(actor, (ally, 5, 4)), self.assembly(actor, (ally, 4, 4), (ally, 4, 5)),
                    self.assembly(actor, (ally, 4, 4), (ordinary, 4, 4))):
            with self.assertRaises(core.ActionError):
                board.perform_action(bad)
        self.assertEqual((actor.get_skill(self.gather).uses_this_battle, actor.current_mana), (0, 0))
        command = self.assembly(actor, (ally, 4, 4), (ordinary, 6, 4), (warded, 4, 5),
                                (immune, 6, 5), (clone, 4, 6), (grunt, 5, 6))
        declaration = board.build_queued_action(command)
        self.assertTrue(declaration.hostile)
        self.assertCountEqual(declaration.target_unit_ids, [unit.unit_id for unit in (ally, ordinary, warded, immune, clone, grunt)])
        self.save_board(board, actor, '双方合名本体、友方真实召唤和普通分身共同声明，另备同名普通盾、魔免及异名阻格。')
        board.perform_action(command)
        offered_reactions = board.reaction_snapshot_for(ordinary)['actions']
        self.assertIn('evasion', {option['action_code'] for option in offered_reactions})
        self.settle(board)
        after = self.record_positions((actor, ally, ordinary, warded, immune, clone, grunt, outsider))
        atomic_json(Path('outcome.json'), dict(command=command, before=before, after=after,
                    shield_after=warded.total_shields(), clone_alive=clone.alive,
                    outgoing_reactions=[option['action_code'] for option in offered_reactions]))
        self.assertEqual((ally.position, ordinary.position, grunt.position),
                         (core.Position(4, 4), core.Position(6, 4), core.Position(5, 6)))
        self.assertEqual((warded.position, immune.position, warded.total_shields()),
                         (core.Position(12, 5), core.Position(12, 6), 0))
        self.assertNotIn(clone.unit_id, board.units)
        self.assertEqual((actor.position, outsider.position, actor.current_mana), (core.Position(5, 5), core.Position(5, 4), 0))

    def bound_caster_can_still_formally_move_a_different_named_ally(self):
        actor, ally, binder = (create_hero(code, side) for code, side in (
            ('excel_r184', 1), ('excel_r180', 1), ('excel_r181', 2)))
        board = self.allied_board(actor, [(actor, 5, 5), (ally, 12, 3), (binder, 10, 5)], (binder, actor))
        actor.current_mana = binder.current_mana = 0
        self.play(board, self.skill(binder, 'iro_eye', target_unit_id=actor.unit_id))
        self.advance(board, actor)
        self.assertTrue(actor.has_status('六武冢之眼束缚'))
        with self.assertRaises(core.ActionError):
            board.perform_action(dict(type='move', unit_id=actor.unit_id, x=5, y=6))
        command = self.assembly(actor, (ally, 6, 5))
        try:
            self.play(board, command)
        except core.ActionError as error:
            rejection = str(error)
        else:
            rejection = None
        atomic_json(Path('outcome.json'), dict(command=command, rejection=rejection,
                    bound=actor.has_status('六武冢之眼束缚'), positions=self.record_positions((actor, ally))))
        self.assertIsNone(rejection)
        self.assertEqual((actor.position, ally.position, actor.get_skill(self.gather).uses_this_battle),
                         (core.Position(5, 5), core.Position(6, 5), 1))

    def gather_does_not_reveal_or_target_a_hidden_named_enemy(self):
        actor, ally, hidden = (create_hero(code, side) for code, side in (
            ('excel_r184', 1), ('excel_r181', 1), ('excel_r174', 2)))
        hidden.name = '紫炎潜伏哨'
        board = self.allied_board(actor, [(actor, 4, 4), (ally, 11, 3), (hidden, 13, 5)], (hidden, actor))
        hidden.current_mana, actor.current_mana = 1, 0
        self.play(board, self.skill(hidden, 'scorpion_dig'))
        self.advance(board, actor)
        self.assertTrue(hidden.is_stealthed())
        self.assertFalse(board.unit_can_be_selected(hidden, actor=actor)[0])
        published = next(action['preview'] for action in board.action_snapshot_for(actor)['actions']
                         if action['code'] == self.gather)
        nested = self.candidate_ids(published)
        self.assertIn(ally.unit_id, nested)
        start = hidden.position
        command = self.assembly(actor, (hidden, 5, 4))
        try:
            self.play(board, command)
        except core.ActionError as error:
            rejection = str(error)
        else:
            rejection = None
        atomic_json(Path('outcome.json'), dict(command=command, rejected=rejection,
                    public_ids=published['target_unit_ids'], candidate_ids=sorted(nested),
                    hidden_before=start.to_dict(), hidden_after=hidden.position.to_dict()))
        self.assertNotIn(hidden.unit_id, published['target_unit_ids'])
        self.assertNotIn(hidden.unit_id, nested)
        self.assertIsNotNone(rejection)
        self.assertEqual((hidden.position, actor.get_skill(self.gather).uses_this_battle), (start, 0))

    def gather_original_enemy_can_avoid_its_own_placement_by_real_evasion(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r184', 1), ('excel_r181', 1), ('excel_r180', 2)))
        board = self.allied_board(actor, [(actor, 5, 5), (ally, 12, 3), (enemy, 11, 4)], (actor, enemy))
        actor.current_mana, enemy.current_mana = 0, 2
        command = self.assembly(actor, (ally, 4, 5), (enemy, 6, 5))
        self.save_board(board, actor, '同一集结含友方与可回避的敌方名单位。')
        board.perform_action(command)
        self.assertEqual(board.pending_chain.current_unit_id(), enemy.unit_id)
        self.assertIn('evasion', {item['action_code'] for item in board.reaction_snapshot_for(enemy)['actions']})
        response = dict(type='chain_react', unit_id=enemy.unit_id, action_code='evasion', x=11, y=5)
        self.play(board, response)
        atomic_json(Path('outcome.json'), dict(action=command, response=response, positions=self.record_positions((ally, enemy)),
                    evasion_uses=enemy.get_skill('evasion').uses_this_turn, mana=enemy.current_mana))
        self.assertEqual((enemy.get_skill('evasion').uses_this_turn, enemy.current_mana), (1, 1.5))
        self.assertEqual((ally.position, enemy.position), (core.Position(4, 5), core.Position(11, 5)))
