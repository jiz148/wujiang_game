"""R201's own legal declarations, resource limits, and defensive boundaries."""

import json
from pathlib import Path

from hero_audit_ancient_orc_choices import AncientOrcChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero


class AncientOrcCommonEdges(AncientOrcChoices):
    def formal_chain_caps_shield_expiry_harden_repeat_and_pierce_edges(self):
        self.chain_limits()
        self.knockback_blocked()
        self.harden_limits()
        self.pierce_limits()

    def chain_limits(self):
        owner = create_hero('excel_r201', 1)
        first, far, other = [create_hero('bard', 2) for _ in range(3)]
        board = self.board([(owner, 4, 4), (first, 7, 4), (far, 9, 4), (other, 4, 8)],
                           (owner, first, far, other))
        for unit in (first, far, other):
            unit.current_mana = 0
        code = 'chain_pull'
        chain = owner.get_skill(code)
        east = self.skill(owner, code, cells=[dict(x=x, y=4) for x in range(5, 10)])
        south = self.skill(owner, code, cells=[dict(x=4, y=y) for y in range(5, 10)])
        owner.current_mana = 0.25
        with self.assertRaises(ActionError):
            board.perform_action(east)
        self.assertEqual((owner.current_mana, chain.uses_this_turn, first.position), (0.25, 0, Position(7, 4)))
        owner.current_mana = 1
        self.assertEqual(board.build_queued_action(east).target_unit_ids, [first.unit_id])
        self.play(board, east)
        self.assertEqual((first.position, far.position, owner.current_mana, chain.uses_this_turn),
                         (Position(5, 4), Position(9, 4), 0.5, 1))
        with self.assertRaises(ActionError):
            board.perform_action(south)
        self.assertEqual((other.position, owner.current_mana, chain.uses_this_turn), (Position(4, 8), 0.5, 1))
        self.advance(board, owner)
        owner.current_mana = 0.5
        self.play(board, south)
        self.assertEqual((other.position, owner.current_mana, chain.uses_this_turn), (Position(4, 5), 0, 1))

        caster, stranded = create_hero('excel_r201', 1), create_hero('bard', 2)
        blocked = self.board([(caster, 4, 4), (stranded, 8, 4)], (caster, stranded))
        blocked.blocked_cells.add((5, 4))
        caster.current_mana, stranded.current_mana = 0.5, 0
        line = self.skill(caster, code, cells=east['cells'])
        self.assertEqual(blocked.build_queued_action(line).target_unit_ids, [stranded.unit_id])
        self.play(blocked, line)
        self.assertEqual((stranded.position, caster.current_mana, caster.get_skill(code).uses_this_turn),
                         (Position(8, 4), 0, 1))
        self.assertTrue(any('没有合法落点' in message for message in blocked.logs))

    def knockback_blocked(self):
        owner, attacker, adjacent, blocker = (create_hero(code, side) for code, side in (
            ('excel_r201', 1), ('bard', 2), ('bard', 1), ('bard', 1)))
        board = self.board([(owner, 5, 5), (attacker, 6, 5), (adjacent, 5, 6), (blocker, 5, 7)],
                           (attacker, owner, adjacent, blocker))
        board.blocked_cells.add((7, 5))
        owner.current_hp, owner.current_mana = 0.75, 1
        attacker.current_mana = 0
        board.perform_action(self.attack(attacker, owner))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertIn('knockback', {choice['action_code'] for choice in board.reaction_snapshot_for(owner)['actions']})
        owner.physical_immunity = True
        self.play(board, dict(type='chain_react', unit_id=owner.unit_id, action_code='knockback'))
        self.assertEqual((attacker.position, adjacent.position, blocker.position, owner.total_shields(),
                          owner.current_hp, owner.current_mana),
                         (Position(6, 5), Position(5, 6), Position(5, 7), 1, 0.75, 0))
        self.advance(board, owner)
        self.assertEqual(owner.total_shields(), 0)

    def harden_limits(self):
        owner, enemy = create_hero('excel_r201', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (enemy, 10, 5)], (owner, enemy))
        command = self.skill(owner, 'harden')
        skill = owner.get_skill('harden')
        base = owner.stat('defense')
        owner.current_mana = 0.75
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.assertEqual((owner.stat('defense'), owner.current_mana, skill.uses_this_turn), (base, 0.75, 0))
        owner.current_mana = 3
        self.play(board, command)
        self.assertEqual((owner.stat('defense'), owner.current_mana, skill.uses_this_turn), (base + 1, 2, 1))
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.assertEqual((owner.stat('defense'), owner.current_mana, skill.uses_this_turn), (base + 1, 2, 1))
        self.advance(board, owner)
        self.assertEqual((owner.stat('defense'), owner.get_status('变硬').duration), (base + 1, 1))
        self.advance(board, owner)
        self.assertEqual((owner.stat('defense'), owner.get_status('变硬')), (base, None))
        owner.current_mana = 1
        self.play(board, command)
        self.assertEqual((owner.stat('defense'), owner.current_mana, skill.uses_this_turn), (base + 1, 0, 1))

    def pierce_limits(self):
        import quickjs

        owner, edge, interior, witness = (create_hero(code, side) for code, side in (
            ('excel_r201', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 1, 4), (edge, 0, 4), (interior, 3, 4), (witness, 7, 8)],
                           (owner, edge, interior, witness))
        for enemy in (edge, interior, witness):
            enemy.current_mana, enemy.base_stats.defense = 0, 2
        owner.current_mana, edge.shields, edge.current_hp = 4.5, 1, 0.25
        interior.current_hp = interior.max_health = 4
        skill = owner.get_skill('pierce')
        clipped, line = [dict(x=0, y=4)], [dict(x=2, y=4), dict(x=3, y=4)]
        field = next(action for action in board.action_snapshot_for(owner)['actions'] if action['code'] == skill.code)
        self.assertEqual(field['preview']['target_unit_ids'], [])
        browser = quickjs.Context()
        browser.eval('const state = {selectedActionCode:"pierce", stagedPayload:null};'
                     + 'const actualAction = ' + json.dumps(field) + ';'
                     + 'const hoveredAction = () => actualAction; const selectedAction = hoveredAction;'
                     + 'const isGameOver = () => false; const isRespawnMode = () => false;'
                     + 'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => '
                     + 'new Set(cells.map(positionKey));')
        source = Path(__file__).resolve().parents[1] / 'static' / 'tactical' / 'targeting.js'
        browser.eval('\n'.join(value.removeprefix('export ') for value in source.read_text(encoding='utf-8').splitlines()
                               if not value.startswith('import ')))
        for cells, completion in ((line[:1], False), (line, True), (clipped, True)):
            browser.eval('setStagedPatternCells(' + json.dumps(cells) + ');')
            highlighted = json.loads(browser.eval('JSON.stringify([...currentPreview().secondaryCellKeys])'))
            self.assertCountEqual(highlighted, [f"{cell['x']},{cell['y']}" for cell in cells])
            self.assertEqual(browser.eval('patternSelectionCanComplete(actualAction)'), completion)
        illegal = [self.skill(owner, skill.code, cells=cells)
                   for cells in (line[:1], [line[0], dict(x=4, y=4)], [line[1], dict(x=4, y=4)])]
        illegal.append(self.skill(owner, skill.code, target_unit_id=edge.unit_id))
        for denied in illegal:
            with self.assertRaises(ActionError):
                board.perform_action(denied)
        self.assertEqual((owner.current_mana, skill.uses_this_turn, edge.total_shields()), (4.5, 0, 1))
        clip = self.skill(owner, skill.code, cells=clipped)
        east = self.skill(owner, skill.code, cells=line)
        self.play(board, clip)
        self.assertEqual((edge.total_shields(), edge.current_hp, owner.current_mana, skill.uses_this_turn),
                         (0, 0.25, 3, 1))
        self.play(board, clip)
        self.assertNotIn(edge.unit_id, board.units)
        self.assertEqual((owner.current_mana, skill.uses_this_turn), (1.5, 2))
        with self.assertRaises(ActionError):
            board.perform_action(east)
        self.assertEqual((owner.current_mana, skill.uses_this_turn, interior.current_hp), (1.5, 2, 4))
        self.advance(board, owner)
        owner.current_mana = 1
        with self.assertRaises(ActionError):
            board.perform_action(east)
        self.assertEqual((owner.current_mana, skill.uses_this_turn, interior.current_hp), (1, 0, 4))
        owner.current_mana = 1.5
        self.play(board, east)
        self.assertEqual((owner.current_mana, skill.uses_this_turn, interior.current_hp), (0, 1, 3))
