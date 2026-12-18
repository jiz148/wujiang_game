"""Raider turn limits and ways to avoid the delayed punishment."""

from hero_audit_raider import RaiderAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import AttackCountTrait
from wujiang.tactical.heroes.registry import create_hero


class RaiderBoundaryAudit(RaiderAudit):
    def dust_once_each_turn(self):
        battle, raider, target = self.board(wager=False)
        target.current_hp = 8
        target.base_stats.defense = 5
        target.shields = 1
        skill = raider.get_skill('raider_dust_claw')
        cast = self.dust(raider, (5, 4), (6, 4))
        for invalid in (self.dust(raider, (5, 4)), self.dust(raider, (5, 4), (7, 4)),
                        self.dust(raider, (6, 4), (7, 4))):
            with self.assertRaises(core.ActionError):
                battle.perform_action(invalid)
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual((target.current_hp, target.shields, raider.current_mana), (8, 0, 4))
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        self.assertEqual((target.current_hp, skill.uses_this_turn), (8, 1))
        self.end_turns(battle, 2)
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual((target.current_hp, skill.uses_this_turn, raider.current_mana), (7.75, 1, 4))

    def evasion_twice_at_edge(self):
        battle = core.Battle(width=10, height=10)
        enemy, raider = create_hero('excel_r031', 2), create_hero('excel_r145', 1)
        enemy.base_stats.attack = 7
        enemy.base_stats.attack_range = 4
        enemy.traits.append(AttackCountTrait(3).bind(enemy))
        battle.add_unit(enemy, core.Position(3, 4))
        battle.add_unit(raider, core.Position(0, 4))
        battle.configure_turn_order([enemy.unit_id, raider.unit_id])
        battle.start_battle()
        raider.max_health = raider.current_hp = 8
        raider.current_mana = 2
        skill = raider.get_skill('evasion')
        self.assertEqual(skill.chain_speed, 2)
        incoming = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=raider.unit_id)
        for index, x in enumerate((1, 0), start=1):
            battle.perform_action(incoming)
            self.assertIsNotNone(battle.pending_chain)
            self.assertEqual(battle.pending_chain.current_unit_id(), raider.unit_id)
            battle.perform_action(dict(type='chain_react', unit_id=raider.unit_id, action_code='evasion', x=x, y=4))
            self.settle(battle)
            self.assertEqual((raider.current_hp, raider.current_mana), (8, 2 - index * 0.5))
            self.assertEqual(raider.position, core.Position(x, 4))
        battle.perform_action(incoming)
        self.assertNotIn('evasion', [option['action_code'] for option in battle.reaction_snapshot_for(raider)['actions']])
        self.settle(battle)
        self.assertLess(raider.current_hp, 8)
        self.assertEqual((raider.current_mana, skill.uses_this_turn), (1, 2))

    def wager_correct_or_target_gone(self):
        for leaves in (False, True):
            with self.subTest(target_leaves=leaves):
                battle, raider, target = self.board(wager=True)
                cast = self.targeted(raider, 'raider_sphinx_claw', target)
                battle.perform_action(cast)
                while battle.pending_chain is not None and battle.pending_damage_choice is None:
                    battle.perform_action({'type': 'chain_skip'})
                self.assertEqual(battle.pending_damage_choice['unit_id'], target.unit_id)
                choice = dict(type='damage_choice', unit_id=target.unit_id, target_unit_id='0' if leaves else '4')
                battle.perform_action(choice)
                self.settle(battle)
                self.assertTrue(raider.has_status('斯芬克斯之爪预言'))
                self.end_turns(battle, 2)
                self.assertIs(battle.current_turn_unit(), raider)
                if leaves:
                    battle.resolve_damage(core.DamageContext(source=None, target=target, attack_power=0,
                        raw_damage=99, is_skill=False, from_field_effect=True, ignore_shield=True,
                        ignore_magic_immunity=True, action_name='受体离场对照'))
                    self.assertFalse(target.alive)
                before = (target.current_hp, target.current_mana)
                battle.perform_action({'type': 'end_turn'})
                self.assertIsNone(battle.pending_chain)
                self.assertFalse(raider.has_status('斯芬克斯之爪预言'))
                self.assertEqual((target.current_hp, target.current_mana), before)

    def wager_source_destroyed(self):
        battle, raider, target = self.board(wager=True)
        battle.perform_action(self.targeted(raider, 'raider_sphinx_claw', target))
        while battle.pending_chain is not None and battle.pending_damage_choice is None:
            battle.perform_action({'type': 'chain_skip'})
        self.assertEqual(battle.pending_damage_choice['unit_id'], target.unit_id)
        battle.perform_action(dict(type='damage_choice', unit_id=target.unit_id, target_unit_id='0'))
        self.settle(battle)
        self.assertTrue(raider.has_status('斯芬克斯之爪预言'))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.resolve_damage(core.DamageContext(source=target, target=raider, attack_power=0,
            raw_damage=99, is_skill=False, from_field_effect=True, ignore_shield=True,
            action_name='预言来源离场对照'))
        self.assertFalse(raider.alive)
        before = (target.current_hp, target.current_mana)
        for _ in range(3):
            battle.perform_action({'type': 'end_turn'})
            self.assertIsNone(battle.pending_chain)
            self.assertEqual((target.current_hp, target.current_mana), before)

    def attacking_skill_breaks_stealth(self):
        battle, raider, target = self.board(wager=False)
        target.current_hp = 8
        target.base_stats.defense = 5
        battle.perform_action(dict(type='skill', unit_id=raider.unit_id, skill_code='stealth'))
        self.settle(battle)
        self.assertTrue(raider.is_stealthed())
        battle.perform_action(self.dust(raider, (5, 4), (6, 4)))
        self.settle(battle)
        self.assertEqual(target.current_hp, 7.75)
        self.assertFalse(raider.is_stealthed())

    def end_turns(self, battle, count):
        for _ in range(count):
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
