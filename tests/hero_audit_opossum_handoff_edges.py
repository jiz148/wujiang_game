"""R186 handoff expiry, native action windows, and unavailable recipients."""

from pathlib import Path

from hero_audit_opossum_handoff import OpossumHandoffAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OpossumHandoffEdges(OpossumHandoffAudit):
    def empty_handoff_finishes_without_occupying_a_blocked_body_square(self):
        actor, ship, enemy = (create_hero(code, side) for code, side in (
            ('excel_r186', 1), ('excel_r185', 1), ('bard', 2)))
        origin = core.Position(5, 5)
        pieces = [(actor, 5, 5), (ship, 11, 5), (enemy, 5, 6)]
        pieces += [(create_hero('elite_soldier', 2), 1 + i % 13, 12 + i // 13)
                   for i in range(30 - len(pieces))]
        board = self.make_board(pieces, (actor, enemy, ship))
        original_ship_cell = ship.position
        self.assertFalse(board.can_place_unit(ship, origin, ignore=actor, mover=ship))
        self.smile_now(board, actor, explode=False)
        self.settle(board)
        self.assertIsNone(board.pending_damage_choice)
        self.assertNotIn(actor.unit_id, board.units)
        self.assertEqual((ship.position, ship.has_status(self.boost), enemy.position, enemy.has_status(self.boost)),
                         (original_ship_cell, False, core.Position(5, 6), False))
        atomic_json(Path('outcome.json'), dict(landing=origin.to_dict(), ship=ship.position.to_dict(),
                                               enemy=enemy.position.to_dict(), handoff=False))

    def handoff_expires_after_the_receivers_turn_and_records_a_pre_slot_passive(self):
        actor, ally, attacker = (create_hero(code, side) for code, side in (
            ('excel_r186', 1), ('bard', 1), ('bard', 2)))
        pieces = [(actor, 5, 5), (ally, 12, 5), (attacker, 6, 5)]
        pieces += [(create_hero('elite_soldier', 2), 1 + i % 13, 12 + i // 13)
                   for i in range(30 - len(pieces))]
        board = self.make_board(pieces, (actor, attacker, ally))
        ally.current_mana, ally.current_hp, attacker.base_stats.attack, attacker.current_mana = 0, 0.5, 8, 0
        self.smile_now(board, actor, explode=False)
        prompt = self.open_smile_prompt(board)
        self.assertEqual((prompt['choice_context']['opossum_smile_step'], prompt['options']), ('handoff', [ally.unit_id]))
        self.save_board(board, actor, '还未轮到接位友军，真实前置敌将可普通攻击并有一次正常保护窗口')
        pass_handoff = self.choice(actor, ally.unit_id)
        self.play(board, pass_handoff)
        self.assertIs(board.current_turn_unit(), attacker)
        self.assertEqual((ally.position, ally.current_mana, ally.has_status(self.boost)), (core.Position(5, 5), 0, True))
        self.arrive(board, ally)
        self.assertTrue(ally.has_status(self.boost))
        self.play(board, dict(type='end_turn'))
        self.assertFalse(ally.has_status(self.boost))

        world = self.restore()
        recipient, enemy = (world.get_unit(unit.unit_id) for unit in (ally, attacker))
        self.play(world, pass_handoff)
        self.assertIs(world.current_turn_unit(), enemy)
        incoming = self.attack(enemy, recipient)
        world.perform_action(incoming)
        self.assertIsNotNone(world.pending_chain)
        options = world.reaction_snapshot_for(recipient)['actions']
        self.assertIn('protection', {option['action_code'] for option in options})
        guard = dict(type='chain_react', unit_id=recipient.unit_id, action_code='protection')
        self.play(world, guard)
        observed = dict(active_enemy=enemy.unit_id, recipient=recipient.unit_id, incoming=incoming,
                        response=guard, recipient_hp=recipient.current_hp, mana=recipient.current_mana,
                        free_status_consumed=not recipient.has_status(self.boost),
                        normal_protection_uses=recipient.get_skill('protection').uses_this_turn)
        atomic_json(Path('outcome.json'), dict(expired_on_unused_owner_end=True, before_owner_turn=observed))
        self.assertEqual((recipient.current_hp, recipient.current_mana, recipient.has_status(self.boost),
                          recipient.get_skill('protection').uses_this_turn), (0.5, 0, False, 0))

    def handoff_does_not_reset_real_paid_cooldown_or_ultimate_history(self):
        observations = {}
        for code, action_code, message, funding in (
            ('excel_r232', 'dragon_dance', '冷却', 1),
            ('excel_r173', 'sky_fire', '本场战斗使用次数已满', 0),
        ):
            with self.subTest(skill=action_code):
                actor, recipient, first, second, later = (create_hero(h, side) for h, side in (
                    ('excel_r186', 1), (code, 1), ('bard', 2), ('bard', 2), ('bard', 2)))
                pieces = [(actor, 5, 5), (recipient, 11, 5), (first, 3, 8), (second, 8, 8), (later, 10, 8)]
                pieces += [(create_hero('elite_soldier', 2), 1 + i % 13, 12 + i // 13)
                           for i in range(30 - len(pieces))]
                order = ((recipient, actor, later) if code == 'excel_r232'
                         else (recipient, first, second, actor, later))
                board = self.make_board(pieces, order)
                recipient.current_mana = funding
                payload = self.skill(recipient, action_code)
                self.play(board, payload)
                skill = recipient.get_skill(action_code)
                self.assertEqual((recipient.current_mana, skill.uses_this_battle), (0, 1))
                self.arrive(board, actor)
                self.assertFalse(board.unit_in_weather('烈日', recipient))
                self.smile_now(board, actor, explode=False)
                prompt = self.open_smile_prompt(board)
                self.assertEqual((prompt['choice_context']['opossum_smile_step'], prompt['options']),
                                 ('handoff', [recipient.unit_id]))
                self.play(board, self.choice(actor, recipient.unit_id))
                self.arrive(board, recipient)
                self.assertEqual((recipient.position, recipient.current_mana, recipient.has_status(self.boost)),
                                 (core.Position(5, 5), 0, True))
                with self.assertRaisesRegex(core.ActionError, message):
                    board.perform_action(payload)
                self.assertEqual((recipient.current_mana, skill.uses_this_battle, recipient.has_status(self.boost)),
                                 (0, 1, True))
                if code == 'excel_r232':
                    self.play(board, self.skill(recipient, 'earth_dragon_rage'))
                    self.assertEqual((recipient.current_mana, recipient.has_status(self.boost),
                                      recipient.get_skill('earth_dragon_rage').uses_this_turn), (0, True, 1))
                observations[action_code] = dict(mana=recipient.current_mana, battle_uses=skill.uses_this_battle,
                                                 cooldown=skill.cooldown_remaining, unconsumed=True)
        atomic_json(Path('outcome.json'), observations)
