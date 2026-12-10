"""R217 player targeting from authoritative action snapshots to live settlement."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_joe_storage import JoeStorageAudit, create_hero
from hero_audit_trident_input_edges import TridentInputEdges


class JoePlayerUIAudit(JoeStorageAudit):
    @staticmethod
    def action_entry(board, actor, code):
        return next(entry for entry in board.action_snapshot_for(actor)['actions'] if entry['code'] == code)

    @staticmethod
    def copied_skill_browser(board, joe):
        root = Path(__file__).resolve().parents[1] / 'static'
        view = quickjs.Context()
        hashes = {}

        def source(name):
            raw = (root / name).read_bytes()
            hashes[name] = sha256(raw).hexdigest()
            return raw.decode('utf-8')

        def evaluate_module(js):
            view.eval('\n'.join(line.removeprefix('export ') for line in js.splitlines()
                                if not line.startswith('import ')))

        view.eval("""
            const state = {selectedUnitId: null, selectedActionCode: "joe_touchdown",
                           mimicChoice: null, stagedPayload: null, battle: {board: {width: 20, height: 20}}};
            const submissions = [];
            let liveActions = [], liveUnits = [];
            const displayActions = () => liveActions;
            const unitById = id => liveUnits.find(unit => unit.id === id) || null;
            const unitOccupiedCells = unit => unit?.occupied_cells || [];
            const selectedUnit = () => unitById(state.selectedUnitId);
            const canInteract = () => true;
            const isGameOver = () => false;
            const isRespawnMode = () => false;
            const isChainMode = () => false;
            const isDamageChoiceMode = () => false;
            const tutorialState = () => null;
            const inspectBoardUnit = () => {};
            const explainInvalidBoardChoice = () => {};
            const render = () => {};
            const applyRoomPayload = () => {};
            const recordProductEvent = () => {};
            function clearActionSelection() {
                state.selectedActionCode = null;
                state.selectedActionSnapshot = null;
                state.stagedPayload = null;
                state.mimicChoice = null;
            }
            function fetchJson(path, options) {
                submissions.push({path, method: options.method, body: JSON.parse(options.body)});
                return {};
            }
            function loadBattle(actions, units, actor) {
                liveActions = actions;
                liveUnits = units;
                state.selectedUnitId = actor;
            }
        """)
        vfx = source('tactical/vfx.js')
        evaluate_module(vfx[vfx.index('export function actionByCode('):vfx.index('export function visualEvents(')])
        evaluate_module(source('tactical/targeting.js'))
        evaluate_module(source('tactical/board-input.js'))
        room = source('tactical/room-api.js')
        evaluate_module(room[room.index('export async function performAction('):
                             room.index('export async function toggleRoomReady(')])
        events = source('core/events.js')
        click = events[events.index('const mimicButton ='):events.index('const attackVariantButton =')]
        view.eval('function clickStoredButton(target) {' + click + '}')
        view.eval("""
            function chooseStored(source, code) {
                clickStoredButton({closest: selector => selector === "[data-mimic-source]" ?
                    {disabled: false, dataset: {mimicSource: source, mimicCode: code}} : null});
            }
            function clickKnownUnit(id) {
                const occupant = unitById(id);
                onBoardClick(occupant.position.x, occupant.position.y, occupant);
            }
        """)
        view.eval('loadBattle(...' + json.dumps([
            board.action_snapshot_for(joe)['actions'],
            [unit.to_public_dict(board) for unit in board.all_units()],
            joe.unit_id,
        ]) + ')')
        return view, hashes

    def captured_touchdown_uses_public_preview_and_submits_actual_browser_payload(self):
        joe, donor, recipient, enemy = (create_hero(code, side) for code, side in (
            ('excel_r217', 1), ('excel_r063', 1), ('bard', 1), ('bard', 2)))
        board = self.board([(joe, 5, 5), (donor, 4, 5), (recipient, 6, 5), (enemy, 12, 10)],
                           (donor, enemy, joe, recipient))
        joe.current_mana, donor.current_mana, recipient.current_mana = 2, 1, 0
        self.play(board, self.skill(donor, 'add_mana', target_unit_id=joe.unit_id))
        self.assertEqual((joe.current_mana, donor.current_mana, self.stored(joe).stored_code), (2, 0, 'add_mana'))
        self.advance(board, joe)
        self.assertEqual((joe.current_mana, donor.current_mana, recipient.current_mana), (2, 0, 0))
        entry = self.action_entry(board, joe, 'joe_touchdown')
        self.assertTrue(entry['available'], entry)
        selection = entry['preview']['selection']
        self.assertEqual(selection['mode'], 'mimic_skill')
        source, = selection['targets']
        inner, = source['skills']
        self.assertEqual((source['unit_id'], inner['code'], inner['action']['available']),
                         (donor.unit_id, 'add_mana', True))
        self.assertIn(recipient.unit_id, inner['action']['preview']['target_unit_ids'])
        self.assertNotIn(enemy.unit_id, inner['action']['preview']['target_unit_ids'])
        saved_mana_points = joe.mana_points
        self.save_board(board, joe, '从乔的正式行动快照点选实存加魔，对照范内友军和范外目标，回放浏览器实际提交的动作。')

        view, hashes = self.copied_skill_browser(board, joe)
        view.eval('chooseStored(...' + json.dumps([donor.unit_id, 'add_mana']) + ')')
        self.assertEqual(view.eval('submissions.length'), 0)
        ui_selection = json.loads(view.eval(
            'JSON.stringify([selectedAction().code, [...currentPreview().targetIds], '
            '[...currentPreview().cellKeys]])'))
        self.assertEqual(ui_selection[0], 'add_mana')
        self.assertIn(recipient.unit_id, ui_selection[1])
        self.assertIn('6,5', ui_selection[2])
        self.assertNotIn(enemy.unit_id, ui_selection[1])
        view.eval('clickKnownUnit(' + json.dumps(enemy.unit_id) + ')')
        self.assertEqual(view.eval('submissions.length'), 0)
        view.eval('clickKnownUnit(' + json.dumps(recipient.unit_id) + ')')
        submission, = json.loads(view.eval('JSON.stringify(submissions)'))
        self.assertEqual((submission['path'], submission['method']), ('/api/rooms/action', 'POST'))
        payload = submission['body']['action']
        self.assertEqual(payload, dict(type='skill', unit_id=joe.unit_id, skill_code='joe_touchdown',
                                       target_unit_id=donor.unit_id, mimic_skill_code='add_mana',
                                       copied_payload=dict(type='skill', unit_id=joe.unit_id, skill_code='add_mana',
                                                           target_unit_id=recipient.unit_id, x=6, y=5)))
        self.play(board, payload)
        after = dict(joe_mana=joe.current_mana, ally_mana=recipient.current_mana, donor_mana=donor.current_mana,
                     remaining_slot=self.stored(joe).stored_code, used=self.stored(joe).uses_this_turn,
                     extra_mana_points=joe.mana_points - saved_mana_points,
                     preview_stored_codes=self.visible_codes(board, joe))
        self.evidence(source_hashes=hashes, storage_preview=entry, browser_selection=ui_selection,
                      enemy_click_submissions=0, browser_post=submission, after=after)
        self.assertEqual(after, dict(joe_mana=1, ally_mana=1, donor_mana=0, remaining_slot=None, used=1,
                                     extra_mana_points=0, preview_stored_codes=[]))

    def native_pierce_browser_selects_complete_interior_and_clipped_edge_from_live_preview(self):
        joe = create_hero('excel_r217', 1)
        near, far, edge = (create_hero('bard', 2) for _ in range(3))
        board = self.board([(joe, 1, 5), (near, 2, 5), (far, 3, 5), (edge, 0, 5)],
                           (joe, near, far, edge), total=4)
        joe.current_mana = 4
        for unit in (near, far, edge):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense, unit.current_mana = 3, 0
        view, hashes = TridentInputEdges.browser_targeting(joe.unit_id)
        observations = {}

        def select():
            entry = self.action_entry(board, joe, 'pierce')
            self.assertTrue(entry['available'], entry)
            self.assertEqual(entry['preview']['selection']['mode'], 'pattern_cells')
            view.eval('selectAction(...' + json.dumps([entry, joe.unit_id]) + ')')

        def click(target):
            view.eval('onBoardClick(...' + json.dumps([
                target.position.x, target.position.y, {'id': target.unit_id},
            ]) + ')')
            return json.loads(view.eval('JSON.stringify([stagedPatternCells(), '
                                        '[...currentPreview().secondaryCellKeys], canCompleteTargetSelection()])'))

        select()
        observations['partial_inside'] = click(near)
        self.assertEqual(observations['partial_inside'], [[{'x': 2, 'y': 5}], ['2,5'], False])
        view.eval('clickConfirm()')
        self.assertEqual(view.eval('submissions.length'), 0)
        observations['full_inside'] = click(far)
        self.assertEqual(observations['full_inside'], [[{'x': 2, 'y': 5}, {'x': 3, 'y': 5}], ['2,5', '3,5'], True])
        view.eval('clickConfirm()')
        full, = json.loads(view.eval('JSON.stringify(submissions)'))
        self.assertEqual(full, self.skill(joe, 'pierce', cells=[{'x': 2, 'y': 5}, {'x': 3, 'y': 5}]))
        self.play(board, full)
        self.assertEqual((near.current_hp, far.current_hp, edge.current_hp, joe.current_mana), (7.5, 7.5, 8, 2.5))

        select()
        observations['clipped_edge'] = click(edge)
        self.assertEqual(observations['clipped_edge'], [[{'x': 0, 'y': 5}], ['0,5'], True])
        view.eval('clickConfirm()')
        _, clipped = json.loads(view.eval('JSON.stringify(submissions)'))
        self.assertEqual(clipped, self.skill(joe, 'pierce', cells=[{'x': 0, 'y': 5}]))
        self.play(board, clipped)
        actual = dict(hp=[unit.current_hp for unit in (near, far, edge)], mana=joe.current_mana,
                      uses=joe.get_skill('pierce').uses_this_turn)
        self.evidence(source_hashes=hashes, browser_clicks=observations, declarations=[full, clipped], actual=actual)
        self.assertEqual(actual, dict(hp=[7.5, 7.5, 7.5], mana=1, uses=2))
