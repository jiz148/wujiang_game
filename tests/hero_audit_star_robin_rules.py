"""R202's formal multi-cell damage and destruction growth."""

from pathlib import Path
from time import perf_counter, process_time
import json

import quickjs

from hero_audit_big_stone_ai import BigStoneChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class StarRobinRules(BigStoneChoices):
    def board(self, pieces, order, *, reserved=0, background_side=1):
        board = super().board(pieces, order, reserved=reserved, background_side=background_side)
        board.fast_ai_simulation = False
        return board

    def ordinary_lifesteal_uses_damage_and_caps_at_maximum_health(self):
        robin, foe = create_hero('excel_r202', 1), create_hero('bard', 2)
        board = self.board([(robin, 4, 4), (foe, 5, 4)], (robin, foe), background_side=2)
        robin.current_hp, robin.max_health = 0.875, 1
        foe.current_hp = foe.max_health = 10
        foe.base_stats.defense, foe.shields, foe.current_mana = 4, 1, 0
        strike = dict(type='attack', unit_id=robin.unit_id, cells=[dict(x=5, y=4)])
        self.play(board, strike)
        self.assertEqual((robin.current_hp, foe.current_hp, foe.shields), (0.875, 10, 0))
        self.advance(board, robin)
        self.play(board, strike)
        self.assertEqual((robin.current_hp, foe.current_hp), (1, 9.75))
        self.outcome(blocked_hp=10, hp_when_blocked=0.875, final_foe_hp=foe.current_hp, capped_hp=robin.current_hp)

    def paid_pierce_accepts_a_clipped_edge_and_refuses_the_third_cast(self):
        robin, target, east = (create_hero(code, side) for code, side in (
            ('excel_r202', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(robin, 1, 4), (target, 0, 4), (east, 3, 4)],
                           (robin, target, east), background_side=2)
        target.current_hp = target.max_health = east.current_hp = east.max_health = 4
        target.current_mana = east.current_mana = 0
        target.shields = 1
        robin.current_mana = 4.5
        skill = robin.get_skill('pierce')
        action = next(entry for entry in board.action_snapshot_for(robin)['actions'] if entry['code'] == skill.code)
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = ' + json.dumps(action)
                  + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                    'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false; '
                    'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey));')
        targeting = Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js'
        view.eval('\n'.join(line.removeprefix('export ') for line in targeting.read_text(encoding='utf-8').splitlines()
                            if not line.startswith('import ')))

        def stage(cells, complete):
            view.eval('setStagedPatternCells(' + json.dumps(cells) + ');')
            selected, highlighted, ready = json.loads(view.eval(
                'JSON.stringify([stagedPatternCells(action), [...currentPreview().secondaryCellKeys], '
                'canCompleteTargetSelection()])'))
            self.assertEqual((selected, ready), (cells, complete))
            self.assertCountEqual(highlighted, [f'{cell["x"]},{cell["y"]}' for cell in cells])
            return self.skill(robin, skill.code, cells=selected)

        incomplete = stage([dict(x=2, y=4)], False)
        legal = stage([dict(x=0, y=4)], True)
        other = stage([dict(x=2, y=4), dict(x=3, y=4)], True)
        with self.assertRaises(ActionError):
            board.perform_action(incomplete)
        self.assertEqual((robin.current_mana, skill.uses_this_turn), (4.5, 0))
        self.play(board, legal)
        self.assertEqual((robin.current_mana, skill.uses_this_turn, target.current_hp, target.shields), (3, 1, 4, 0))
        self.play(board, legal)
        self.assertEqual((robin.current_mana, skill.uses_this_turn), (1.5, 2))
        self.assertLess(target.current_hp, 4)
        with self.assertRaises(ActionError):
            board.perform_action(other)
        self.assertEqual((robin.current_mana, skill.uses_this_turn, east.current_hp), (1.5, 2, 4))
        self.advance(board, robin)
        self.play(board, other)
        self.assertEqual((robin.current_mana, skill.uses_this_turn), (0, 1))
        self.assertLess(east.current_hp, 4)

    def all_three_judgement_segments_have_independent_actual_reactions(self):
        robin, defender = create_hero('excel_r202', 1), create_hero('excel_r174', 2)
        board = self.board([(robin, 1, 4), (defender, 10, 4)], (robin, defender), background_side=2)
        # The target is outside the challenge, so its native Protection is legal.
        robin.base_stats.attack_range = 8
        defender.current_hp = defender.max_health = 10
        defender.base_stats.defense, defender.current_mana = 2, 1
        cast = self.skill(robin, 'star_judgement', cells=[dict(x=9, y=4)])
        board.perform_action(cast)
        evidence = []
        for _ in range(16):
            window = board.pending_chain
            if window is None:
                break
            segment = window.queued_action.payload.get('segment_index')
            if segment is not None:
                self.assertEqual(window.current_unit_id(), defender.unit_id)
                actions = window.options_by_unit[defender.unit_id]
                self.assertIn('protection', {option.action_code for option in actions})
                evidence.append((segment, defender.current_hp))
            board.perform_action(dict(type='chain_skip'))
        else:
            self.fail('星的制裁在三个实际连锁之后仍未结束')
        self.outcome(windows=evidence, final_hp=defender.current_hp, attacks_used=robin.attacks_used)
        self.assertEqual(evidence, [(1, 10), (2, 9), (3, 8)])
        self.assertEqual((defender.current_hp, defender.current_mana, robin.attacks_used), (7, 1, 0))

    def square_and_judgement_count_occupied_cells_without_duplicate_damage(self):
        outcomes = []
        for action_type in ('attack', 'skill'):
            robin, stone, ally = (create_hero(code, side) for code, side in (
                ('excel_r202', 1), ('excel_r197', 2), ('bard', 1)))
            stone.traits.clear()
            board = self.board([(robin, 3, 4), (stone, 5, 4), (ally, 4, 3)],
                               (robin, stone, ally), background_side=2)
            stone.current_hp = stone.max_health = ally.current_hp = ally.max_health = 10
            stone.base_stats.defense, ally.base_stats.defense = 5, 2
            stone.current_mana = ally.current_mana = 0
            cells = [Position(x, y) for y in (3, 4, 5) for x in (4, 5, 6)]
            self.assertEqual(board.unit_hit_count_for_cells(stone, cells), 4)
            command = dict(type=action_type, unit_id=robin.unit_id, cells=[dict(x=4, y=3)])
            if action_type == 'skill':
                command['skill_code'] = 'star_judgement'
            self.play(board, command)
            outcomes.append(dict(command=action_type, enemy_hp=stone.current_hp, ally_hp=ally.current_hp,
                                 attacks_used=robin.attacks_used, messages=board.logs[-18:]))
        self.outcome(branches=outcomes)
        self.assertEqual([line['enemy_hp'] for line in outcomes], [9, 7])
        self.assertEqual([line['attacks_used'] for line in outcomes], [1, 0])
        self.assertEqual(outcomes[0]['ally_hp'], 10)

    def growth_uses_the_position_and_ownership_when_a_unit_is_destroyed(self):
        robin, hunter, near, far, victim = (create_hero(code, side) for code, side in (
            ('excel_r202', 1), ('elite_soldier', 1), ('bard', 2), ('elite_soldier', 2), ('bard', 1)))
        board = self.board([(robin, 7, 7), (hunter, 3, 1), (near, 1, 1), (far, 0, 1), (victim, 1, 2)],
                           (hunter, far, robin, near, victim), background_side=2)
        hunter.base_stats.attack = far.base_stats.attack = 9
        hunter.base_stats.attack_range = 4
        far.base_stats.attack_range = 3
        hunter.base_attack_actions_per_turn = 2
        for unit in (near, far, victim):
            unit.current_hp = 0.25
            unit.current_mana = 0
        defense = robin.stat('defense')
        strike = self.attack(hunter, near)
        units = len(board.all_units())
        self.assertEqual(units, 30)
        wall, cpu = perf_counter(), process_time()
        self.play(board, strike)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertFalse(near.alive)
        self.assertEqual(robin.stat('defense'), defense + 1)
        self.advance(board, far)
        self.play(board, self.attack(far, victim))
        self.assertFalse(victim.alive)
        self.assertEqual(robin.stat('defense'), defense + 1)
        self.advance(board, hunter)
        self.play(board, self.attack(hunter, far))
        self.assertFalse(far.alive)
        self.assertEqual(robin.stat('defense'), defense + 1)
        self.advance(board, robin)
        self.assertEqual(robin.stat('defense'), defense + 1)
        self.outcome(start_defense=defense, final_defense=robin.stat('defense'),
                     actual_defeats=[near.unit_id, victim.unit_id, far.unit_id], messages=board.logs[-30:])
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units,
                    seed=self.audit_spec['seed'], choice=strike, samples_wall_cpu_ms=[sample],
                    verified_components=['StarDefenseGrowthTrait'],
                    selection='盟友实际击破斜向六格处的敌方单位，罗宾永久守+1'))
