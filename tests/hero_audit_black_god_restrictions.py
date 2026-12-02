"""R164 clone-only skill authorization and independent move restrictions."""

from pathlib import Path
from random import Random

from hero_audit_black_god_refund import BlackGodRefundAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BlackGodRestrictionAudit(BlackGodRefundAudit):
    def clone_trait_lock_removes_drain_but_leaves_personal_movement(self):
        actor = create_hero('excel_r164', 1)
        enemy = create_hero('bard', 2)
        battle = core.Battle(width=12, height=10)
        battle.chess_rng = Random(self.audit_spec['seed'])
        battle.add_unit(actor, core.Position(4, 5))
        battle.add_unit(enemy, core.Position(7, 5))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_battle()
        clones = self.summon(battle, actor, [(6, 5), (5, 4), (5, 6), (3, 4), (3, 6), (4, 7)])
        locked, other = clones[6, 5], clones[5, 6]
        self.advance(battle, actor)
        enemy.current_mana = 3
        own_lock = core.StatusEffect('特性封锁')
        own_lock.suppresses_innate_traits = True
        own_lock.is_skill_effect = False
        locked.add_status(own_lock, source=enemy)
        self.assertTrue(locked.alive and locked.innate_traits_suppressed())
        drain = dict(type='skill', unit_id=locked.unit_id, target_unit_id=enemy.unit_id, skill_code='drain_mana')
        with self.assertRaises(core.ActionError):
            battle.perform_action(drain)
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='attack', unit_id=locked.unit_id, target_unit_id=enemy.unit_id))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(drain, skill_code='pierce', cells=[dict(x=7, y=5), dict(x=8, y=5)]))
        self.assertEqual((enemy.current_mana, locked.get_skill('drain_mana').uses_this_turn), (3, 0))

        for clone, coords in ((locked, (6, 4)), (other, (6, 6))):
            battle.perform_action(dict(type='move', unit_id=clone.unit_id, x=coords[0], y=coords[1]))
            self.settle(battle)
            self.assertEqual((clone.position, clone.normal_move_actions_used), (core.Position(*coords), 1))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=locked.unit_id, x=6, y=5))
        before = locked.current_mana
        locked.remove_status(own_lock, battle)
        battle.perform_action(drain)
        self.settle(battle)
        self.assertEqual((enemy.current_mana, locked.current_mana, locked.get_skill('drain_mana').uses_this_turn),
                         (2, before + 1, 1))
        atomic_json(Path('outcome.json'), dict(locked=locked.unit_id, other=other.unit_id,
                                               after_unlock=locked.current_mana, enemy_mana=enemy.current_mana))
