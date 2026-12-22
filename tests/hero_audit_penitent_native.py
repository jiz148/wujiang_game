"""R380 native race-option panels and actual browser payload settlement."""

from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import unittest

import quickjs

from hero_audit_lev_native import __file__ as source_anchor
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OptionButtons(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.disabled = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == 'button' and 'data-option-code' in attributes:
            self.disabled[attributes['data-option-code']] = 'disabled' in attributes


class PenitentNativeOptions(unittest.TestCase):
    @staticmethod
    def native_view():
        root = Path(source_anchor).resolve().parents[1] / 'static'
        view = quickjs.Context()
        view.eval("""
            const state = {battle:{}, screen:"battle"};
            const listeners = new Map();
            const sent = [];
            const boardAlert = {};
            let action = null;
            let units = {};
            class Element {
                constructor(selector, dataset) { this.selector = selector; this.dataset = dataset; }
                closest(selector) { return selector === this.selector ? this : null; }
            }
            const document = {addEventListener: (event, listener) => listeners.set('document:' + event, listener)};
            const $ = id => id === 'board-alert' ? boardAlert :
                ({addEventListener: (event, listener) => listeners.set(id + ':' + event, listener)});
            const optionButton = code => listeners.get('document:click')({
                target: new Element('[data-option-code]', {optionCode:code})
            });
            const confirmTarget = () => listeners.get('complete-targeting:click')();
            function selectAction(snapshot, unitId, publicUnits) {
                action = snapshot;
                state.selectedActionCode = action.code;
                state.selectedUnitId = unitId;
                state.stagedPayload = null;
                units = Object.fromEntries(publicUnits.map(unit => [unit.id, unit]));
            }
            const selectedAction = () => action;
            const hoveredAction = selectedAction;
            const positionKey = p => p.x + "," + p.y;
            const positionsToSet = cells => new Set(cells.map(positionKey));
            const targetIdsToSet = ids => new Set(ids);
            const canInteract = () => true;
            const isGameOver = () => false;
            const isRespawnMode = () => false;
            const isChainMode = () => false;
            const isDamageChoiceMode = () => false;
            const unitById = id => units[id] || null;
            const unitOccupiedCells = unit => unit?.occupied_cells || (unit?.position ? [unit.position] : []);
            const inspectBoardUnit = () => {};
            const explainInvalidBoardChoice = () => {};
            const render = () => renderBoardAlert();
            const performAction = payload => sent.push(payload);
        """)
        cuts = {
            'tactical/targeting.js': (),
            'tactical/board-input.js': (),
            # Use the real render and event callbacks, with a stub for unrelated DOM.
            'tactical/battle-ui.js': (
                ('function hideBoardHint()', 'export function renderBattleEffects()'),
                ('function escapeStatusMarkup(', 'function renderActionHoverCard('),
            ),
            'core/events.js': (
                ('  document.addEventListener("click",', '  document.addEventListener("pointerover",'),
                ('  $("complete-targeting").addEventListener(', '  $("cancel-targeting").addEventListener('),
            ),
        }
        hashes = {}
        for relative, ranges in cuts.items():
            raw = (root / relative).read_bytes()
            hashes[relative] = sha256(raw).hexdigest()
            text = raw.decode('utf-8')
            if ranges:
                for first, following in ranges:
                    start = text.index(first)
                    view.eval(text[start:text.index(following, start)])
            else:
                view.eval('\n'.join(line.removeprefix('export ') for line in text.splitlines()
                                    if not line.startswith('import ')))
        return view, hashes

    def native_moon_binds_eligible_target_and_declaration_submits_a_race_option(self):
        battle = core.Battle(width=11, height=10)
        penitent, human, beast, far_ally, off_line = (create_hero(code, side) for code, side in (
            ('excel_r380', 1), ('bard', 2), ('excel_r043', 2), ('excel_r043', 1), ('bard', 2)))
        for unit, x, y in ((penitent, 3, 3), (human, 3, 5), (beast, 5, 3), (far_ally, 8, 8), (off_line, 4, 5)):
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([penitent.unit_id, human.unit_id, beast.unit_id])
        battle.start_battle()
        self.assertEqual((human.race, beast.race, far_ally.race, off_line.race), ('人类', '兽人', '兽人', '人类'))
        for unit in (human, beast, off_line):
            unit.current_mana = 0
        human.shields = 1
        initial_mana = penitent.current_mana
        initial_hp = human.current_hp
        self.assertGreater(battle.distance_between_units(penitent, far_ally), penitent.targeting_range())
        view, sources = self.native_view()
        states = {}

        def select(code):
            entry = next(item for item in battle.action_snapshot_for(penitent)['actions'] if item['code'] == code)
            self.assertTrue(entry['available'])
            self.assertEqual(entry['preview']['selection']['mode'], 'option')
            users = [unit.to_public_dict(battle) for unit in battle.all_units()]
            view.eval('selectAction(...' + json.dumps([entry, penitent.unit_id, users]) + '); renderBoardAlert()')
            return entry['preview']['selection']

        def option(code):
            view.eval('optionButton(' + json.dumps(code) + ')')

        def click(unit):
            view.eval('onBoardClick(...' + json.dumps([unit.position.x, unit.position.y, {'id': unit.unit_id}]) + ')')

        def capture(label, *, code, target, ready):
            staged, selected, complete, highlights = json.loads(view.eval(
                'JSON.stringify([stagedOptionCode(), stagedOptionTargetId(), canCompleteTargetSelection(), '
                '[...currentPreview().secondaryCellKeys]])'))
            buttons = OptionButtons(view.eval('boardAlert.innerHTML')).disabled
            self.assertEqual((staged, selected, complete), (code, target, ready))
            states[label] = dict(option=staged, target=selected, ready=complete, highlights=highlights,
                                 displayed_disabled=[item for item, disabled in buttons.items() if disabled])
            return buttons

        def submit(expected):
            view.eval('confirmTarget()')
            messages = json.loads(view.eval('JSON.stringify(sent.splice(0))'))
            self.assertEqual(messages, [expected])
            action = battle.build_queued_action(messages[0])
            battle.perform_action(messages[0])
            for _ in range(12):
                if battle.pending_chain is None:
                    break
                battle.perform_action({'type': 'chain_skip'})
            self.assertIsNone(battle.pending_chain)
            self.assertIsNone(battle.pending_damage_choice)
            return action

        moon = select('moon_dark_side')
        self.assertCountEqual([record['code'] for record in moon['options']], ['人类', '兽人'])
        self.assertNotIn(off_line.unit_id, moon['options_by_target'])
        option('兽人')
        capture('moon-race-alone', code='兽人', target='', ready=False)
        click(off_line)
        capture('moon-off-line-ignored', code='兽人', target='', ready=False)
        click(beast)
        options = capture('moon-same-race-disabled', code='兽人', target=beast.unit_id, ready=False)
        self.assertTrue(options['兽人'])
        self.assertFalse(options['人类'])
        view.eval('confirmTarget()')
        self.assertEqual(view.eval('sent.length'), 0)
        click(human)
        options = capture('moon-different-race-enabled', code='兽人', target=human.unit_id, ready=True)
        self.assertFalse(options['兽人'])
        self.assertTrue(options['人类'])
        self.assertEqual(states['moon-different-race-enabled']['highlights'], ['3,5'])
        moon_payload = dict(type='skill', unit_id=penitent.unit_id, skill_code='moon_dark_side',
                            option_code='兽人', target_unit_id=human.unit_id)
        moon_action = submit(moon_payload)
        self.assertEqual(moon_action.target_unit_ids, [human.unit_id])
        self.assertEqual((human.race, human.player_id, human.total_shields(), human.current_hp,
                          penitent.get_skill('moon_dark_side').uses_this_battle),
                         ('兽人', 2, 0, initial_hp, 1))
        self.assertEqual(off_line.race, '人类')

        declaration = select('god_declaration')
        self.assertFalse(declaration['requires_unit'])
        available = capture('declaration-nothing-selected', code='', target='', ready=False)
        self.assertEqual({code.split('|')[1] for code in available}, {'attack', 'defense', 'speed', 'attack_range'})
        self.assertEqual(len(available), 16)
        view.eval('confirmTarget()')
        self.assertEqual(view.eval('sent.length'), 0)
        before = {unit.unit_id: unit.stat('speed') for unit in (human, beast, far_ally, penitent, off_line)}
        declaration_option = '兽人|speed|minus'
        option(declaration_option)
        capture('declaration-no-board-target-required', code=declaration_option, target='', ready=True)
        declaration_payload = dict(type='skill', unit_id=penitent.unit_id, skill_code='god_declaration',
                                   option_code=declaration_option)
        declaration_action = submit(declaration_payload)
        self.assertCountEqual(declaration_action.target_unit_ids, [unit.unit_id for unit in (human, beast, far_ally)])
        for unit in (human, beast, far_ally):
            self.assertEqual(unit.stat('speed'), max(1, before[unit.unit_id] - 2))
        for unit in (penitent, off_line):
            self.assertEqual(unit.stat('speed'), before[unit.unit_id])
        self.assertEqual((penitent.current_mana, penitent.get_skill('god_declaration').uses_this_turn),
                         (initial_mana, 1))
        atomic_json(Path('outcome.json'), dict(native_source_sha256=sources, stages=states,
                    submitted=[moon_payload, declaration_payload], moon_recipient=human.unit_id,
                    declaration_recipients=declaration_action.target_unit_ids,
                    speeds=dict(before=before, after={unit.unit_id: unit.stat('speed')
                                for unit in (human, beast, far_ally, penitent, off_line)})))
