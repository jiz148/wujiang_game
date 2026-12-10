"""R222 native repair and Ion Shield submissions through the production click handlers."""

from hashlib import sha256
import json
from pathlib import Path
import unittest

import quickjs

from hero_audit_repair_factory import __file__ as factory_source
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FactoryNativeTargets(unittest.TestCase):
    @staticmethod
    def open_board(pieces, order):
        battle = core.Battle(width=15, height=11)
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        return battle

    @staticmethod
    def native_view(action, actor, *, chain=False, units=()):
        root = Path(factory_source).resolve().parents[1] / 'static'
        view = quickjs.Context()
        view.eval("""
            const state = {};
            const listeners = new Map();
            const sent = [];
            let action, chain, units;
            class Element {
                constructor(selector, dataset) {
                    this.selector = selector;
                    this.dataset = dataset;
                }
                closest(selector) { return this.selector === selector ? this : null; }
            }
            const document = {addEventListener: (event, listener) => listeners.set('document:' + event, listener)};
            const $ = id => ({addEventListener: (event, listener) => listeners.set(id + ':' + event, listener)});
            const onCorpseButton = id => listeners.get('document:click')({
                target: new Element('[data-revive-unit-id]', {reviveUnitId:id})
            });
            const complete = () => listeners.get('complete-targeting:click')();
            const selectedAction = () => action;
            const hoveredAction = selectedAction;
            const positionKey = p => p.x + "," + p.y;
            const positionsToSet = cells => new Set(cells.map(positionKey));
            const targetIdsToSet = ids => new Set(ids);
            const canInteract = () => true;
            const isGameOver = () => false;
            const isRespawnMode = () => false;
            const isDamageChoiceMode = () => false;
            const isChainMode = () => chain;
            const unitById = id => units[id] || null;
            const unitOccupiedCells = unit => unit?.occupied_cells || (unit?.position ? [unit.position] : []);
            const inspectBoardUnit = () => {};
            const explainInvalidBoardChoice = () => {};
            const render = () => {};
            const performAction = payload => sent.push(payload);
        """)
        hashes = {}
        for relative in ('tactical/targeting.js', 'tactical/board-input.js'):
            raw = (root / relative).read_bytes()
            hashes[relative] = sha256(raw).hexdigest()
            view.eval('\n'.join(line.removeprefix('export ') for line in raw.decode('utf-8').splitlines()
                                if not line.startswith('import ')))
        raw = (root / 'core/events.js').read_bytes()
        hashes['core/events.js'] = sha256(raw).hexdigest()
        source = raw.decode('utf-8')
        # Register the actual browser handlers while keeping unrelated desktop controls out of this fixture.
        for opening, closing in (
            ('  document.addEventListener("click",', '  document.addEventListener("pointerover",'),
            ('  $("complete-targeting").addEventListener(', '  $("cancel-targeting").addEventListener('),
        ):
            start = source.index(opening)
            view.eval(source[start:source.index(closing, start)])
        view.eval('action = ' + json.dumps(action) + '; state.selectedActionCode = action.code; '
                  'state.selectedUnitId = ' + json.dumps(actor.unit_id) + '; chain = ' + json.dumps(chain)
                  + '; units = ' + json.dumps({unit['id']: unit for unit in units}))
        return view, hashes

    def native_repair_switches_corpse_specific_cells_and_submits_the_final_pair(self):
        factory, small, large, enemy = (create_hero(code, side) for code, side in (
            ('excel_r222', 1), ('excel_r221', 1), ('excel_r222', 2), ('elite_soldier', 2)))
        battle = self.open_board([(factory, 4, 2), (small, 1, 7), (large, 10, 6), (enemy, 12, 2)],
                                 (factory, large, small, enemy))
        self.assertEqual((len(battle.unit_cells(small)), len(battle.unit_cells(large))), (1, 4))
        original_slot = battle.turn_order_unit_ids.index(large.unit_id)
        for fallen in (small, large):
            battle.resolve_damage(core.DamageContext(source=None, target=fallen, attack_power=0, raw_damage=99,
                                  is_skill=False, from_field_effect=True, action_name='维修选格对照的正式破坏'))
        self.assertFalse(small.alive)
        self.assertFalse(large.alive)
        battle.blocked_cells.add((7, 3))
        entry = next(item for item in battle.action_snapshot_for(factory)['actions']
                     if item['code'] == 'electronic_repair')
        self.assertTrue(entry['available'])
        selection = entry['preview']['selection']
        self.assertEqual(selection['mode'], 'revive_unit_cell')
        self.assertCountEqual([record['id'] for record in selection['candidates']], [small.unit_id, large.unit_id])
        view, sources = self.native_view(entry, factory)
        observations = {}

        def capture(label, *, corpse, cell, ready):
            chosen, landing, available, chosen_cells, complete = json.loads(view.eval(
                'JSON.stringify([stagedReviveUnitId(), stagedReviveCell(), [...currentPreview().cellKeys], '
                '[...currentPreview().secondaryCellKeys], canCompleteTargetSelection()])'))
            self.assertEqual((chosen, landing, complete), (corpse, cell, ready))
            observations[label] = dict(corpse=chosen, cell=landing, available=available,
                                      highlighted=chosen_cells, complete=complete)
            return available

        view.eval('onBoardClick(6,2,null); complete();')
        capture('without-corpse', corpse='', cell=None, ready=False)
        self.assertEqual(view.eval('sent.length'), 0)

        view.eval('onCorpseButton(' + json.dumps(small.unit_id) + ')')
        self.assertIn('6,2', capture('single-cell-options', corpse=small.unit_id, cell=None, ready=False))
        view.eval('onBoardClick(6,2,null)')
        capture('single-cell-selected', corpse=small.unit_id, cell=dict(x=6, y=2), ready=True)
        view.eval('onCorpseButton(' + json.dumps(large.unit_id) + ')')
        options = capture('switch-clears-anchor', corpse=large.unit_id, cell=None, ready=False)
        self.assertNotIn('6,2', options)
        self.assertNotIn('7,4', options)
        self.assertIn('6,4', options)
        view.eval('onBoardClick(6,2,null); complete();')
        capture('blocked-secondary-footprint', corpse=large.unit_id, cell=None, ready=False)
        self.assertEqual(view.eval('sent.length'), 0)
        view.eval('onBoardClick(6,4,null)')
        capture('large-valid-anchor', corpse=large.unit_id, cell=dict(x=6, y=4), ready=True)
        view.eval('onBoardClick(6,4,null); complete();')
        capture('second-click-clears-anchor', corpse=large.unit_id, cell=None, ready=False)
        self.assertEqual(view.eval('sent.length'), 0)
        view.eval('onBoardClick(6,4,null); complete();')
        sent = json.loads(view.eval('JSON.stringify(sent)'))
        payload = dict(type='skill', unit_id=factory.unit_id, skill_code='electronic_repair',
                       revive_unit_id=large.unit_id, x=6, y=4)
        self.assertEqual(sent, [payload])
        battle.perform_action(sent[0])
        self.assertIs(battle.get_unit(large.unit_id), large)
        self.assertFalse(small.alive)
        self.assertFalse(large.turn_ready)
        self.assertEqual((large.player_id, large.current_hp, large.current_mana,
                          battle.turn_order_unit_ids.index(large.unit_id)),
                         (2, large.max_health, large.max_mana(), original_slot))
        self.assertCountEqual(battle.unit_cells(large), [core.Position(x, y) for x in (6, 7) for y in (4, 5)])
        atomic_json(Path('outcome.json'), dict(source_sha256=sources, stages=observations, submitted=sent,
                    footprint=[cell.to_dict() for cell in battle.unit_cells(large)], side=large.player_id))

    def native_ion_shield_toggles_and_submits_two_real_targets(self):
        factory, ally, witness, attacker = (create_hero(code, side) for code, side in (
            ('excel_r222', 1), ('elite_soldier', 1), ('elite_soldier', 1), ('n', 2)))
        battle = self.open_board([(factory, 4, 2), (ally, 3, 2), (witness, 4, 5), (attacker, 2, 2)],
                                 (attacker, factory, ally, witness))
        for unit in (factory, ally, witness):
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 1
        attacker.base_stats.attack, attacker.current_mana = 9, 2
        before_mana = factory.current_mana
        incoming = dict(type='skill', unit_id=attacker.unit_id, skill_code='pierce',
                        cells=[dict(x=x, y=2) for x in (3, 4)])
        battle.perform_action(incoming)
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != factory.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), factory.unit_id)
        self.assertCountEqual(battle.pending_chain.queued_action.target_unit_ids, [factory.unit_id, ally.unit_id])
        raw = next(option for option in battle.reaction_snapshot_for(factory)['actions']
                   if option['action_code'] == 'ion_shield')
        entry = raw | {'code': 'ion_shield', 'kind': 'skill', 'available': True}
        self.assertEqual(entry['preview']['selection']['mode'], 'multi_unit')
        self.assertCountEqual(entry['preview']['target_unit_ids'], [factory.unit_id, ally.unit_id])
        view, sources = self.native_view(entry, factory, chain=True,
                                           units=[unit.to_public_dict(battle) for unit in battle.all_units()])
        stages = {}

        def click(label, unit, cell, expected, *, ready):
            view.eval('onBoardClick(...' + json.dumps([*cell, {'id': unit.unit_id}]) + ')')
            selected, shown, complete = json.loads(view.eval(
                'JSON.stringify([stagedMultiTargetIds(), [...currentPreview().secondaryCellKeys], '
                'canCompleteTargetSelection()])'))
            self.assertCountEqual(selected, [target.unit_id for target in expected])
            self.assertCountEqual(shown, [f'{p.x},{p.y}' for target in expected for p in battle.unit_cells(target)])
            self.assertEqual(complete, ready)
            stages[label] = dict(selected=selected, highlighted=shown, complete=complete)

        click('outside-target-set', witness, (4, 5), (), ready=False)
        view.eval('complete()')
        self.assertEqual(view.eval('sent.length'), 0)
        click('first-body-cell', factory, (4, 2), (factory,), ready=True)
        click('other-cell-toggles-same-unit', factory, (5, 3), (), ready=False)
        click('ally', ally, (3, 2), (ally,), ready=True)
        click('both', factory, (5, 3), (ally, factory), ready=True)
        view.eval('complete()')
        sent = json.loads(view.eval('JSON.stringify(sent)'))
        self.assertEqual(sent, [dict(type='chain_react', unit_id=factory.unit_id, action_code='ion_shield',
                                     target_unit_ids=[ally.unit_id, factory.unit_id])])
        battle.perform_action(sent[0])
        for _ in range(8):
            if battle.pending_chain is None:
                break
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNone(battle.pending_chain)
        self.assertEqual((factory.current_hp, ally.current_hp, witness.current_hp, factory.current_mana,
                          factory.get_skill('ion_shield').uses_this_turn, factory.total_shields(),
                          ally.total_shields()), (8, 8, 8, before_mana, 1, 0, 0))
        atomic_json(Path('outcome.json'), dict(source_sha256=sources, stages=stages, submitted=sent,
                    health=[factory.current_hp, ally.current_hp, witness.current_hp], mana=factory.current_mana))
