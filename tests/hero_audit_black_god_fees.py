"""R164 rejects unpaid skills at their normal action and chain entries."""

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class BlackGodFeeAudit(GreatGodChoices):
    def unaffordable_pierce_split_and_evasion_do_not_reserve_uses(self):
        actor, enemy = (create_hero('excel_r164', side) for side in (1, 2))
        battle = core.Battle(width=10, height=10)
        battle.add_unit(actor, core.Position(4, 4))
        battle.add_unit(enemy, core.Position(5, 4))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_battle()
        actor.current_mana = 1
        split = actor.get_skill('black_god_split')
        cells = [cell.to_dict() for cell in split.legal_destinations(battle, actor)[:6]]
        for code, targets in ((split.code, cells), ('pierce', [dict(x=5, y=4), dict(x=6, y=4)])):
            action = dict(type='skill', unit_id=actor.unit_id, skill_code=code, cells=targets)
            with self.assertRaisesRegex(core.ActionError, '魔力不足'):
                battle.perform_action(action)
            self.assertEqual((actor.current_mana, actor.get_skill(code).uses_this_turn), (1, 0))
        actor.current_mana = 0.25
        battle.perform_action({'type': 'end_turn'})
        battle.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=actor.unit_id))
        if battle.pending_chain is not None:
            with self.assertRaises(core.ActionError):
                battle.perform_action(dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion', x=4, y=5))
        self.settle(battle)
        self.assertLess(actor.current_hp, actor.max_health)
        self.assertEqual((actor.current_mana, actor.position, actor.get_skill('evasion').uses_this_battle),
                         (0.25, core.Position(4, 4), 0))
