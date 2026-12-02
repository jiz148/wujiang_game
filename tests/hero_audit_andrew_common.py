"""R192 native Pierce and Harden with signed thirty-unit choices."""

from hero_audit_strawman_haste_harden import StrawmanHasteHardenAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class AndrewCommonAudit(StrawmanHasteHardenAudit):
    def standard_pierce_defeats_two_and_the_paid_limit_resets(self):
        actor = create_hero('excel_r192', 1)
        first, second, shielded = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([(actor, 0, 5), (first, 1, 5), (second, 2, 5), (shielded, 0, 4)],
                                (actor, shielded))
        actor.cannot_move = True
        for enemy in (first, second, shielded):
            enemy.current_mana, enemy.base_stats.defense = 0, 4
        first.current_hp = second.current_hp = 0.25
        shielded.current_hp, shielded.max_health, shielded.shields = 4, 4, 1
        east = self.skill(actor, 'pierce', cells=[dict(x=x, y=5) for x in (1, 2)])
        edge = self.skill(actor, 'pierce', cells=[dict(x=0, y=4)])
        pierce = actor.get_skill('pierce')
        self.assertEqual((pierce.mana_cost, pierce.max_uses_per_turn), (1.5, 2))
        actor.current_mana = 1
        with self.assertRaises(core.ActionError):
            board.perform_action(east)
        self.assertEqual((actor.current_mana, pierce.uses_this_turn), (1, 0))
        actor.current_mana = 3
        for payload in (self.skill(actor, 'pierce', cells=[dict(x=1, y=5)]),
                        self.skill(actor, 'pierce', cells=[dict(x=x, y=5) for x in (2, 3)]),
                        self.skill(actor, 'pierce', cells=[dict(x=x, y=5) for x in (1, 3)]),
                        self.skill(actor, 'pierce', target_unit_id=first.unit_id)):
            with self.assertRaises(core.ActionError):
                board.perform_action(payload)
        self.assertEqual((actor.current_mana, pierce.uses_this_turn), (3, 0))
        self.assertEqual(board.build_queued_action(edge).target_unit_ids, [shielded.unit_id])

        def basic_attack_control(world):
            source = world.get_unit(actor.unit_id)
            self.play(world, self.attack(source, world.get_unit(first.unit_id)))
            self.assertNotIn(first.unit_id, world.units)
            self.assertEqual(world.get_unit(second.unit_id).current_hp, 0.25)
            return dict(basic_defeats_one=True, second_hp=0.25)

        def settle(world, action, *, automatic):
            source, witness = [world.get_unit(unit.unit_id) for unit in (actor, shielded)]
            native = source.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), native.code)
            declared = world.build_queued_action(action)
            self.assertCountEqual(declared.target_unit_ids, [first.unit_id, second.unit_id])
            self.assertCountEqual(declared.target_cells, [core.Position(1, 5), core.Position(2, 5)])
            self.assertFalse(declared.payload['ignore_shield'])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((source.current_mana, native.uses_this_turn), (1.5, 1))
            self.play(world, edge)
            self.assertEqual((source.current_mana, native.uses_this_turn, witness.current_hp, witness.total_shields()),
                             (0, 2, 4, 0))
            source.gain_mana(1.5)
            with self.assertRaises(core.ActionError):
                world.perform_action(edge)
            self.assertEqual((source.current_mana, native.uses_this_turn, witness.current_hp), (1.5, 2, 4))
            self.advance(world, source)
            mana_before = source.current_mana
            self.play(world, edge)
            self.assertEqual((source.current_mana, native.uses_this_turn, witness.current_hp),
                             (mana_before - 1.5, 1, 3.5))
            return dict(two_defeated=True, blocked_by_shield=True, edge_slotted=True,
                        funded_third_rejected=True, next_own_slot_hits=True)

        self.compare_buff(board, actor, '30单位。原生普通穿刺正式两格双杀，普攻只能击破一名，盾线及棋边检验两用次。',
                          east, settle, basic_attack_control)

    def standard_harden_survives_and_expires_at_the_second_own_start(self):
        actor = create_hero('excel_r192', 1)
        attackers = [create_hero('bard', 2) for _ in range(3)]
        placements = [(actor, 5, 5), (attackers[0], 5, 1), (attackers[1], 9, 5), (attackers[2], 5, 9)]
        board = self.make_board(placements, (actor, *attackers))
        actor.current_hp, actor.current_mana, actor.cannot_move = 0.5, 0.5, True
        for attacker in attackers:
            attacker.current_mana, attacker.base_stats.attack, attacker.base_stats.attack_range = 0, 4, 4
        harden = self.skill(actor, 'harden')
        ability = actor.get_skill('harden')
        self.assertEqual((ability.mana_cost, ability.max_uses_per_turn), (1, 1))
        with self.assertRaises(core.ActionError):
            board.perform_action(harden)
        self.assertEqual((actor.stat('defense'), actor.current_mana, ability.uses_this_turn), (5, 0.5, 0))
        actor.current_mana = 1

        def incoming(world, index):
            source, aggressor = [world.get_unit(unit.unit_id) for unit in (actor, attackers[index])]
            self.advance(world, aggressor)
            world.perform_action(self.attack(aggressor, source))
            while world.pending_chain is not None and world.pending_damage_choice is None:
                world.perform_action({'type': 'chain_skip'})
            prompt = world.pending_damage_choice
            if prompt is not None:
                self.assertEqual((prompt['kind'], prompt['unit_id']), ('rotation', source.unit_id))
                self.play(world, dict(type='damage_choice', unit_id=source.unit_id, target_unit_id='decline'))
            return source.current_hp

        def without_buff(world):
            hp = [incoming(world, index) for index in range(2)]
            self.assertEqual(hp, [0.25, 0])
            self.assertNotIn(actor.unit_id, world.units)
            return dict(remaining_hp=hp, defeated=True)

        def settle(world, action, *, automatic):
            source = world.get_unit(actor.unit_id)
            native = source.get_skill('harden')
            self.assertEqual(action.get('skill_code'), native.code)
            self.play(world, action)
            status = source.get_status('变硬')
            self.assertIsNotNone(status)
            self.assertEqual((source.current_mana, source.stat('defense'), native.uses_this_turn, status.duration),
                             (0, 6, 1, 2))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(harden)
            self.assertEqual((source.current_mana, native.uses_this_turn), (1, 1))
            hp = [incoming(world, index) for index in range(3)]
            self.assertEqual(hp, [0.375, 0.25, 0.125])
            self.advance(world, source)
            self.assertEqual((source.stat('defense'), status.duration, native.uses_this_turn), (6, 1, 0))
            mana_before = source.current_mana
            with self.assertRaises(core.ActionError):
                world.perform_action(harden)
            self.assertEqual(source.current_mana, mana_before)
            self.advance(world, source)
            self.assertEqual((source.stat('defense'), source.get_status('变硬')), (5, None))
            mana_before = source.current_mana
            self.play(world, harden)
            self.assertEqual((source.current_mana, source.stat('defense'), native.uses_this_turn), (mana_before - 1, 6, 1))
            return dict(remaining_hp=hp, funded_repeat_rejected=True, guard_expired_and_recast=True)

        self.compare_buff(board, actor, '30单位。三名敌人轮流真实攻击，没有变硬时第二击被击破，变硬可撑过三次。',
                          harden, settle, without_buff)

    def pierce_frontend_confirmation_matches_interior_and_edge_staging(self):
        from hashlib import sha256
        import json
        from pathlib import Path

        import quickjs

        from wujiang.tools.ai_stress import atomic_json

        actor = create_hero('excel_r192', 1)
        enemy = create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 1, 5), (enemy, 2, 5)], (actor, enemy))
        actor.current_mana = 3
        action = next(entry for entry in board.action_snapshot_for(actor)['actions'] if entry['code'] == 'pierce')
        self.assertEqual(action['preview']['target_unit_ids'], [])
        source = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = ' + json.dumps(action)
                  + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                    'const isGameOver = () => false; const isRespawnMode = () => false; '
                    'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                            if not line.startswith('import ')))
        stages = (
            ('interior_one', [(2, 5)], ['2,5'], '3,5', False),
            ('interior_two', [(2, 5), (3, 5)], ['2,5', '3,5'], None, True),
            ('clipped_edge', [(0, 5)], ['0,5'], None, True),
        )
        observations = {}
        for name, points, expected_highlight, next_cell, complete in stages:
            cells = [dict(x=x, y=y) for x, y in points]
            view.eval('setStagedPatternCells(' + json.dumps(cells) + ');')
            chosen, available = json.loads(view.eval(
                'JSON.stringify([[...currentPreview().secondaryCellKeys], [...currentPreview().cellKeys]])'))
            can_complete = view.eval('patternSelectionCanComplete(action)')
            observations[name] = dict(staged=cells, chosen=chosen, available=available, can_complete=can_complete)
            atomic_json(Path('outcome.json'), dict(targeting_sha256=sha256(source).hexdigest(), stages=observations))
            self.assertCountEqual(chosen, expected_highlight)
            if next_cell is not None:
                self.assertIn(next_cell, available)
            self.assertEqual(can_complete, complete)
