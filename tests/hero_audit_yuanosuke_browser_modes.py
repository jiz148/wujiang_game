"""R214 payment and independent direction from the real browser controls."""

import json
from pathlib import Path

from hero_audit_trident_input_edges import TridentInputEdges
from hero_audit_yuanosuke_wind import YuanosukeWindAudit, create_hero
from wujiang.tools.ai_stress import atomic_json


class YuanosukeBrowserModes(YuanosukeWindAudit):
    @staticmethod
    def browser_controls(actor):
        view, hashes = TridentInputEdges.browser_targeting(actor.unit_id)
        event_source = (Path(__file__).resolve().parents[1] / 'static/core/events.js').read_text(encoding='utf8')
        for name, first, last, field in (
            ('clickPayment', 'paymentButton', 'statButton', 'skillPayment'),
            ('clickDirection', 'cellDirectionCodeButton', 'reviveButton', 'cellDirectionCode'),
        ):
            handler = event_source[event_source.index(f'    const {first} ='):
                                   event_source.index(f'    const {last} =')]
            view.eval(f"function {name}(code) {{ const target = {{ closest: () => ({{dataset: {{{field}: code}}}}) }};"
                      + handler + '}')
        return view, hashes

    def browser_payment_precedes_wind_landing_and_the_separate_attack_direction(self):
        north, east = create_hero('bard', 2), create_hero('bard', 2)
        board, actor = self.wind_board((north, 7, 3), (east, 8, 4))
        view, hashes = self.browser_controls(actor)
        skill = actor.get_skill('wind_demon_cut')
        entry = board.skill_action_entry(actor, skill)
        self.assertEqual({option['code'] for option in entry['preview']['payment_options']}, {'paid', 'free'})
        view.eval('selectAction(...' + json.dumps([entry, actor.unit_id]) + ')')
        self.assertEqual(view.eval('currentPreview().cellKeys.size'), 0)
        view.eval('onBoardClick(7, 4, null); clickConfirm()')
        self.assertEqual(view.eval('submissions.length'), 0)
        view.eval("clickPayment('paid'); onBoardClick(7, 4, null); clickConfirm()")
        self.assertEqual(view.eval('submissions.length'), 0)
        view.eval("clickDirection('up'); onBoardClick(3, 8, null)")
        self.assertFalse(view.eval('canCompleteTargetSelection()'))
        view.eval("onBoardClick(7, 4, null); clickDirection('up')")
        self.assertTrue(view.eval("currentPreview().destinationCellKeys.has('7,3')"))
        self.assertFalse(view.eval("currentPreview().destinationCellKeys.has('8,4')"))
        self.assertTrue(view.eval('canCompleteTargetSelection()'))
        view.eval('clickConfirm()')
        action = json.loads(view.eval('JSON.stringify(submissions[0])'))
        self.assertEqual(action, self.skill(actor, skill.code, payment_code='paid', x=7, y=4, choice_code='up'))
        self.play(board, action)
        self.assertEqual((actor.position.to_dict(), actor.current_mana, skill.uses_this_turn),
                         (dict(x=7, y=4), 2, 1))
        self.assertLess(north.current_hp, 8)
        self.assertEqual(east.current_hp, 8)

        nearby = create_hero('bard', 2)
        rose_board, rose_actor = self.wind_board((nearby, 4, 4))
        rose_view, _ = self.browser_controls(rose_actor)
        rose = rose_actor.get_skill('rose_cut')
        rose_entry = rose_board.skill_action_entry(rose_actor, rose)
        self.assertFalse(rose_entry['preview']['requires_target'])
        rose_view.eval('selectAction(...' + json.dumps([rose_entry, rose_actor.unit_id]) + ')')
        rose_view.eval("clickPayment('free'); onBoardClick(4, 4, null)")
        self.assertEqual(rose_view.eval('submissions.length'), 0)
        self.assertTrue(rose_view.eval('canCompleteTargetSelection()'))
        rose_view.eval('clickConfirm()')
        rose_action = json.loads(rose_view.eval('JSON.stringify(submissions[0])'))
        self.assertEqual(rose_action, self.skill(rose_actor, rose.code, payment_code='free'))
        self.play(rose_board, rose_action)
        self.assertEqual((rose_actor.current_mana, rose.uses_this_turn), (3, 1))
        self.assertLess(nearby.current_hp, 8)
        atomic_json(Path('outcome.json'), dict(
            wind=dict(action=action, north_hp=north.current_hp, east_hp=east.current_hp),
            rose=dict(action=rose_action, remaining_hp=nearby.current_hp), source_sha256=hashes,
        ))
