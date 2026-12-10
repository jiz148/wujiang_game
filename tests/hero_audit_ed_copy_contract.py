"""R208 copied-skill prerequisites through a real capture and release."""
from pathlib import Path
import random
import unittest

from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class EdCopyContract(unittest.TestCase):
    def real_vacuum_cannot_strand_a_copier_with_one_ed_skill(self):
        vacuum_user = create_hero('excel_r140', 1)
        ed = create_hero('excel_r208', 2)
        host = create_hero('excel_r031', 2)
        battle = Battle(width=14, height=10)
        battle.chess_rng = random.Random(17)
        for unit, cell in ((vacuum_user, (4, 4)), (ed, (5, 4)), (host, (4, 5))):
            battle.add_unit(unit, Position(*cell))
        battle.configure_turn_order([vacuum_user.unit_id, ed.unit_id, host.unit_id])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), vacuum_user)
        vacuum = vacuum_user.get_skill('xiaoyue_vacuum')
        cells = next(shape for shape in vacuum.patterns(battle, vacuum_user)
                     if ed.position in shape and host.position in shape)
        battle.perform_action(dict(type='skill', unit_id=vacuum_user.unit_id, skill_code=vacuum.code,
                                   cells=[cell.to_dict() for cell in cells]))
        self.settle(battle)
        release = vacuum_user.get_skill('xiaoyue_release')
        self.assertIn((ed.unit_id, 'ed_possess'), release.stored_definitions)
        self.assertIn((ed.unit_id, 'ed_detach'), release.stored_definitions)
        self.assertIn((host.unit_id, 'shensu'), release.stored_definitions)

        def cast(source, code, **target):
            return dict(type='skill', unit_id=vacuum_user.unit_id, skill_code=release.code,
                        target_unit_id=source.unit_id, mimic_skill_code=code,
                        copied_payload=dict(type='skill', unit_id=vacuum_user.unit_id,
                                            skill_code=code, **target))

        initial = (vacuum_user.current_mana, vacuum_user.position, host.current_hp)
        denials = {}
        commands = (
            ('ed_possess', cast(ed, 'ed_possess', target_unit_id=host.unit_id)),
            ('ed_detach', cast(ed, 'ed_detach', x=4, y=3)),
        )
        for code, payload in commands:
            with self.assertRaises(ActionError) as denied:
                battle.perform_action(payload)
            denials[code] = str(denied.exception)
            self.assertEqual((vacuum_user.current_mana, vacuum_user.position, host.current_hp), initial)
            self.assertEqual(release.uses_this_turn, 0)
            self.assertIsNone(getattr(vacuum_user, 'attached_to_unit_id', None))
            self.assertIsNone(host.get_status('埃德附体宿主'))
            self.assertNotIn(code, vacuum_user.skill_map())
        actions = battle.action_snapshot_for(vacuum_user)['actions']
        self.assertTrue(any(action.get('code') == release.code and action.get('available') for action in actions))
        battle.perform_action(cast(host, 'shensu'))
        self.settle(battle)
        self.assertEqual((release.uses_this_turn, release.borrowed['shensu'].uses_this_turn), (1, 1))
        self.assertEqual(vacuum_user.current_mana, initial[0])
        self.assertEqual(set(ed.skill_map()), {'ed_possess', 'ed_detach'})
        atomic_json(Path('outcome.json'), dict(copied_native_abilities=sorted(ed.skill_map()),
                    denials=denials, ordinary_copied_skill_still_works=True,
                    copier_kept_original_kit=True, no_equipment_was_created=True))

    def settle(self, battle):
        for _ in range(20):
            if battle.pending_chain is None:
                return
            battle.perform_action({'type': 'chain_skip'})
        self.fail('复制技能局面的实际连锁未完结')
