"""R185 craft missile: separate real windows, local tracking and standard tactics."""

from pathlib import Path

from hero_audit_orca_upgrade import OrcaUpgradeAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.water_weather import WaterWeatherField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OrcaMissileAudit(OrcaUpgradeAudit):
    missile = 'orca_fish_missile'

    def missile_board(self, *codes, sea=None, edge=False):
        ship = create_hero('excel_r185', 1)
        victims = [create_hero(code, 2) for code in codes]
        x = 1 if edge else 8
        board = self.make_board([(ship, 2, 2), *((unit, x, 3 + index) for index, unit in enumerate(victims))],
                                (ship, *victims))
        craft = self.summon_mk2(board, ship, 4, 3)
        self.play(board, self.skill(ship, self.upgrade_code, target_unit_id=craft.unit_id))
        self.assertEqual((craft.current_mana, craft.max_mana()), (0, 5))
        self.advance(board, ship)
        self.trim_background(board)
        ship.cannot_move = ship.cannot_attack = ship.cannot_use_skills = True
        if sea is not None:
            source = craft if sea == 'craft' else ship
            board.add_field_effect(WaterWeatherField('大海', board.unit_cells(source), duration=5), source=source)
            self.assertEqual((board.unit_in_weather('大海', craft), board.unit_in_weather('大海', ship)),
                             (sea == 'craft', sea == 'ship'))
        return board, ship, craft, victims

    def missile_action(self, craft):
        area = [dict(x=x, y=y) for x in range(6, 9) for y in range(2, 5)]
        return self.skill(craft, self.missile, cells=area)

    def real_segment(self, board, craft, victim, index, reaction):
        for _ in range(24):
            window = board.pending_chain
            if window is None:
                self.fail(f'第{index + 1}发没有{reaction}连锁窗口')
            queued = window.queued_action
            if (queued.payload.get('effect_code') == self.missile
                    and queued.payload.get('segment_index') == index
                    and window.current_unit_id() == victim.unit_id):
                self.assertEqual((queued.actor_id, queued.payload['segment_count'], queued.target_unit_ids),
                                 (craft.unit_id, 2, [victim.unit_id]))
                options = board.reaction_snapshot_for(victim)['actions']
                self.assertIn(reaction, {entry['action_code'] for entry in options})
                return queued
            board.perform_action(dict(type='chain_skip'))
        self.fail(f'未找到第{index + 1}发的正式{reaction}响应')

    def local_sea_tracks_two_real_evasions_but_not_other_displacement(self):
        results = {}
        for sea in ('craft', 'ship'):
            with self.subTest(sea=sea):
                board, _, craft, (victim,) = self.missile_board('excel_r293', sea=sea)
                victim.max_health = victim.current_hp = 4
                victim.base_stats.defense, victim.current_mana, victim.shields = 4, 1, 0
                evade = victim.get_skill('evasion')
                self.assertEqual((evade.uses_this_turn, craft.get_skill(self.missile).uses_this_battle), (0, 0))
                shot = self.missile_action(craft)
                board.perform_action(shot)
                first = self.real_segment(board, craft, victim, 0, 'evasion')
                self.assertEqual((first.payload['sea_tracking'], core.Position(9, 3) in first.target_cells), (sea == 'craft', False))
                board.perform_action(dict(type='chain_react', unit_id=victim.unit_id, action_code='evasion', x=9, y=3))
                if sea == 'craft':
                    self.real_segment(board, craft, victim, 1, 'evasion')
                    self.assertEqual((victim.position, victim.current_hp, victim.current_mana, evade.uses_this_turn), (core.Position(9, 3), 3, 0.5, 1))
                    board.perform_action(dict(type='chain_react', unit_id=victim.unit_id, action_code='evasion', x=10, y=3))
                else:
                    self.assertIsNone(board.pending_chain)
                self.settle(board)
                expected = (core.Position(10, 3), 2, 0, 2) if sea == 'craft' else (core.Position(9, 3), 4, 0.5, 1)
                self.assertEqual((victim.position, victim.current_hp, victim.current_mana, evade.uses_this_turn), expected)
                self.assertEqual(craft.get_skill(self.missile).uses_this_battle, 1)
                results[sea] = dict(sea_tracking=first.payload['sea_tracking'], hp=[4, 3 if sea == 'craft' else 4, victim.current_hp],
                                    positions=[8, 9, victim.position.x], evasion_mana=[1, 0.5, victim.current_mana],
                                    evasion_segments=list(range(evade.uses_this_turn)))

        board, _, craft, (dancer,) = self.missile_board('excel_r179', sea='craft')
        dancer.max_health = dancer.current_hp = 4
        dancer.base_stats.defense = 4
        board.perform_action(self.missile_action(craft))
        self.real_segment(board, craft, dancer, 0, 'spear_dance')
        board.perform_action(dict(type='chain_react', unit_id=dancer.unit_id, action_code='spear_dance', x=10, y=3))
        self.settle(board)
        self.assertEqual((dancer.position, dancer.current_hp, dancer.has_status('收枪舞步加攻')),
                         (core.Position(10, 3), 4, True))
        results['displacement'] = dict(action='spear_dance', final_hp=dancer.current_hp, final_x=dancer.position.x)
        atomic_json(Path('outcome.json'), results)

    def compare_missile(self, *, shield=False):
        codes = ('bard',) if shield else ('bard', 'bard')
        board, ship, craft, victims = self.missile_board(*codes)
        for victim in victims:
            victim.max_health = 2
            victim.current_hp, victim.base_stats.defense, victim.current_mana, victim.shields = (
                0.75 if shield else 1.25, 3, 0, int(shield))
        craft.cannot_move = True
        self.save_board(board, craft, '一层盾的残血目标，两次独立伤害可先破盾再击破' if shield else
                        '两个单发均打不死的敌人同在合法3×3内，标准AI可用双发加速清除')
        shot = self.missile_action(craft)
        basic = self.attack(craft, victims[0])
        inferior = self.restore()
        self.play(inferior, basic)
        witness = inferior.get_unit(victims[0].unit_id)
        self.assertEqual((witness.current_hp, witness.total_shields()), (0.75 if shield else 0.25, 0))
        self.assertTrue(all(unit.unit_id in inferior.units for unit in victims))
        receipt = dict(inferior=basic, inferior_hp=witness.current_hp, inferior_shields=witness.total_shields(),
                       manual=shot)
        target_ids = [unit.unit_id for unit in victims]

        def fire(world, action):
            ready = world.get_unit(craft.unit_id)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, target_ids)
            before_mana = ready.current_mana
            self.play(world, action)
            self.assertTrue(all(unit_id not in world.units for unit_id in target_ids))
            self.assertEqual((before_mana, ready.current_mana, ready.get_skill(self.missile).uses_this_battle), (0, 0, 1))
            return dict(destroyed=target_ids, remaining_mana=ready.current_mana, battle_uses=1)

        receipt['manual_result'] = fire(board, shot)
        world = self.restore()
        selected, candidates = self.standard_turn(world, world.get_unit(craft.unit_id))
        receipt.update(standard=selected, candidates=candidates)
        atomic_json(Path('outcome.json'), receipt)
        self.assertEqual((selected.get('unit_id'), selected.get('skill_code')), (craft.unit_id, self.missile))
        receipt['standard_result'] = fire(world, selected)
        self.assertEqual(receipt['standard_result'], receipt['manual_result'])
        self.advance(board, ship)
        self.assertEqual(craft.get_skill(self.missile).uses_this_battle, 1)
        with self.assertRaises(core.ActionError):
            board.perform_action(shot)
        receipt['next_slot_rejected'] = True
        atomic_json(Path('outcome.json'), receipt)

    def standard_uses_both_missiles_to_destroy_a_pair(self):
        self.compare_missile()

    def standard_counts_the_second_missile_against_one_ordinary_shield(self):
        self.compare_missile(shield=True)

    def missile_can_select_an_edge_clipped_three_by_three(self):
        board, _, craft, (victim,) = self.missile_board('bard', edge=True)
        victim.max_health = victim.current_hp = 3
        victim.base_stats.defense, victim.current_mana, victim.shields = 3, 0, 0
        kept = [dict(x=x, y=y) for x in (0, 1) for y in (2, 3, 4)]
        payload = self.skill(craft, self.missile, cells=kept)
        incomplete = self.skill(craft, self.missile, cells=kept[:-1])
        self.assertTrue(all(board.in_bounds(core.Position(**cell)) for cell in kept))
        with self.assertRaises(core.ActionError):
            board.perform_action(incomplete)
        try:
            queued = board.build_queued_action(payload)
            self.play(board, payload)
        except core.ActionError as exc:
            atomic_json(Path('outcome.json'), dict(cells=kept, hp=victim.current_hp, error=str(exc)))
            raise
        self.assertEqual((queued.target_unit_ids, victim.current_hp, craft.get_skill(self.missile).uses_this_battle),
                         ([victim.unit_id], 1, 1))
        atomic_json(Path('outcome.json'), dict(cells=kept, hp=victim.current_hp, cast=payload,
                                               selected_targets=queued.target_unit_ids))
