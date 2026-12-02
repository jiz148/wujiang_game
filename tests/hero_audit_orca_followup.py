"""Additional R185 coverage for real missile entrants and strategic restraints."""

from pathlib import Path

from hero_audit_orca_missile import OrcaMissileAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OrcaFollowupAudit(OrcaMissileAudit):
    def missiles_damage_the_real_entrant_in_both_original_grid_segments(self):
        ship, original, mercury, witness = (create_hero(code, side) for code, side in (
            ('excel_r185', 1), ('bard', 2), ('excel_r281', 2), ('excel_r293', 2)))
        board = self.make_board([(ship, 2, 2), (original, 8, 3), (mercury, 9, 4), (witness, 8, 2)],
                                (ship, original, mercury, witness))
        craft = self.summon_mk2(board, ship, 4, 3)
        self.play(board, self.skill(ship, self.upgrade_code, target_unit_id=craft.unit_id))
        self.assertEqual((craft.current_mana, craft.max_mana()), (0, 5))
        self.advance(board, ship)
        for victim in (original, mercury, witness):
            victim.max_health = victim.current_hp = 4
            victim.base_stats.defense, victim.current_mana, victim.shields = 3, 0, 0
        witness.current_mana = 1
        shot = self.missile_action(craft)
        declared = board.build_queued_action(shot)
        self.assertCountEqual(declared.target_unit_ids, [original.unit_id, witness.unit_id])
        self.assertNotIn(mercury.position, declared.target_cells)
        board.perform_action(shot)
        for _ in range(24):
            window = board.pending_chain
            self.assertIsNotNone(window)
            queued = window.queued_action
            if (queued.payload.get('effect_code') == self.missile
                    and queued.payload.get('segment_index') == 0
                    and window.current_unit_id() == mercury.unit_id):
                self.assertCountEqual(queued.target_unit_ids, [original.unit_id, witness.unit_id])
                self.assertIn('mercury_defense', {row['action_code'] for row in
                                                 board.reaction_snapshot_for(mercury)['actions']})
                break
            board.perform_action(dict(type='chain_skip'))
        else:
            self.fail('找不到第一发中的防御水银')
        board.perform_action(dict(type='chain_react', unit_id=mercury.unit_id, action_code='mercury_defense'))
        for kind, answer in (('required_unit_selection', original.unit_id), ('required_placement', '9,3')):
            for _ in range(24):
                if board.pending_damage_choice is not None or board.pending_chain is None:
                    break
                board.perform_action(dict(type='chain_skip'))
            prompt = board.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id']), (kind, mercury.unit_id))
            self.assertIn(answer, prompt['options'])
            board.perform_action(self.choice(mercury, answer))
        for _ in range(24):
            window = board.pending_chain
            self.assertIsNotNone(window)
            queued = window.queued_action
            if (queued.payload.get('effect_code') == self.missile
                    and queued.payload.get('segment_index') == 1
                    and window.current_unit_id() == witness.unit_id):
                self.assertIn('evasion', {row['action_code'] for row in
                                         board.reaction_snapshot_for(witness)['actions']})
                break
            board.perform_action(dict(type='chain_skip'))
        else:
            self.fail('找不到第二发中的回避窗口')
        self.assertEqual((original.position, mercury.position, witness.position),
                         (core.Position(9, 3), core.Position(8, 3), core.Position(8, 2)))
        after_first = [unit.current_hp for unit in (original, mercury, witness)]
        self.settle(board)
        after_second = [unit.current_hp for unit in (original, mercury, witness)]
        atomic_json(Path('outcome.json'), dict(shot=shot, original=original.unit_id, entrant=mercury.unit_id,
                    witness=witness.unit_id, after_first=after_first, after_second=after_second,
                    second_targets=queued.target_unit_ids))
        self.assertEqual(after_first, [4, 3, 3])
        self.assertEqual(after_second, [4, 2, 2])

    def standard_keeps_upgrade_when_only_an_opposing_craft_is_available(self):
        ship, enemy = (create_hero('excel_r185', side) for side in (1, 2))
        board = self.make_board([(ship, 2, 2), (enemy, 5, 5)], (enemy, ship))
        target = self.summon_mk2(board, enemy, 4, 5)
        self.advance(board, ship)
        self.trim_background(board)
        ship.cannot_move = ship.cannot_attack = True
        for code in ('orca_shell', 'orca_water_fish', self.mk2):
            ship.get_skill(code).cooldown_remaining = 2
        upgrade = ship.get_skill(self.upgrade_code)
        payload = self.skill(ship, self.upgrade_code, target_unit_id=target.unit_id)
        self.assertTrue(upgrade.can_use(board, ship, payload)[0])
        self.assertEqual(upgrade.preview(board, ship)['target_unit_ids'], [target.unit_id])
        self.save_board(board, ship, '仅有范内敌方原生MK2，人工可以永久强化对手，完整标准AI应保留升级')
        self.play(board, payload)
        self.assertEqual((target.player_id, target.summoner_id, target.current_mana, target.max_mana(), set(target.skill_map())),
                         (enemy.player_id, enemy.unit_id, 0, 5, self.gained))
        world = self.restore()
        actor, still_old = (world.get_unit(unit.unit_id) for unit in (ship, target))
        selected, candidates = self.standard_turn(world, actor)
        atomic_json(Path('outcome.json'), dict(manual=payload, manual_enemy_mana=target.current_mana,
                    manual_enemy_mana_cap=target.max_mana(), manual_enemy_gained=sorted(target.skill_map()), standard=selected, candidates=candidates))
        self.assertEqual(selected['type'], 'end_turn')
        self.play(world, selected)
        self.assertEqual((getattr(still_old, 'orca_upgraded', False), still_old.current_mana,
                          actor.get_skill(self.upgrade_code).cooldown_remaining), (False, 0, 0))
