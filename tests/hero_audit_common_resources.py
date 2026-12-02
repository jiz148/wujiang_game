"""Exercise the shared resource skills and machine gun through official declarations."""
from hero_audit_opportunities import DirectedBattle
from wujiang.tactical.heroes.registry import create_hero


class CommonResources(DirectedBattle):
    def nearest_cells(self, battle, actor, unit):
        return list(dict.fromkeys(
            cell for occupied in battle.unit_cells(actor) for cell in battle.neighbors(occupied)
            if battle.can_place_unit(unit, cell, ignore=unit)))

    def drain(self):
        battle, actor, enemy = self.duel()
        cells = self.nearest_cells(battle, actor, enemy)
        if not cells or actor.max_mana() < 1:
            self.skipTest('无法布置范内目标，或本体无法容纳一魔')
        enemy.position = cells[0]
        enemy.base_stats.mana, enemy.current_mana = 2, 1.5
        actor.current_mana = actor.max_mana() - 1
        hp, mana = enemy.current_hp, actor.current_mana
        payload = dict(type='skill', unit_id=actor.unit_id, skill_code='drain_mana',
                       target_unit_id=enemy.unit_id, **enemy.position.to_dict())
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(enemy.current_mana, .5)
        self.assertEqual(actor.current_mana, mana + 1)
        self.assertEqual(enemy.current_hp, hp)
        self.assertFalse(actor.get_skill('drain_mana').can_use(battle, actor, payload)[0])

    def recover(self):
        battle, actor, enemy = self.duel()
        ally = create_hero('elite_soldier', 1)
        cells = self.nearest_cells(battle, actor, enemy)
        if len(cells) < 2 or actor.max_mana() < 2:
            self.skipTest('当前身体周围放不下两个目标，或施术者没有两魔容量')
        enemy.position = cells[0]
        battle.add_unit(ally, cells[1])
        actor.current_mana = 2
        ally.base_stats.mana, ally.current_mana = 2, 0
        enemy.base_stats.mana, enemy.current_mana = 2, 1.5
        for target in (ally, enemy):
            battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='recover_mana',
                                       target_unit_id=target.unit_id, **target.position.to_dict()))
            self.settle(battle)
        self.assertEqual(ally.current_mana, 1)
        self.assertEqual(enemy.current_mana, 2)
        self.assertEqual(actor.current_mana, 0)

    def machine_gun(self):
        battle, actor, enemy = self.duel()
        ally = create_hero('elite_soldier', 1)
        skill = actor.get_skill('machine_gun')
        cells = next((line for line in skill.patterns(battle, actor) if len(line) == 3
                      and battle.can_place_unit(enemy, line[0], ignore=enemy)
                      and battle.can_place_unit(ally, line[1])), None)
        if cells is None:
            self.skipTest('当前武将不能选择一段可容纳敌我的三格射线')
        enemy.position = cells[0]
        battle.add_unit(ally, cells[1])
        for target in (ally, enemy):
            target.base_stats.defense = 1
            target.max_health = target.current_hp = 4
        mana = actor.current_mana
        payload = dict(type='skill', unit_id=actor.unit_id, skill_code=skill.code,
                       cells=[c.to_dict() for c in cells])
        battle.perform_action(payload)
        self.settle(battle)
        self.assertLess(enemy.current_hp, 4)
        self.assertLess(ally.current_hp, 4)
        self.assertEqual(actor.current_mana, mana)
        self.assertEqual(skill.uses_this_turn, 1)
        self.assertFalse(skill.can_use(battle, actor, payload)[0])
