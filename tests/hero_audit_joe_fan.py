"""R217 formal rectangular Feather Fan and native status boundaries."""

from unittest.mock import patch

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.skill_damage_catalog import skill_declares_damage


class JoeFanAudit(LucunChoices):
    code = 'joe_feather_fan'

    def fan(self, joe, x, y):
        return self.skill(joe, self.code, cells=[dict(x=cx, y=cy)
                          for cy in range(y, y + 7) for cx in range(x, x + 7)])

    def remote_shape_can_choose_useful_shifted_square_and_rejects_invalid_selections(self):
        joe, ally = [create_hero(code, 1) for code in ('excel_r217', 'bard')]
        enemy, reserve = [create_hero('bard', 2) for _ in range(2)]
        battle = self.board([(joe, 5, 5), (ally, 3, 5), (enemy, 12, 5), (reserve, 15, 15)],
                            (joe, enemy, ally, reserve), total=4)
        ally.add_status(StatModifierStatus('友方临时守', defense_delta=1, duration=2), source=ally)
        enemy.add_status(StatModifierStatus('敌方临时攻', attack_delta=2, duration=2), source=enemy)
        joe.current_mana = 0
        before = enemy.current_hp
        shifted = self.fan(joe, 7, 2)
        self.assertEqual((joe.name, joe.role, joe.attribute, joe.race, joe.level),
                         ('疾风鸟人。乔', '剑士', '风', '鸟人', 5))
        self.assertEqual((joe.stat('attack'), joe.stat('defense'), joe.stat('speed'),
                          joe.targeting_range(), joe.max_mana()), (3, 3, 4, 2, 4))
        self.assertEqual(set(joe.skill_map()), {'joe_feather_fan', 'joe_touchdown', 'pierce', 'rending', 'evasion'})
        self.assertFalse(skill_declares_damage(joe.get_skill(self.code)))
        queued = battle.build_queued_action(shifted)
        self.evidence(shifted=shifted, declared_cells=[cell.to_dict() for cell in queued.target_cells],
                      actual_target_ids=queued.target_unit_ids, intended_enemy=enemy.unit_id)
        self.assertEqual(queued.target_unit_ids, [enemy.unit_id])
        self.assertCountEqual([cell.to_dict() for cell in queued.target_cells], shifted['cells'])
        for invalid in (self.fan(joe, 8, 2), dict(shifted, cells=shifted['cells'][1:]), self.skill(joe, self.code)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(invalid)
        self.play(battle, shifted)
        self.assertEqual(enemy.current_hp, before)
        self.assertFalse(enemy.has_status('敌方临时攻'))
        self.assertTrue(ally.has_status('友方临时守'))
        self.assertEqual(joe.current_mana, 0)
        with self.assertRaises(core.ActionError):
            battle.perform_action(shifted)
        self.advance(battle, joe)
        enemy.add_status(StatModifierStatus('敌方临时攻', attack_delta=2, duration=2), source=enemy)
        self.play(battle, shifted)
        self.assertEqual(enemy.current_hp, before)
        self.assertFalse(enemy.has_status('敌方临时攻'))

    def feather_pierces_shields_without_damage_and_dispels_only_finite_statuses(self):
        joe, ally = [create_hero(code, 1) for code in ('excel_r217', 'bard')]
        enemy, immune = [create_hero('bard', 2) for _ in range(2)]
        battle = self.board([(joe, 5, 5), (ally, 7, 4), (enemy, 7, 5), (immune, 7, 6)],
                            (joe, enemy, ally, immune), total=4)
        joe.current_mana = 0
        joe.current_hp = joe.max_health = 8
        joe.base_stats.attack = 4
        joe.add_status(StatModifierStatus('自身临时攻', attack_delta=5, duration=2), source=joe)
        immune.magic_immunity = True
        for unit in (ally, enemy, immune):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense = 4
            unit.current_mana, unit.shields = 0, 1
            unit.add_status(StatModifierStatus('限时守', defense_delta=1, duration=2), source=unit)
            unit.add_status(StatModifierStatus('限时减速', speed_delta=-1, duration=2), source=unit)
            unit.add_status(StatModifierStatus('永久攻', attack_delta=1), source=unit)
        enemy.shields = 2
        with patch.object(core.Battle, 'resolve_damage', autospec=True,
                          side_effect=core.Battle.resolve_damage) as damage:
            self.play(battle, self.fan(joe, 2, 2))
        actual = [(unit.current_hp, unit.total_shields(), unit.has_status('限时守'),
                   unit.has_status('限时减速'), unit.has_status('永久攻')) for unit in (ally, enemy, immune)]
        self.evidence(order=['友方', '敌方', '魔免敌方'], actual=actual, caster_hp=joe.current_hp,
                      damage_calls=damage.call_count,
                      final_logs=battle.logs[-20:])
        damage.assert_not_called()
        self.assertIs(battle.current_turn_unit(), joe)
        self.assertEqual((joe.current_hp, joe.has_status('自身临时攻')), (8, False))
        self.assertEqual(actual, [(8, 0, False, False, True), (8, 1, False, False, True),
                                  (8, 1, True, True, True)])
