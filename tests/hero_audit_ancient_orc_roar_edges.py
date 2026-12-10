"""R201 live field boundaries exercised through formal moves and skills."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.ancient_orc import AncientOrcRoarField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class AncientOrcRoarEdges(MirrorCommonAudit):
    def fixture(self, pieces, order, *, reserved=0):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, cell in pieces:
            board.add_unit(unit, cell)
        for index in range(30 - len(pieces) - reserved):
            spare = create_hero('elite_soldier', 1 + (index % 2))
            board.add_unit(spare, Position(1 + index % 13, 12 + index // 13))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        return board

    def roar(self, board, owner):
        self.play(board, self.skill(owner, 'ancient_orc_roar'))
        field, = [effect for effect in board.field_effects if isinstance(effect, AncientOrcRoarField)]
        return field

    @staticmethod
    def move(unit, *steps):
        return dict(type='move', unit_id=unit.unit_id, path=[step.to_dict() for step in steps])

    @staticmethod
    def attack(unit, enemy, cell=None):
        return dict(type='attack', unit_id=unit.unit_id, target_unit_id=enemy.unit_id,
                    **(cell or enemy.position).to_dict())

    def insider_can_leave_and_attack_but_cannot_reenter_one_ordered_path(self):
        owner, enemy = create_hero('excel_r201', 1), create_hero('excel_r201', 2)
        ally = create_hero('elite_soldier', 1)
        inside, outside, reentry = Position(8, 5), Position(9, 5), Position(8, 4)
        board = self.fixture([(owner, Position(5, 5)), (enemy, inside), (ally, Position(9, 6))],
                             (owner, enemy, ally))
        field = self.roar(board, owner)
        self.assertEqual(len(field.affected_cells(board)), 49)
        self.advance(board, enemy)
        ally.current_hp = ally.max_health = 10
        enemy.current_mana = 2
        attack = self.attack(enemy, ally)
        harden = self.skill(enemy, 'harden')
        with self.assertRaises(ActionError):
            board.perform_action(attack)
        with self.assertRaises(ActionError):
            board.perform_action(harden)
        with self.assertRaises(ActionError):
            board.perform_action(self.move(enemy, outside, reentry))
        self.assertEqual((enemy.position, enemy.normal_move_actions_used, enemy.attacks_used,
                          enemy.current_mana, ally.current_hp), (inside, 0, 0, 2, 10))
        self.play(board, self.move(enemy, outside))
        self.assertEqual(enemy.position, outside)
        self.assertFalse(field.locked(board, enemy))
        self.play(board, harden)
        self.assertEqual((enemy.current_mana, enemy.stat('defense')), (1, 5))
        self.play(board, attack)
        self.assertLess(ally.current_hp, 10)
        self.advance(board, ally)
        self.play(board, self.move(ally, Position(8, 6)))
        self.assertEqual(ally.position, Position(8, 6))
        self.advance(board, enemy)
        with self.assertRaises(ActionError):
            board.perform_action(self.move(enemy, inside, Position(9, 4)))
        with self.assertRaises(ActionError):
            board.perform_action(self.move(enemy, inside))
        self.assertEqual(enemy.position, outside)
        atomic_json(Path('outcome.json'), dict(field_cells=49, exited=outside.to_dict(),
                                             defense=5, enemy_move_actions=enemy.normal_move_actions_used,
                                             target_hp=ally.current_hp, friendly_entry=ally.position.to_dict()))

    def enemy_summon_inside_cannot_attack_in_outside_parents_turn(self):
        owner, parent = create_hero('excel_r201', 1), create_hero('excel_r197', 2)
        close, distant = (create_hero('elite_soldier', 1) for _ in range(2))
        board = self.fixture([(owner, Position(5, 5)), (parent, Position(9, 4)),
                              (close, Position(7, 7)), (distant, Position(10, 7))],
                             (parent, owner, close, distant), reserved=1)
        landing = Position(8, 7)
        self.play(board, self.skill(parent, 'summon_medium_stone', **landing.to_dict()))
        child, = [unit for unit in board.units.values()
                  if unit.hero_code == 'medium_stone' and unit.summoner_id == parent.unit_id]
        self.advance(board, owner)
        field = self.roar(board, owner)
        self.assertFalse(field.inside(board, parent))
        self.assertTrue(field.inside(board, child))
        self.assertTrue(any(cell.x == 9 for cell in board.unit_cells(child)))
        self.advance(board, parent)
        self.assertIn(child, board.current_turn_bundle_units())
        self.assertTrue(child.turn_ready)
        close.current_hp = close.max_health = distant.current_hp = distant.max_health = 10
        with self.assertRaises(ActionError):
            board.perform_action(self.attack(child, close))
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(child, 'summon_small_stone', x=9, y=9))
        self.assertEqual((child.attacks_used, close.current_hp), (0, 10))
        self.play(board, self.attack(parent, distant))
        self.assertLess(distant.current_hp, 10)
        atomic_json(Path('outcome.json'), dict(inside_child=child.unit_id, outside_parent=parent.unit_id,
                                             child_attack_uses=0, inside_target_hp=close.current_hp,
                                             outside_target_hp=distant.current_hp))

    def hostile_teleport_only_loses_the_conflicting_landing(self):
        inputs = []
        for enabled in (False, True):
            owner, enemy = create_hero('excel_r201', 1), create_hero('excel_r054', 2)
            board = self.fixture([(owner, Position(5, 5)), (enemy, Position(10, 5))], (owner, enemy))
            if enabled:
                self.roar(board, owner)
            self.advance(board, enemy)
            skill = enemy.get_skill('magus_blink')
            inside, outside = Position(8, 5), Position(10, 4)
            spell_inside = self.skill(enemy, skill.code, **inside.to_dict())
            if enabled:
                self.assertNotIn(inside.to_dict(), skill.preview(board, enemy)['cells'])
                self.assertIn(outside.to_dict(), skill.preview(board, enemy)['cells'])
                mana = enemy.current_mana
                with self.assertRaises(ActionError):
                    board.perform_action(spell_inside)
                self.assertEqual((enemy.position, enemy.current_mana, skill.uses_this_battle,
                                  skill.cooldown_remaining), (Position(10, 5), mana, 0, 0))
                self.play(board, self.skill(enemy, skill.code, **outside.to_dict()))
                self.assertEqual(enemy.position, outside)
            else:
                self.play(board, spell_inside)
                self.assertEqual(enemy.position, inside)
            self.assertEqual((skill.uses_this_battle, skill.cooldown_remaining), (1, 2))
            inputs.append(dict(roar=enabled, actual_landing=enemy.position.to_dict(),
                               uses=skill.uses_this_battle, remaining=skill.cooldown_remaining))
        atomic_json(Path('outcome.json'), dict(branches=inputs))

    def field_tracks_real_source_movement_and_ends_immediately_on_defeat(self):
        owner, overtaken, killer = (create_hero('excel_r201', 1), create_hero('excel_r054', 2),
                                    create_hero('elite_soldier', 2))
        board = self.fixture([(owner, Position(5, 5)), (overtaken, Position(9, 5)),
                              (killer, Position(10, 5))], (owner, overtaken, killer))
        owner.current_hp = 0.25
        killer.base_stats.attack, killer.base_stats.attack_range = 12, 4
        field = self.roar(board, owner)
        self.assertNotIn(Position(9, 5), field.affected_cells(board))
        self.play(board, self.move(owner, Position(6, 5)))
        self.assertIn(Position(9, 5), field.affected_cells(board))
        self.assertNotIn(Position(2, 5), field.affected_cells(board))
        self.advance(board, overtaken)
        exit_ = Position(10, 4)
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(overtaken, 'magus_blink', **exit_.to_dict()))
        self.play(board, self.move(overtaken, exit_))
        self.assertEqual(overtaken.position, exit_)
        self.assertFalse(field.locked(board, overtaken))
        self.advance(board, killer)
        with self.assertRaises(ActionError):
            board.perform_action(self.move(killer, Position(9, 5)))
        self.play(board, self.attack(killer, owner))
        self.assertFalse(owner.alive)
        self.assertNotIn(field, board.field_effects)
        self.assertIsNone(board.winner)
        self.play(board, self.move(killer, Position(9, 5)))
        self.assertEqual(killer.position, Position(9, 5))
        atomic_json(Path('outcome.json'), dict(source_moved=Position(6, 5).to_dict(), source_destroyed=True,
                                             enemy_exit=exit_.to_dict(), entry_after_death=killer.position.to_dict()))

    def field_lasts_two_later_owner_turns_and_roar_recasts_on_fourth(self):
        owner, enemy = create_hero('excel_r201', 1), create_hero('excel_r054', 2)
        board = self.fixture([(owner, Position(5, 5)), (enemy, Position(9, 5))], (owner, enemy))
        cast = self.skill(owner, 'ancient_orc_roar')
        field = self.roar(board, owner)
        roar_skill = owner.get_skill('ancient_orc_roar')
        turn_counters = [(field.remaining_owner_turns, roar_skill.cooldown_remaining)]
        for remaining, cooldown in ((2, 3), (1, 2)):
            self.advance(board, owner)
            self.assertIn(field, board.field_effects)
            current = (field.remaining_owner_turns, roar_skill.cooldown_remaining)
            self.assertEqual(current, (remaining, cooldown))
            turn_counters.append(current)
            with self.assertRaises(ActionError):
                board.perform_action(cast)
        self.advance(board, owner)
        self.assertNotIn(field, board.field_effects)
        self.assertEqual(roar_skill.cooldown_remaining, 1)
        with self.assertRaises(ActionError):
            board.perform_action(cast)
        self.advance(board, enemy)
        self.play(board, self.move(enemy, Position(8, 5)))
        self.assertEqual(enemy.position, Position(8, 5))
        self.advance(board, owner)
        self.assertEqual(roar_skill.cooldown_remaining, 0)
        new_field = self.roar(board, owner)
        self.assertIsNot(new_field, field)
        self.assertTrue(new_field.inside(board, enemy))
        atomic_json(Path('outcome.json'), dict(turn_counters=turn_counters, expired=True,
                                             entry_after_expiry=enemy.position.to_dict(), recast=True))

    def named_protection_is_locked_but_free_block_and_outside_protection_work(self):
        owner, defender = create_hero('excel_r201', 1), create_hero('excel_r174', 2)
        board = self.fixture([(owner, Position(5, 5)), (defender, Position(8, 5))], (owner, defender))
        owner.base_stats.attack, owner.base_stats.attack_range = 9, 4
        defender.current_hp = defender.max_health = 10
        defender.current_mana = 2
        grant = SynergyField({2: [dict(category='role', name='勇者', tier=2)]})
        board.add_field_effect(grant)
        grant.apply_initial(board)
        self.assertTrue(board.unit_can_use_block_counter(defender))
        field = self.roar(board, owner)
        self.advance(board, defender)
        self.assertTrue(field.locked(board, defender))
        self.advance(board, owner)
        board.perform_action(self.attack(owner, defender))
        chain = board.pending_chain
        self.assertIsNotNone(chain)
        choices = {option.action_code for option in chain.options_by_unit[defender.unit_id]}
        self.assertIn('block', choices)
        self.assertNotIn('protection', choices)
        self.play(board, dict(type='chain_react', unit_id=defender.unit_id, action_code='block'))
        self.assertEqual(defender.current_mana, 2)
        self.assertGreater(defender.current_hp, 0)
        self.advance(board, defender)
        self.play(board, self.move(defender, Position(9, 5)))
        self.assertFalse(field.locked(board, defender))
        self.advance(board, owner)
        self.assertIn(field, board.field_effects)
        board.perform_action(self.attack(owner, defender))
        chain = board.pending_chain
        self.assertIsNotNone(chain)
        outside = {option.action_code for option in chain.options_by_unit[defender.unit_id]}
        self.assertIn('protection', outside)
        hp = defender.current_hp
        self.play(board, dict(type='chain_react', unit_id=defender.unit_id, action_code='protection'))
        self.assertEqual((defender.current_mana, defender.current_hp, defender.total_shields()), (1, hp, 1))
        atomic_json(Path('outcome.json'), dict(inside=sorted(choices), outside=sorted(outside),
                                             outside_hp=hp, outside_mana=1, outside_shields=1))

    def conflicting_gale_loses_both_damage_and_displacement(self):
        outcomes = []
        for enabled in (False, True):
            owner, dragon, target = (create_hero('excel_r201', 1), create_hero('excel_r052', 1),
                                     create_hero('elite_soldier', 2))
            board = self.fixture([(owner, Position(7, 6)), (dragon, Position(12, 5)),
                                  (target, Position(11, 5))], (owner, dragon, target))
            board.blocked_cells.update((x, 5) for x in range(4))
            if enabled:
                self.roar(board, owner)
            self.advance(board, dragon)
            gale = dragon.get_skill('black_flame_gale')
            target.current_hp = target.max_health = 10
            chosen = next(pattern for pattern in gale.patterns(board, dragon) if target.position in pattern)
            logged_before = len(board.logs)
            self.play(board, self.skill(dragon, gale.code, cells=[cell.to_dict() for cell in chosen]))
            logs = board.logs[logged_before:]
            succeeded = (dragon.unit_id, gale.code) in board.successful_active_skill_history
            outcomes.append(dict(roar=enabled, hp=target.current_hp, landing=target.position.to_dict(),
                                 gale_use=gale.uses_this_turn, succeeded=succeeded, logs=logs))
        atomic_json(Path('outcome.json'), dict(branches=outcomes))
        self.assertEqual([(row['hp'], row['landing'], row['gale_use'], row['succeeded']) for row in outcomes], [
            (9, Position(8, 5).to_dict(), 1, True), (10, Position(11, 5).to_dict(), 1, False),
        ])
        self.assertTrue(any('远古怒吼' in log and '烈风' in log for log in outcomes[1]['logs']))

    def roar_cancels_gale_only_when_the_push_can_cross_the_boundary(self):
        branches = []
        for obstacle in ('shield', 'wall', 'magic_immunity'):
            owner, dragon, target, other = (create_hero(code, side) for code, side in (
                ('excel_r201', 1), ('excel_r052', 1), ('elite_soldier', 2), ('elite_soldier', 2),
            ))
            board = self.fixture([(owner, Position(7, 7)), (dragon, Position(12, 6)),
                                  (target, Position(11, 6)), (other, Position(10, 7))], (owner, dragon, target))
            other.cannot_move = True
            other.current_hp = other.max_health = target.current_hp = target.max_health = 10
            if obstacle == 'wall':
                board.blocked_cells.update((8, y) for y in range(board.height))
            elif obstacle == 'magic_immunity':
                target.magic_immunity = True
            self.roar(board, owner)
            self.advance(board, dragon)
            if obstacle == 'shield':
                target.shields = 1
            gale = dragon.get_skill('black_flame_gale')
            chosen = next(pattern for pattern in gale.patterns(board, dragon) if target.position in pattern)
            self.assertIn(other.position, chosen)
            action = self.skill(dragon, gale.code, cells=[cell.to_dict() for cell in chosen])
            before_rng = random.getstate(), board.chess_rng.getstate()
            score = gale.ai_payload_value(board, dragon, action)
            self.assertEqual((random.getstate(), board.chess_rng.getstate()), before_rng)
            self.play(board, action)
            success = (dragon.unit_id, gale.code) in board.successful_active_skill_history
            branches.append(dict(obstacle=obstacle, hp=target.current_hp, shields=target.total_shields(),
                                 second_hp=other.current_hp, success=success, candidate_score=score))
            self.assertEqual(board.chess_rng.getstate(), before_rng[1])
        atomic_json(Path('outcome.json'), dict(branches=branches))
        self.assertEqual([(b['hp'], b['shields'], b['second_hp'], b['success']) for b in branches], [
            (10, 1, 10, False), (9, 0, 9, True), (10, 0, 9, True),
        ])
        self.assertEqual([b['candidate_score'] > 0 for b in branches], [False, True, True])

    def conflicting_knockback_reaction_grants_no_shield(self):
        branches = []
        for enabled in (False, True):
            owner, defender, attacker = (create_hero(code, side) for code, side in (
                ('excel_r201', 1), ('excel_r052', 1), ('elite_soldier', 2),
            ))
            board = self.fixture([(owner, Position(5, 5)), (defender, Position(10, 5)),
                                  (attacker, Position(9, 5))], (owner, attacker, defender))
            if enabled:
                self.roar(board, owner)
            self.advance(board, attacker)
            attacker.base_stats.attack = 9
            defender.current_hp = defender.max_health = 10
            defender.current_mana = 1
            board.perform_action(self.attack(attacker, defender))
            self.assertEqual(board.pending_chain.current_unit_id(), defender.unit_id)
            before_logs = len(board.logs)
            self.play(board, dict(type='chain_react', unit_id=defender.unit_id, action_code='knockback'))
            branches.append(dict(roar=enabled, hp=defender.current_hp, mana=defender.current_mana,
                                 shields=defender.total_shields(), attacker=attacker.position.to_dict(),
                                 logs=board.logs[before_logs:]))
        atomic_json(Path('outcome.json'), dict(branches=branches))
        self.assertEqual([(b['mana'], b['attacker']['x']) for b in branches], [(0, 8), (0, 9)])
        self.assertEqual(branches[0]['hp'], 10)
        self.assertLess(branches[1]['hp'], 10)
        self.assertEqual(branches[1]['shields'], 0)
        self.assertTrue(any('远古怒吼' in log and '震开' in log for log in branches[1]['logs']))

    def native_flyer_cannot_cross_roar_between_two_legal_outside_cells(self):
        branches = []
        origin, through, endpoint = Position(9, 5), Position(8, 5), Position(9, 4)
        for active in (False, True):
            owner, flyer = create_hero('excel_r201', 1), create_hero('excel_r028', 2)
            board = self.fixture([(owner, Position(5, 5)), (flyer, origin)], (owner, flyer))
            board.special_terrain_cells.add((through.x, through.y))
            self.assertTrue(flyer.has_flying)
            if active:
                field = self.roar(board, owner)
                self.assertFalse(field.inside(board, flyer, origin))
                self.assertTrue(field.inside(board, flyer, through))
                self.assertFalse(field.inside(board, flyer, endpoint))
            self.advance(board, flyer)
            cross = self.move(flyer, through, endpoint)
            if active:
                with self.assertRaises(ActionError):
                    board.perform_action(cross)
                self.assertEqual((flyer.position, flyer.normal_move_steps_used,
                                  flyer.normal_move_actions_used), (origin, 0, 0))
                self.play(board, self.move(flyer, endpoint))
                self.assertEqual((flyer.position, flyer.normal_move_steps_used), (endpoint, 1))
            else:
                self.play(board, cross)
                self.assertEqual((flyer.position, flyer.normal_move_steps_used), (endpoint, 2))
            branches.append(dict(roar=active, native_flying=flyer.has_flying,
                                 crossing_allowed=not active, landing=flyer.position.to_dict(),
                                 used_steps=flyer.normal_move_steps_used))
        atomic_json(Path('outcome.json'), dict(origin=origin.to_dict(), interior=through.to_dict(),
                                             original_endpoint=endpoint.to_dict(), branches=branches))

    def temporarily_banished_source_opens_the_former_roar_zone_same_turn(self):
        owner, enemy = create_hero('excel_r201', 1), create_hero('elite_soldier', 2)
        source_cell, outside, inside = Position(5, 5), Position(9, 5), Position(8, 5)
        board = self.fixture([(owner, source_cell), (enemy, outside)], (owner, enemy))
        field = self.roar(board, owner)
        self.advance(board, enemy)
        self.assertIn(field, board.field_effects)
        self.assertTrue(field.inside(board, enemy, inside))
        turn = board.turn_number
        cast = self.move(enemy, inside)
        with self.assertRaises(ActionError):
            board.perform_action(cast)
        self.assertEqual((enemy.position, enemy.normal_move_actions_used), (outside, 0))

        board.banish_unit(owner, 2)
        self.assertIn(owner.unit_id, board.units)
        self.assertTrue(owner.alive and owner.banished)
        self.assertEqual((owner.banish_turns_remaining, owner.banish_return_position), (2, source_cell))
        self.assertIsNone(field.source(board))
        self.assertEqual(field.affected_cells(board), [])
        self.assertIn(field, board.field_effects)
        self.assertIs(board.current_turn_unit(), enemy)
        self.play(board, cast)
        self.assertEqual((enemy.position, enemy.normal_move_actions_used, board.turn_number),
                         (inside, 1, turn))
        self.assertTrue(owner.alive and owner.banished)
        atomic_json(Path('outcome.json'), dict(turn=turn, source_alive=owner.alive,
                                             source_banished=owner.banished, remaining=owner.banish_turns_remaining,
                                             same_turn=True, entry_before=outside.to_dict(),
                                             entry_while_absent=enemy.position.to_dict()))
