"""R157 序曲、木星的正式对照与连锁边界。"""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.battle_dance_lev import BattleDanceField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LevSpecialAudit(GreatGodChoices):
    @staticmethod
    def rectangle(left, top, size):
        return {core.Position(x, y) for x in range(left, left + size)
                for y in range(top, top + size)}

    def use_dance(self, battle, actor, left, top):
        skill = actor.get_skill('battle_dance')
        cells = self.rectangle(left, top, 6)
        pattern = next(pattern for pattern in skill.patterns(battle, actor) if set(pattern) == cells)
        self.apply(battle, dict(type='skill', unit_id=actor.unit_id, skill_code=skill.code,
                                cells=[cell.to_dict() for cell in pattern]))
        field = battle.field_effects[-1]
        self.assertIsInstance(field, BattleDanceField)
        self.assertEqual((field.source_id, field.cells, field.owner_turns_left),
                         (actor.unit_id, cells, 3))
        return field

    def apply(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    @staticmethod
    def move(unit, cell):
        return dict(type='move', unit_id=unit.unit_id, **cell.to_dict())

    def prelude_opening_choice(self):
        lev = create_hero('excel_r157', 1)
        first, second, third = (create_hero('elite_soldier', 2) for _ in range(3))
        enemies = (first, second, third)
        battle = self.make_board([(lev, 4, 6), (first, 3, 5), (second, 3, 7), (third, 2, 8)],
                                 (lev, first))
        for enemy in enemies:
            enemy.max_health = enemy.current_hp = 20
        lev.current_mana = 1
        field = self.use_dance(battle, lev, 4, 5)
        self.assertEqual(lev.current_mana, 0)
        self.assertTrue(all(not field.contains(battle, enemy) for enemy in enemies))
        self.apply(battle, dict(type='attack', unit_id=lev.unit_id, target_unit_id=first.unit_id))
        self.assertEqual((lev.attacks_used, lev.attack_actions_per_turn()), (1, 1))
        self.assertEqual(first.current_hp, 19)
        control = dict(type='skill', unit_id=lev.unit_id, skill_code='prelude',
                       option_code=field.component_id)

        def play(board, action):
            actor = board.get_unit(lev.unit_id)
            targets = [board.get_unit(enemy.unit_id) for enemy in enemies]
            selected = next(item for item in board.field_effects if item.component_id == field.component_id)
            skill = actor.get_skill('prelude')
            self.apply(board, action)
            self.assertEqual((selected.cells, selected.owner_turns_left), (self.rectangle(2, 3, 10), 5))
            self.assertEqual((actor.attacks_used, actor.attack_actions_per_turn()), (1, 3))
            self.assertEqual([unit.current_hp for unit in targets], [19, 20, 20])
            self.assertEqual((actor.current_mana, skill.cooldown_remaining, skill.uses_this_battle), (0, 2, 1))
            with self.assertRaisesRegex(core.ActionError, '冷却'):
                board.perform_action(control)
            for target in targets[1:]:
                self.apply(board, dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id))
            self.assertEqual([unit.current_hp for unit in targets], [19, 19, 19])
            self.assertEqual(actor.attacks_used, 3)
            with self.assertRaises(core.ActionError):
                board.perform_action(dict(type='attack', unit_id=actor.unit_id, target_unit_id=targets[0].unit_id))
            self.apply(board, self.move(actor, core.Position(1, 6)))
            self.assertFalse(selected.contains(board, actor))
            self.assertEqual((actor.attacks_used, actor.attack_actions_per_turn()), (3, 1))

            self.advance(board, actor)
            self.assertEqual((selected.owner_turns_left, skill.cooldown_remaining, actor.attacks_used), (4, 1, 0))
            self.apply(board, self.move(actor, core.Position(2, 6)))
            self.assertTrue(selected.contains(board, actor))
            self.assertEqual(actor.attack_actions_per_turn(), 1)
            with self.assertRaisesRegex(core.ActionError, '冷却'):
                board.perform_action(control)
            self.advance(board, actor)
            self.assertEqual((selected.owner_turns_left, skill.cooldown_remaining), (3, 0))
            self.assertTrue(skill.can_use(board, actor, control)[0])
            return dict(first_cast=[100, 5], hp_after_attacks=[unit.current_hp for unit in targets],
                        used_on_departure=3, allowance_on_departure=1, next_own_cooldowns=[1, 0])

        self.compare(battle, lev, '已普攻一次，三名可攻击敌人均在原舞曲外；序曲扩区并开放余下两次普攻', control, play)

    def jupiter_shared_area_choice(self):
        lev = create_hero('excel_r157', 1)
        ally = create_hero('elite_soldier', 1)
        survivor, defeated, shielded, outsider = (create_hero('elite_soldier', 2) for _ in range(4))
        board_pieces = [(lev, 5, 6), (ally, 5, 5), (survivor, 4, 7), (defeated, 7, 6),
                        (shielded, 8, 7), (outsider, 3, 7)]
        battle = self.make_board(board_pieces, (lev, survivor))
        for unit in (ally, survivor, defeated, shielded, outsider):
            unit.max_health = unit.current_hp = 20
        survivor.base_stats.defense = 12
        defeated.current_hp = 5
        shielded.shields = 1
        lev.current_mana = 1
        field = self.use_dance(battle, lev, 4, 5)
        control = dict(type='skill', unit_id=lev.unit_id, skill_code='jupiter')

        def play(board, action):
            actor = board.get_unit(lev.unit_id)
            walker = board.get_unit(survivor.unit_id)
            shield = board.get_unit(shielded.unit_id)
            skill = actor.get_skill('jupiter')
            field_now = next(item for item in board.field_effects if item.component_id == field.component_id)
            self.apply(board, action)
            self.assertNotIn(defeated.unit_id, board.units)
            self.assertEqual((walker.current_hp, walker.stat('defense')), (14, 12))
            self.assertIs(walker.get_status('木星禁离').field, field_now)
            self.assertEqual((shield.current_hp, shield.total_shields()), (20, 0))
            for unit_id in (ally.unit_id, outsider.unit_id, shielded.unit_id):
                untouched = board.get_unit(unit_id)
                self.assertEqual(untouched.current_hp, 20)
                self.assertFalse(untouched.has_status('木星禁离'))
            self.assertEqual((actor.current_mana, skill.cooldown_remaining, skill.uses_this_battle), (0, 2, 1))
            with self.assertRaisesRegex(core.ActionError, '冷却'):
                board.perform_action(control)

            self.advance(board, walker)
            interior, exterior = core.Position(4, 8), core.Position(3, 8)
            reachable = board.reachable_positions(walker, max_distance=2)
            self.assertIn(interior, reachable)
            self.assertNotIn(exterior, reachable)
            with self.assertRaises(core.ActionError):
                board.perform_action(self.move(walker, exterior))
            self.assertEqual(walker.position, core.Position(4, 7))
            self.apply(board, self.move(walker, interior))
            self.assertTrue(walker.has_status('木星禁离'))
            self.advance(board, actor)
            self.assertFalse(walker.has_status('木星禁离'))
            self.assertEqual(skill.cooldown_remaining, 1)
            with self.assertRaisesRegex(core.ActionError, '冷却'):
                board.perform_action(control)
            self.advance(board, walker)
            self.apply(board, self.move(walker, exterior))
            self.assertEqual(walker.position, exterior)
            self.advance(board, actor)
            self.assertEqual(skill.cooldown_remaining, 0)
            self.assertTrue(skill.can_use(board, actor, control)[0])
            return dict(walker_hp=walker.current_hp, eliminated=defeated.unit_id, shield_remaining=0,
                        outside_hp=20, ally_hp=20, freed_at=walker.position.to_dict(), next_own_cooldowns=[1, 0])

        self.compare(battle, lev, '两名无盾敌军与列夫同场，一名可击破；同场另有盾敌和友军，场外有敌军', control, play)

    def jupiter_overlapping_field_boundary(self):
        lev = create_hero('excel_r157', 1)
        enemy = create_hero('elite_soldier', 2)
        battle = self.make_board([(lev, 7, 6), (enemy, 9, 7)], (lev, enemy))
        enemy.max_health = enemy.current_hp = 20
        lev.current_mana = 2
        first = self.use_dance(battle, lev, 4, 5)
        second = self.use_dance(battle, lev, 6, 5)
        self.assertTrue(all(field.contains(battle, unit) for field in (first, second) for unit in (lev, enemy)))
        destination = core.Position(10, 7)
        self.assertNotIn(destination, first.cells)
        self.assertIn(destination, second.cells)
        self.assertIn(destination, battle.reachable_positions(enemy, max_distance=2))
        self.apply(battle, dict(type='skill', unit_id=lev.unit_id, skill_code='jupiter'))
        self.assertEqual(enemy.current_hp, 14)
        self.advance(battle, enemy)
        status = enemy.get_status('木星禁离')
        self.assertIsNotNone(status)
        record = dict(first_field=first.component_id, second_field=second.component_id,
                      bound_field=status.field.component_id, destination=destination.to_dict(),
                      reachable=destination in battle.reachable_positions(enemy, max_distance=2))
        try:
            self.apply(battle, self.move(enemy, destination))
        except core.ActionError as error:
            record['denial'] = str(error)
        record['actual_position'] = enemy.position.to_dict()
        atomic_json(Path('outcome.json'), record)
        self.assertIs(status.field, first)
        self.assertFalse(record['reachable'])
        self.assertEqual(enemy.position, core.Position(9, 7))

    def jupiter_chain_entrant_is_not_a_recipient(self):
        lev = create_hero('excel_r157', 1)
        defender = create_hero('elite_soldier', 2)
        hisoka = create_hero('excel_r156', 2)
        battle = self.make_board([(lev, 7, 6), (defender, 8, 7), (hisoka, 10, 7)], (lev, hisoka, defender))
        for enemy in (defender, hisoka):
            enemy.max_health = enemy.current_hp = 20
        field = self.use_dance(battle, lev, 4, 5)
        destination = core.Position(9, 7)
        self.assertFalse(field.contains(battle, hisoka))
        self.assertIn(destination, field.cells)
        battle.perform_action(dict(type='skill', unit_id=lev.unit_id, skill_code='jupiter'))
        pending = battle.pending_chain
        self.assertIsNotNone(pending)
        declared = list(pending.queued_action.target_unit_ids)
        self.assertIn(defender.unit_id, declared)
        self.assertNotIn(hisoka.unit_id, declared)
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != hisoka.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.apply(battle, dict(type='chain_react', unit_id=hisoka.unit_id,
                                action_code='hisoka_reactive_move', **destination.to_dict()))
        record = dict(declared=declared, entrant=hisoka.unit_id, entrant_position=hisoka.position.to_dict(),
                      entrant_hp=hisoka.current_hp, entrant_bound=hisoka.has_status('木星禁离'),
                      declared_hp=defender.current_hp, declared_bound=defender.has_status('木星禁离'))
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(hisoka.position, destination)
        self.assertEqual(defender.current_hp, 14)
        self.assertTrue(record['declared_bound'])
        self.assertEqual(hisoka.current_hp, 20)
        self.assertFalse(record['entrant_bound'])
