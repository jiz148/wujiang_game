"""Arrow King's Binding Shot on formal rule and full standard-AI boards."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ArrowBindingAudit(MirrorCommonAudit):
    @staticmethod
    def cast(source, target):
        return dict(type='skill', unit_id=source.unit_id, skill_code='binding_shot', target_unit_id=target.unit_id)

    def standard_binds_two_enemies_instead_of_a_short_or_friendly_lock(self):
        actor, long, anchor, short, friendly_trap, friend = (create_hero(code, side) for code, side in (
            ('excel_r167', 1), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 1)))
        battle = self.make_board([(actor, 5, 5), (long, 7, 5), (anchor, 9, 5), (short, 3, 3),
                                  (friendly_trap, 5, 2), (friend, 5, 0)], (actor, long))
        actor.get_skill('arrow_rain').cooldown_remaining = 2
        actor.cannot_attack = actor.cannot_move = True
        for unit in (long, anchor, short, friendly_trap, friend):
            unit.current_hp = unit.max_health = 8
            unit.shields = 0
        long.shields = 1
        candidates = dict(long=self.cast(actor, long), short=self.cast(actor, short),
                          friendly_trap=self.cast(actor, friendly_trap))
        self.save_board(battle, actor, '同盘可封两个敌人、只封一敌下轮或连自己友军锁三轮')

        def outcome(world, action):
            self.play(world, action)
            state = {}
            for label, piece in [('long', long), ('anchor', anchor), ('short', short),
                                 ('friendly_trap', friendly_trap), ('friend', friend)]:
                unit = world.get_unit(piece.unit_id)
                lock = unit.get_status('束缚击封锁')
                self.assertEqual(unit.current_hp, 8)
                state[label] = [lock.duration if lock else 0, unit.cannot_move, unit.total_shields()]
            return state

        pair = outcome(battle, candidates['long'])
        self.assertEqual((pair['long'], pair['anchor'], pair['friend']), ([3, True, 0], [3, True, 0], [0, False, 0]))
        brief = outcome(self.restore(), candidates['short'])
        self.assertEqual((brief['short'], brief['anchor']), ([1, True, 0], [0, False, 0]))
        costly = outcome(self.restore(), candidates['friendly_trap'])
        self.assertEqual((costly['friendly_trap'], costly['friend']), ([3, True, 0], [3, True, 0]))
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(manual=candidates, pair=pair, short=brief, friendly_trap=costly, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((chosen.get('skill_code'), chosen.get('target_unit_id')), ('binding_shot', long.unit_id))
        settled = outcome(standard, chosen)
        self.assertEqual(settled, pair)
        atomic_json(Path('outcome.json'), record | {'standard_settled': settled})

    def anchored_cooldown_and_recipient_turns_are_independent(self):
        actor, victim, anchor, friendly = (create_hero(code, side) for code, side in (
            ('excel_r167', 1), ('bard', 2), ('bard', 2), ('bard', 1)))
        battle = self.make_board([(actor, 5, 5), (victim, 7, 5), (anchor, 9, 5), (friendly, 5, 8)],
                                 (actor, victim, friendly, anchor))
        victim.current_hp, victim.current_mana = 3, 4
        skill = actor.get_skill('binding_shot')
        cast = self.cast(actor, victim)
        initial_mana = actor.current_mana
        self.play(battle, cast)
        self.assertEqual((actor.current_mana, skill.cooldown_remaining), (initial_mana, 3))
        self.assertEqual((victim.get_status('束缚击封锁').duration, anchor.get_status('束缚击封锁').duration), (3, 3))
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), victim)
        self.assertEqual(skill.cooldown_remaining, 2)
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=victim.unit_id, x=7, y=4))
        heal = self.skill(victim, 'heal', target_unit_id=victim.unit_id)
        with self.assertRaisesRegex(core.ActionError, '束缚击'):
            battle.perform_action(heal)
        attack = dict(type='attack', unit_id=victim.unit_id, target_unit_id=actor.unit_id)
        self.play(battle, attack)
        self.assertEqual(victim.attacks_used, 1)
        self.play(battle, {'type': 'end_turn'})
        self.assertEqual((victim.get_status('束缚击封锁').duration, anchor.get_status('束缚击封锁').duration,
                          skill.cooldown_remaining), (2, 3, 2))
        self.advance(battle, actor)
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        self.advance(battle, actor)
        self.assertEqual((victim.get_status('束缚击封锁').duration, anchor.get_status('束缚击封锁').duration,
                          skill.cooldown_remaining), (1, 1, 1))
        self.advance(battle, actor)
        self.assertEqual(skill.cooldown_remaining, 0)
        self.assertTrue(all(not unit.has_status('束缚击封锁') and not unit.cannot_move for unit in (victim, anchor)))
        self.play(battle, cast)
        self.assertEqual((skill.cooldown_remaining, skill.uses_this_battle), (3, 2))
        atomic_json(Path('outcome.json'), dict(cast=cast, ordinary_attack=attack, last_cooldown=skill.cooldown_remaining,
                    total_casts=skill.uses_this_battle, recipient_duration=victim.get_status('束缚击封锁').duration))
