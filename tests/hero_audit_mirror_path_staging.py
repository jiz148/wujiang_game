"""R165 player clicks deliver an ordered path to actual mirror settlement."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_mirror_movement import MirrorMovementAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MirrorPathStagingAudit(MirrorMovementAudit):
    def clicked_bend_reaches_authoritative_mirror_movement(self):
        mage = create_hero('excel_r165', 1)
        recipient = create_hero('elite_soldier', 2)
        battle = core.Battle(width=12, height=10)
        battle.add_unit(mage, core.Position(3, 3))
        battle.add_unit(recipient, core.Position(9, 5))
        battle.blocked_cells.add((10, 6))
        battle.configure_turn_order([mage.unit_id, recipient.unit_id])
        battle.start_battle()
        self.play(battle, self.cast(mage, recipient))
        snapshot = battle.to_public_dict()
        snapshot['active_units'] = [dict(unit_id=mage.unit_id, actions=battle.action_snapshot_for(mage))]
        view = quickjs.Context()
        view.eval('const state = ' + json.dumps(dict(
            battle=snapshot, room={'viewer_player_id': 1}, screen='battle',
            selectedUnitId=mage.unit_id, selectedActionCode='move', stagedPayload=None,
        )) + ';')
        view.eval('''
          const ui = {boardDragSuppressUntil: 0};
          const sent = [], listeners = new Map();
          const noop = () => {};
          class Element {
            constructor(x, y) { this.dataset = {x: String(x), y: String(y)}; }
            closest(selector) { return selector === '.cell' ? this : null; }
          }
          const $ = id => ({
            addEventListener: (type, callback) => listeners.set(`${id}:${type}`, callback),
            contains: node => node instanceof Element,
          });
          const document = {addEventListener: noop, querySelector: () => null, querySelectorAll: () => []};
          const window = {addEventListener: noop};
          const performAction = payload => sent.push(payload);
          const render = noop;
          function clickCell(x, y) { listeners.get('board:click')({target: new Element(x, y)}); }
          function confirmPath() { listeners.get('complete-targeting:click')(); }
          for (const name of [
            'bindAutoChessEvents', 'openStrategyCampaignCreator', 'joinStrategyCampaignByCode',
            'exitStrategyCampaignView', 'advanceStrategyMonth', 'startTutorialBattle',
            'resumeTutorialBattle', 'retryTutorialStep', 'exitTutorial', 'confirmProfile',
            'closeProfileModal', 'openModePicker', 'closeModePicker', 'leaveRoom', 'deleteRoom',
            'startRoomBattle', 'toggleRoomReady', 'copyInviteLink', 'returnToStrategyCampaign',
            'restartFromGameOver', 'surrenderBattle', 'openRoomSetup', 'closeRoomSetup',
            'confirmRoomSetup', 'openAutoConfigure', 'closeAutoConfigure', 'confirmAutoConfigure',
            'closeHeroPicker', 'closeHeroDetail',
          ]) globalThis[name] = noop;
        ''')
        static = Path(__file__).resolve().parents[1] / 'static'
        sources = {}
        for filename in ('core/net.js', 'tactical/vfx.js', 'tactical/targeting.js',
                         'tactical/board-input.js', 'core/events.js'):
            source = (static / filename).read_bytes()
            sources[filename] = sha256(source).hexdigest()
            view.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                                if not line.startswith('import ')))
        view.eval('bindEvents(); confirmPath();')
        self.assertEqual(view.eval('sent.length'), 0)

        view.eval('clickCell(4, 3);')
        first = json.loads(view.eval('JSON.stringify(stagedMovePath())'))
        self.assertEqual(first, [dict(x=4, y=3)])
        self.assertEqual(view.eval('sent.length'), 0)
        view.eval('clickCell(4, 4);')
        self.assertEqual(view.eval('sent.length'), 0)
        highlighted = json.loads(view.eval('JSON.stringify([...currentPreview().secondaryCellKeys])'))
        self.assertEqual(highlighted, ['4,3', '4,4'])
        view.eval('confirmPath();')
        payloads = json.loads(view.eval('JSON.stringify(sent)'))
        route = [dict(x=4, y=3), dict(x=4, y=4)]
        self.assertEqual(payloads, [dict(type='move', unit_id=mage.unit_id, x=4, y=4, path=route)])
        declared = battle.build_queued_action(payloads[0])
        self.assertEqual(declared.payload['path'], route)

        self.play(battle, payloads[0])
        positions = [unit.position.to_dict() for unit in (mage, recipient)]
        atomic_json(Path('outcome.json'), dict(source_files=sources, highlights=highlighted,
                    emitted=payloads[0], declared_path=declared.payload['path'], positions=positions))
        self.assertEqual(positions, [dict(x=4, y=4), dict(x=10, y=5)])
        self.assertEqual((mage.normal_move_actions_used, recipient.normal_move_actions_used), (1, 0))
