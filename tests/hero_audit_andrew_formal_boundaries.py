"""R192 Roar's legal window and native cooperation on its own turn."""
from pathlib import Path
from random import Random

from hero_audit_andrew_cooperation import AndrewCooperationAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class AndrewFormalBoundaries(MirrorCommonAudit):
    def roar_rejects_outside_targets_fixed_areas_and_own_turn_casts(self):
        outcomes = {}
        for area in (False, True):
            owner, enemy, ally = (create_hero(code, side) for code, side in (
                ('excel_r192', 1), ('excel_r191', 2), ('elite_soldier', 1)))
            enemy_position, ally_position = ((8, 5), (7, 5)) if area else ((9, 5), (8, 5))
            board = self.make_board([(owner, 2, 5), (enemy, *enemy_position), (ally, *ally_position)],
                                    (enemy, owner, ally))
            owner.current_mana = ally.current_mana = 0
            ally.current_hp = ally.max_health = 2
            ally.shields = 0
            enemy.current_mana, enemy.base_stats.attack = 1.5, 8
            self.assertEqual(owner.position.distance_to(ally.position), 5 if area else 6)
            if area:
                payload = self.skill(enemy, 'pierce', cells=[dict(x=x, y=5) for x in (7, 6)])
            else:
                payload = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id)
            board.perform_action(payload)
            options = board.reaction_snapshot_for(owner)['actions']
            self.assertNotIn('gladiator_roar', [option['action_code'] for option in options])
            self.settle(board)
            self.assertEqual((ally.current_hp, owner.stat('defense')), (1, 5))
            outcomes[str(area)] = dict(incoming=payload, ally_hp=ally.current_hp, own_defense=owner.stat('defense'))
            self.advance(board, owner)
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(owner, 'gladiator_roar'))
            self.assertEqual(owner.get_skill('gladiator_roar').uses_this_turn, 0)
        atomic_json(Path('outcome.json'), outcomes)

    def own_turn_cooperation_refreshes_and_self_rotation_does_not_grant_it(self):
        owner, partner, enemy = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('excel_r192', 1), ('bard', 2)))
        board = self.make_board([(owner, 4, 4), (partner, 5, 4), (enemy, 11, 4)], (owner, enemy, partner))
        owner.current_mana = 3
        partner.current_hp = partner.max_health = 6
        partner.current_mana = 0
        # Both signed declarations happen while owner holds the active turn.
        outcomes = []
        for index, columns in enumerate(((5, 6), (4, 3)), 1):
            pierce = self.skill(owner, 'pierce', cells=[dict(x=x, y=4) for x in columns])
            board.perform_action(pierce)
            while board.pending_chain is not None and board.pending_damage_choice is None:
                board.perform_action({'type': 'chain_skip'})
            prompt = board.pending_damage_choice
            self.assertEqual((prompt['unit_id'], prompt['kind'], prompt['damage']), (partner.unit_id, 'rotation', 0.25))
            self.play(board, dict(type='damage_choice', unit_id=partner.unit_id, target_unit_id=owner.unit_id))
            expected = (6, 4, 3 - 1.5 * index, 1)
            self.assertEqual(AndrewCooperationAudit.stats(owner), expected)
            self.assertEqual(AndrewCooperationAudit.stats(partner), (5, 3, 0, 0))
            self.assertEqual(owner.position, core.Position(5 if index == 1 else 4, 4))
            outcomes.append(expected)
        self.advance(board, enemy)
        self.assertEqual(AndrewCooperationAudit.stats(owner)[:2], (6, 4))
        self.advance(board, owner)
        self.assertEqual(AndrewCooperationAudit.stats(owner)[:2], (6, 4))
        self.advance(board, enemy)
        self.assertEqual(AndrewCooperationAudit.stats(owner)[:2], (5, 3))
        atomic_json(Path('outcome.json'), dict(own_slot=outcomes, next_own_end=AndrewCooperationAudit.stats(owner)))

    def rotation_while_an_ordinary_magic_immune_ally_is_the_partner(self):
        outcomes = {}
        owner_start, ally_start = core.Position(4, 5), core.Position(8, 7)
        for label, owner_immune, ally_immune in (
            ('immune_ally', False, True), ('ordinary', False, False), ('immune_andrew', True, False),
        ):
            owner, enemy, ally = (create_hero(code, side) for code, side in (
                ('excel_r192', 1), ('bard', 2), ('elite_soldier', 1)))
            board = self.make_board([(owner, 4, 5), (enemy, 4, 4), (ally, 8, 7)], (enemy, owner, ally))
            owner.current_hp = owner.max_health = 3
            enemy.base_stats.attack = 8
            owner.current_mana = enemy.current_mana = ally.current_mana = 0
            for background in board.player_units(owner.player_id):
                if background is not owner and background is not ally:
                    background.magic_immunity = True
            owner.magic_immunity, ally.magic_immunity = owner_immune, ally_immune
            attack = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=owner.unit_id)
            board.perform_action(attack)
            while board.pending_chain is not None and board.pending_damage_choice is None:
                board.perform_action({'type': 'chain_skip'})
            prompt = board.pending_damage_choice
            outcomes[label] = dict(attack=attack, prompt=prompt, owner_immune=owner.magic_immunity,
                                   ally_immune=ally.magic_immunity)
            atomic_json(Path('outcome.json'), outcomes)
            if ally_immune:
                self.assertIsNone(prompt)
                self.assertEqual((owner.position, ally.position), (owner_start, ally_start))
            else:
                self.assertIsNotNone(prompt)
                self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['damage'], prompt['options']),
                                 ('rotation', owner.unit_id, 1, [ally.unit_id]))
                move = dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=ally.unit_id)
                self.play(board, move)
                outcomes[label]['action'] = move
                self.assertEqual((owner.position, ally.position), (ally_start, owner_start))
            outcomes[label].update(owner_hp=owner.current_hp, owner_cell=owner.position.to_dict(),
                                   ally_cell=ally.position.to_dict())
            atomic_json(Path('outcome.json'), outcomes)
            self.assertEqual(owner.current_hp, 2)
            self.assertEqual((owner.magic_immunity, ally.magic_immunity), (owner_immune, ally_immune))

    def immune_andrew_takes_no_skill_damage_and_cannot_rotate(self):
        owner, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('excel_r191', 2), ('elite_soldier', 1)))
        board = self.make_board([(owner, 4, 5), (enemy, 4, 4), (ally, 8, 7)], (enemy, owner, ally))
        owner.current_hp = owner.max_health = 3
        owner.magic_immunity = True
        enemy.current_mana, enemy.base_stats.attack = 1.5, 8
        skill = self.skill(enemy, 'pierce', cells=[dict(x=4, y=y) for y in (5, 6)])
        board.perform_action(skill)
        while board.pending_chain is not None and board.pending_damage_choice is None:
            board.perform_action({'type': 'chain_skip'})
        self.assertIsNone(board.pending_damage_choice)
        self.assertEqual((owner.current_hp, owner.position, enemy.current_mana), (3, core.Position(4, 5), 0))
        atomic_json(Path('outcome.json'), dict(attack=skill, owner_hp=owner.current_hp, rotation_prompt=False))

    def rotation_uses_the_nearest_legal_pair_and_never_undoes_a_hit(self):
        results = {}
        for closed in (False, True):
            owner, enemy, partner = (create_hero(code, side) for code, side in (
                ('excel_r192', 1), ('bard', 2), ('excel_r190', 1)))
            start, anchor = core.Position(4, 5), core.Position(8, 7)
            board = core.Battle(width=12, height=10)
            board.chess_rng = Random(self.audit_spec['seed'])
            board.fast_ai_simulation = True
            board.record_live_visual_events = False
            for unit, cell in ((owner, start), (enemy, core.Position(4, 4)), (partner, anchor)):
                board.add_unit(unit, cell)
            board.configure_turn_order([enemy.unit_id, owner.unit_id, partner.unit_id])
            board.start_battle()
            self.assertEqual((partner.footprint_width, partner.footprint_height), (2, 2))
            if closed:
                occupied = {(p.x, p.y) for unit in (owner, enemy, partner) for p in board.unit_cells(unit)}
                board.blocked_cells = {(x, y) for y in range(board.height) for x in range(board.width)} - occupied
            else:
                board.blocked_cells.add((5, 5))
            owner.current_mana = enemy.current_mana = 0
            owner.current_hp = owner.max_health = 3
            enemy.base_stats.attack = 8
            attack = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=owner.unit_id)
            board.perform_action(attack)
            while board.pending_chain is not None and board.pending_damage_choice is None:
                board.perform_action({'type': 'chain_skip'})
            prompt = board.pending_damage_choice
            if closed:
                self.assertIsNone(prompt)
                self.assertEqual((owner.position, partner.position), (start, anchor))
            else:
                self.assertEqual((prompt['kind'], prompt['options']), ('rotation', [partner.unit_id]))
                self.play(board, dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=partner.unit_id))
                self.assertEqual((owner.position, partner.position), (anchor, core.Position(3, 5)))
                self.assertTrue(board.can_place_unit(partner, partner.position, ignore=partner, mover=partner))
            self.assertEqual(owner.current_hp, 2)
            results[str(closed)] = dict(attack=attack, andrew_hp=owner.current_hp,
                                        andrew=owner.position.to_dict(), partner=partner.position.to_dict())
        atomic_json(Path('outcome.json'), results)

    def hostile_exchange_and_own_move_do_not_give_cooperation(self):
        owner, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('excel_r304', 2), ('elite_soldier', 1)))
        board = self.make_board([(owner, 4, 4), (enemy, 7, 4), (ally, 5, 7)], (enemy, owner, ally))
        owner.current_mana = 1
        exchange = self.skill(enemy, 'exchange', target_unit_id=owner.unit_id)
        self.play(board, exchange)
        self.assertEqual((enemy.position, owner.position), (core.Position(4, 4), core.Position(7, 4)))
        self.assertEqual(AndrewCooperationAudit.stats(owner), (5, 3, 1, 0))
        self.advance(board, owner)
        before_move = AndrewCooperationAudit.stats(owner)
        walk = dict(type='move', unit_id=owner.unit_id, x=7, y=5)
        self.play(board, walk)
        self.assertEqual((owner.position, AndrewCooperationAudit.stats(owner)), (core.Position(7, 5), before_move))
        atomic_json(Path('outcome.json'), dict(exchange=exchange, walk=walk, after_walk=before_move))

    def save_neutral_active_board_with_legal_movement_and_both_active_skills(self):
        owner, first, second, danger = (create_hero(code, side) for code, side in (
            ('excel_r192', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.make_board([(owner, 4, 5), (first, 7, 5), (second, 8, 5), (danger, 4, 7)],
                                (owner, first, second, danger))
        owner.current_mana = 3
        first.current_hp = second.current_hp = 0.25
        self.assertIs(board.current_turn_unit(), owner)
        self.assertIsNone(board.pending_damage_choice)
        self.assertIsNone(board.pending_chain)
        self.assertIn(core.Position(6, 5), board.reachable_positions(owner, max_distance=owner.normal_move_distance()))
        self.assertTrue(owner.get_skill('harden').can_use(board, owner)[0])
        self.assertEqual(owner.current_mana, 3)
        self.save_board(board, owner, '30单位且无处理中的连锁。安德鲁可正常移动追击两名伤敌，持有穿刺和变硬资源。')
