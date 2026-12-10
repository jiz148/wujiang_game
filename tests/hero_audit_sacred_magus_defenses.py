"""R169's two distinct paid defensive responses on formal chain windows."""

from pathlib import Path

from hero_audit_mind_shield import MindShieldAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SacredMagusDefenses(MirrorCommonAudit):
    shield_option = MindShieldAudit.shield_option
    shield = staticmethod(MindShieldAudit.shield)

    @staticmethod
    def reaction(battle, actor, code):
        return next((option for option in battle.reaction_snapshot_for(actor)['actions']
                     if option['action_code'] == code), None)

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def magic_shield_saves_the_exposed_ally(self):
        actor, ally, enemy = [create_hero(code, side) for code, side in (
            ('excel_r169', 1), ('bard', 1), ('excel_r102', 2))]
        battle = self.make_board([(actor, 5, 5), (ally, 7, 7), (enemy, 7, 6)], (enemy, actor, ally))
        actor.current_mana = 2
        ally.current_hp, ally.current_mana = 0.25, 0
        enemy.base_stats.attack = 8
        incoming = self.attack(enemy, ally)
        battle.perform_action(incoming)
        option = self.shield_option(battle, actor)
        self.assertEqual((actor.get_skill('magic_shield').chain_speed, option['preview']['target_unit_ids']),
                         (2, [ally.unit_id]))
        self.assertIsNone(self.reaction(battle, actor, 'astrasa_mage_wall'))
        self.save_board(battle, actor, '敌将致命普攻威胁斜线上友军，只能用魔盾保护')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(ally.unit_id, skipped.units)

        outcomes = {}
        for mode in ('manual', 'standard'):
            trial = self.restore()
            source, friend = trial.get_unit(actor.unit_id), trial.get_unit(ally.unit_id)
            action = self.shield(source, friend) if mode == 'manual' else ai.choose_chain_reaction(
                trial, source, trial.reaction_snapshot_for(source)['actions'], 'standard')
            self.assertIsNotNone(action)
            self.assertEqual((action['action_code'], trial.payload_target_unit_ids(action)),
                             ('magic_shield', [ally.unit_id]))
            self.play(trial, action)
            self.assertEqual((friend.current_hp, source.current_mana, friend.temporary_shields), (0.25, 1, 0))
            self.assertFalse(friend.magic_immunity)
            outcomes[mode] = dict(action=action, saved_hp=friend.current_hp, mana=source.current_mana)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, **outcomes))

    def magic_shield_targets_and_piercing_window(self):
        results = []
        # The source is at (5,5) with range four on all straight lines.
        for cell, allowed, piercing in [((5, 5), True, False), ((7, 6), False, False),
                                         ((10, 5), False, False), ((7, 5), True, True)]:
            with self.subTest(cell=cell, allowed=allowed, piercing=piercing):
                actor = create_hero('excel_r169', 1)
                target = actor if cell == (5, 5) else create_hero('bard', 1)
                enemy = create_hero('excel_r151' if piercing else 'elite_soldier', 2)
                pieces = [(actor, 5, 5), (enemy, cell[0], cell[1] - 1)]
                if target is not actor:
                    pieces.append((target, *cell))
                board = self.make_board(pieces, (enemy, actor))
                actor.current_mana = 1
                target.current_hp = target.max_health = 3
                if target is not actor:
                    target.current_mana = 0
                enemy.base_stats.attack = 8
                if piercing:
                    target.shields = 1
                    incoming = self.skill(enemy, 'red_spear', target_unit_id=target.unit_id)
                else:
                    incoming = self.attack(enemy, target)
                board.perform_action(incoming)
                available = self.reaction(board, actor, 'magic_shield')
                self.assertEqual(available is not None, allowed)
                if available:
                    self.assertEqual(self.shield_option(board, actor)['preview']['target_unit_ids'], [target.unit_id])
                    if piercing:
                        self.assertEqual(target.shields, 1)
                        self.assertTrue(board.pending_chain.queued_action.payload['ignore_shield'])
                    self.play(board, self.shield(actor, target))
                    self.assertEqual((actor.current_mana, target.temporary_shields, target.magic_immunity), (0, 0, False))
                    if not piercing:
                        self.assertEqual(target.current_hp, 3)
                else:
                    self.settle(board)
                    self.assertLess(target.current_hp, 3)
                    self.assertEqual(actor.current_mana, 1)
                results.append(dict(position=cell, offered=available is not None, health=target.current_hp,
                                    shields=target.total_shields(), mana=actor.current_mana))
        atomic_json(Path('outcome.json'), dict(cases=results))

    def standard_prefers_mage_wall_to_shields_against_piercing(self):
        actor, enemy = create_hero('excel_r169', 1), create_hero('excel_r169', 2)
        battle = self.make_board([(actor, 7, 5), (enemy, 5, 5)], (enemy, actor))
        actor.current_hp, actor.current_mana, actor.shields = 0.25, 3, 1
        incoming = self.skill(enemy, 'dimension_burst', cells=[dict(x=x, y=y)
                              for x in (7, 8, 9) for y in (4, 5, 6)])
        battle.perform_action(incoming)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.assertTrue(battle.pending_chain.queued_action.payload['ignore_shield'])
        for code in ('magic_shield', 'astrasa_mage_wall'):
            self.assertIsNotNone(self.reaction(battle, actor, code))
        self.save_board(battle, actor, '真实3×3破魔威胁残血本体，普通盾与魔法使之墙同时可选')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)
        ordinary = self.restore()
        self.play(ordinary, self.shield(ordinary.get_unit(actor.unit_id), ordinary.get_unit(actor.unit_id)))
        self.assertNotIn(actor.unit_id, ordinary.units)

        outcomes = {}
        for mode in ('manual', 'standard'):
            trial = self.restore()
            source = trial.get_unit(actor.unit_id)
            action = dict(type='chain_react', unit_id=source.unit_id, action_code='astrasa_mage_wall')
            if mode == 'standard':
                action = ai.choose_chain_reaction(trial, source, trial.reaction_snapshot_for(source)['actions'], 'standard')
            self.assertIsNotNone(action)
            self.assertEqual(action['action_code'], 'astrasa_mage_wall')
            self.play(trial, action)
            wall = source.get_skill('astrasa_mage_wall')
            self.assertEqual((source.current_hp, source.current_mana, source.shields, wall.uses_this_turn), (0.25, 2, 1, 1))
            self.assertFalse(source.has_status('魔法使之墙'))
            self.assertFalse(wall.can_use(trial, source)[0])
            outcomes[mode] = dict(action=action, saved_hp=source.current_hp, mana=source.current_mana)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, **outcomes))

    def mage_wall_distinguishes_mounted_rider_from_beast(self):
        results = {}
        for direct in (False, True):
            with self.subTest(direct_rider=direct):
                actor = create_hero('excel_r169', 1)
                enemy = create_hero('excel_r168' if direct else 'elite_soldier', 2)
                board = self.make_board([(actor, 5, 5), (enemy, 8, 5)], (actor, enemy))
                self.play(board, self.skill(actor, 'magic_beast', x=6, y=5))
                beast = next(unit for unit in board.all_units() if unit.summoner_id == actor.unit_id)
                self.play(board, dict(type='move', unit_id=actor.unit_id, x=6, y=5))
                self.assertIs(board.mounted_unit_for(actor), beast)
                self.play(board, {'type': 'end_turn'})
                actor.current_mana = 3
                actor_hp, beast_hp = actor.current_hp, beast.current_hp
                declared = self.attack(enemy, actor if direct else beast)
                board.perform_action(declared)
                available = self.reaction(board, actor, 'astrasa_mage_wall')
                self.assertEqual(available is not None, direct)
                if direct:
                    self.assertEqual(board.pending_chain.queued_action.target_unit_ids, [actor.unit_id])
                    self.play(board, dict(type='chain_react', unit_id=actor.unit_id, action_code='astrasa_mage_wall'))
                    self.assertEqual((actor.current_hp, beast.current_hp, actor.current_mana), (actor_hp, beast_hp, 2))
                else:
                    self.settle(board)
                    self.assertEqual((actor.current_hp, actor.current_mana), (actor_hp, 3))
                    self.assertLess(beast.current_hp, beast_hp)
                results[str(direct)] = dict(attack=declared, rider_hp=actor.current_hp, beast_hp=beast.current_hp,
                                            mana=actor.current_mana)
        atomic_json(Path('outcome.json'), results)
