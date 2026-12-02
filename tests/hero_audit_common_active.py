"""Common skill clauses exercised on each focus hero with the registered shared implementation."""
from hero_audit_opportunities import DirectedBattle
from wujiang.tactical.engine.core import ActionError


class CommonActive(DirectedBattle):
    def leap(self):
        battle, actor, _ = self.duel()
        skill = self.audit_spec['skill']
        occupied = set(battle.unit_cells(actor))
        for dx, dy in ((1,0), (-1,0), (0,1), (0,-1), (1,1), (-1,-1), (-1,1), (1,-1)):
            near = actor.position.offset(2 * dx, 2 * dy)
            far = actor.position.offset(3 * dx, 3 * dy)
            if near not in occupied and all(battle.can_place_unit(actor, p) for p in (near, far)):
                break
        else:
            self.skipTest('没有同时提供两格及三格合法落点的直线')
        payload = dict(type='skill', unit_id=actor.unit_id, skill_code=skill)
        mana, origin = actor.current_mana, actor.position
        if not actor.get_skill(skill).can_use(battle, actor, payload | far.to_dict())[0]:
            self.skipTest('三格落点在此武将当前形态下不可用')
        with self.assertRaises(ActionError):
            battle.perform_action(payload | near.to_dict())
        self.assertEqual((actor.current_mana, actor.position), (mana, origin))
        battle.perform_action(payload | far.to_dict())
        self.settle(battle)
        self.assertEqual(actor.position, far)
        self.assertEqual(actor.current_mana, mana - 1)
        self.assertEqual(actor.get_skill(skill).uses_this_turn, 1)

    def harden(self):
        battle, actor, _ = self.duel()
        payload = dict(type='skill', unit_id=actor.unit_id, skill_code='harden')
        if not actor.get_skill('harden').can_use(battle, actor, payload)[0]:
            self.skipTest('起始局面无法使用变硬')
        mana, defense = actor.current_mana, actor.stat('defense')
        battle.perform_action(payload)
        self.assertEqual(actor.current_mana, mana - 1)
        self.assertEqual(actor.stat('defense'), defense + 1)
        self.assertTrue(actor.has_status('变硬'))
        with self.assertRaises(ActionError):
            battle.perform_action(payload)
        self.assertEqual(actor.stat('defense'), defense + 1)
        self.assertEqual(actor.current_mana, mana - 1)

    def pierce(self):
        from wujiang.tactical.heroes.registry import create_hero
        battle, actor, first = self.duel()
        second = create_hero('elite_soldier', first.player_id)
        cells = None
        for origin in battle.unit_cells(actor):
            for dx, dy in ((1,0), (-1,0), (0,1), (0,-1)):
                near, far = origin.offset(dx, dy), origin.offset(2 * dx, 2 * dy)
                if battle.can_place_unit(first, near) and battle.can_place_unit(second, far):
                    cells = [near, far]
                    break
            if cells:
                break
        if cells is None:
            self.skipTest('武将身体旁找不到连续两个空格')
        first.position = cells[0]
        battle.add_unit(second, cells[1])
        payload = dict(type='skill', unit_id=actor.unit_id, skill_code='pierce', cells=[p.to_dict() for p in cells])
        if not actor.get_skill('pierce').can_use(battle, actor, payload)[0]:
            self.skipTest('此时无法合法穿刺')
        mana, hp1, hp2 = actor.current_mana, first.current_hp, second.current_hp
        battle.perform_action(payload)
        self.settle(battle)
        self.assertLess(first.current_hp, hp1)
        self.assertLess(second.current_hp, hp2)
        self.assertEqual(actor.current_mana, mana - 1.5)
        self.assertEqual(actor.get_skill('pierce').uses_this_turn, 1)
