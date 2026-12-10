"""R216 roster identity and paid weather effects on ordinary magic immunity."""

from hero_audit_frost_dragon_edges import FrostDragonEdges
from wujiang.tactical.heroes.registry import create_hero


class FrostWeatherImmunity(FrostDragonEdges):
    def frost_taxes_magic_immune_nonice_without_changing_mana_or_capacity(self):
        immune = create_hero('bard', 2)
        ordinary = create_hero('bard', 2)
        battle, dragon = self.board((immune, (10, 4)), (ordinary, (12, 4)))
        identity = (dragon.name, dragon.role, dragon.attribute, dragon.race)
        self.assertEqual(identity, ('青冰白玉龙', '法师', '冰', '古龙'))
        immune.magic_immunity = True
        self.assertFalse(immune.direct_effects_blocked())
        for target in (immune, ordinary):
            target.current_mana = 2

        def resources(target):
            skill = target.get_skill('defend_twice')
            return (target.stat('speed'), target.current_mana, target.max_mana(),
                    skill.mana_cost_for_payload(battle, target, {}))

        before = [resources(target) for target in (immune, ordinary)]
        self.play(battle, self.skill(dragon, 'frost_weather'))
        self.assertTrue(battle.has_weather('寒霜'))
        after = [resources(target) for target in (immune, ordinary)]
        self.assertEqual(after, [(speed - 1, mana, cap, fee + 1) for speed, mana, cap, fee in before])
        self.advance(battle, immune)
        before_payment, guard = immune.current_mana, immune.stat('defense')
        self.play(battle, self.skill(immune, 'defend_twice', target_unit_id=immune.unit_id))
        paid = before_payment - immune.current_mana
        self.assertEqual((paid, immune.stat('defense') - guard), (2, 1))
        self.evidence(actual_roster_identity=identity, tested_units=['魔免非冰', '普通非冰'],
                      columns=['速度', '当前魔', '魔上限', '守×2费用'], clear=before, frost=after,
                      actual_magic_immune_payment=paid)
