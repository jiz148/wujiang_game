"""R174 burrowing, reveal, and actual standard-AI choices."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.millennium_scorpion import ScorpionDigStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ScorpionDigAudit(MirrorCommonAudit):
    @staticmethod
    def standard(board):
        return ai.choose_turn_bundle_action(
            board, list(board.current_turn_bundle_units()), 'standard',
        )[0]

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    def exposed_after_moving(self, *, local_sandstorm=False):
        actor = create_hero('excel_r174', 1)
        enemy = create_hero('bard', 2)
        pieces = [(actor, 5, 6), (enemy, 8, 5)]
        if local_sandstorm:
            pieces.append((create_hero('rock_god', 1), 13, 2))
        board = self.make_board(pieces, (actor, enemy))
        actor.current_hp, actor.current_mana = 0.25, 0.5
        enemy.base_stats.attack = 9
        self.play(board, self.move(actor, 5, 5))
        self.assertEqual((actor.position, actor.normal_move_actions_used),
                         (core.Position(5, 5), 1))
        return board, actor, enemy

    def standard_digs_then_keeps_stealth_from_the_same_board(self):
        board, actor, enemy = self.exposed_after_moving()
        control = self.skill(actor, 'scorpion_dig')
        self.save_board(board, actor, '普通移动已经用完，敌方近处已有致命普攻，挖地能躲过直点')

        skipped = self.restore()
        target, attacker = (skipped.get_unit(unit.unit_id) for unit in (actor, enemy))
        self.advance(skipped, attacker)
        self.play(skipped, self.attack(attacker, target))
        self.assertNotIn(actor.unit_id, skipped.units)

        self.play(board, control)
        self.assertEqual((actor.current_mana, actor.stat('speed'), actor.normal_move_distance()), (0, 5, 5))
        self.assertIsInstance(actor.get_status('隐身'), ScorpionDigStatus)
        self.advance(board, enemy)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.attack(enemy, actor))
        self.assertEqual(actor.current_hp, 0.25)

        restored = self.restore()
        owner, attacker = (restored.get_unit(unit.unit_id) for unit in (actor, enemy))
        chosen = self.standard(restored)
        atomic_json(Path('outcome.json'), dict(manual=control, standard=chosen, no_dig_defeated=True))
        self.assertEqual(chosen.get('skill_code'), 'scorpion_dig')
        self.play(restored, chosen)
        keep = self.standard(restored)
        self.assertEqual(keep.get('type'), 'end_turn')
        self.play(restored, keep)
        self.assertIs(restored.current_turn_unit(), attacker)
        with self.assertRaises(core.ActionError):
            restored.perform_action(self.attack(attacker, owner))
        self.advance(restored, owner)
        self.play(restored, self.move(owner, 0, 5))
        self.assertEqual((owner.position, owner.current_hp, owner.current_mana, owner.stat('speed')),
                         (core.Position(0, 5), 0.25, 0, 5))
        self.assertIsInstance(owner.get_status('隐身'), ScorpionDigStatus)
        atomic_json(Path('outcome.json'), dict(manual=control, standard=chosen, keep=keep,
                    no_dig_defeated=True, actual_move=owner.position.to_dict(), hp=owner.current_hp,
                    mundane_range=3, dug_range=owner.normal_move_distance()))

    def persists_then_free_cancel_and_formal_actions_remove_only_dig(self):
        actor, enemy = create_hero('excel_r174', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 6, 5)], (actor, enemy))
        actor.add_status(StatModifierStatus('独立速度见证', speed_delta=1), source=actor)
        enemy.max_health = enemy.current_hp = 4
        dig = self.skill(actor, 'scorpion_dig')
        actor.current_mana = 0.25
        with self.assertRaises(core.ActionError):
            board.perform_action(dig)
        self.assertEqual((actor.current_mana, actor.stat('speed'), actor.is_stealthed()), (0.25, 4, False))

        actor.current_mana = 0.5
        self.play(board, dig)
        self.assertEqual((actor.current_mana, actor.stat('speed')), (0, 6))
        for _ in range(4):
            self.advance(board, actor)
            self.assertEqual((actor.is_stealthed(), actor.stat('speed'), actor.current_mana), (True, 6, 0))
        switch = next(entry for entry in board.action_snapshot_for(actor)['actions']
                      if entry['code'] == 'scorpion_dig')
        self.assertEqual((switch['available'], switch['mana_cost']), (True, 0))
        self.play(board, dig)
        self.assertEqual((actor.is_stealthed(), actor.stat('speed'), actor.current_mana), (False, 4, 0))
        self.assertTrue(actor.has_status('独立速度见证'))

        actor.current_mana = 0.5
        self.play(board, dig)
        before = enemy.current_hp
        self.play(board, self.attack(actor, enemy))
        self.assertLess(enemy.current_hp, before)
        self.assertEqual((actor.is_stealthed(), actor.stat('speed')), (False, 4))
        actor.current_mana = 1.5
        self.play(board, dig)
        self.play(board, self.skill(actor, 'harden'))
        self.assertTrue(actor.has_status('变硬'))
        self.assertTrue(actor.has_status('独立速度见证'))
        self.assertEqual((actor.is_stealthed(), actor.stat('speed'), actor.stat('defense'), actor.current_mana),
                         (False, 4, 5, 0))
        atomic_json(Path('outcome.json'), dict(persisted_own_turns=4, cancellation_cost=switch['mana_cost'],
                    attack_hp=enemy.current_hp, after_harden={'speed': 4, 'defense': 5, 'mana': 0}))

    def dig_allows_area_damage_and_breaks_on_a_real_reaction(self):
        actor, enemy = create_hero('excel_r174', 1), create_hero('n', 2)
        board = self.make_board([(actor, 4, 3), (enemy, 2, 3)], (actor, enemy))
        actor.current_hp = actor.max_health = 4
        actor.current_mana = 1.5
        enemy.base_stats.attack = 9
        self.play(board, self.skill(actor, 'scorpion_dig'))
        self.advance(board, enemy)
        field_hit = self.skill(enemy, 'pierce', cells=[dict(x=3, y=3), dict(x=4, y=3)])
        board.perform_action(field_hit)
        self.assertIn(actor.unit_id, board.pending_chain.queued_action.target_unit_ids)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertIn('protection', {r['action_code'] for r in board.reaction_snapshot_for(actor)['actions']})
        self.save_board(board, actor, '挖地中实际接到点地穿刺，仍可主动进行保护连锁')

        unguarded = self.restore()
        uncovered = unguarded.get_unit(actor.unit_id)
        self.settle(unguarded)
        self.assertEqual((uncovered.current_hp, uncovered.is_stealthed(), uncovered.stat('speed')),
                         (3, True, 5))
        self.play(board, dict(type='chain_react', unit_id=actor.unit_id, action_code='protection'))
        self.assertEqual((actor.current_hp, actor.current_mana, actor.is_stealthed(), actor.stat('speed')),
                         (4, 0, False, 3))
        atomic_json(Path('outcome.json'), dict(incoming=field_hit, skipped_hp=uncovered.current_hp,
                    protected_hp=actor.current_hp, protection_revealed=True))

    def local_sandstorm_breaks_on_entry_and_cannot_veto_uncovered_ai_dig(self):
        board, actor, enemy = self.exposed_after_moving(local_sandstorm=True)
        control = self.skill(actor, 'scorpion_dig')
        self.assertTrue(board.has_weather('沙尘'))
        self.assertFalse(board.unit_in_weather('沙尘', actor))
        self.save_board(board, actor, '真实岩神的局部沙尘在远方，眼前威胁可用挖地避开')
        self.play(board, control)
        self.assertEqual((actor.is_stealthed(), actor.stat('speed'), actor.current_mana), (True, 5, 0))

        restored = self.restore()
        owner, attacker = (restored.get_unit(unit.unit_id) for unit in (actor, enemy))
        chosen = self.standard(restored)
        atomic_json(Path('outcome.json'), dict(manual=control, standard=chosen,
                    actor_in_sand_at_cast=False, manual_hidden=True))
        self.assertEqual(chosen.get('skill_code'), 'scorpion_dig')
        self.play(restored, chosen)
        self.assertTrue(owner.is_stealthed())
        self.advance(restored, attacker)
        self.advance(restored, owner)
        self.play(restored, self.move(owner, 9, 6))
        self.assertTrue(restored.unit_in_weather('沙尘', owner))
        self.assertEqual((owner.position, owner.is_stealthed(), owner.stat('speed')),
                         (core.Position(9, 6), False, 3))
        owner.current_mana = 0.5
        with self.assertRaises(core.ActionError):
            restored.perform_action(control)
        self.assertEqual((owner.current_mana, owner.is_stealthed()), (0.5, False))
        atomic_json(Path('outcome.json'), dict(manual=control, standard=chosen, actor_in_sand_at_cast=False,
                    final=owner.position.to_dict(), revealed_in_sand=True, retained_mana=owner.current_mana))
