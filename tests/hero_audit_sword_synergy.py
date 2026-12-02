"""Activate the shared swordsman ability through the Auto Chess field, then actually use it."""
import random
from types import SimpleNamespace

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class Swords(Factory):
    def granted_pierce(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=24, height=24)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        actor = create_hero(self.audit_spec['hero'], 1)
        battle.add_unit(actor, core.Position(4, 3))
        foes = [create_hero('elite_soldier', 2) for _ in range(2)]
        cells = [core.Position(3, 3), core.Position(2, 3)]
        for foe, cell in zip(foes, cells):
            battle.add_unit(foe, cell)
        sponsors = [create_hero('excel_r' + number, 1) for number in ('041', '047', '055')]
        for i, unit in enumerate(sponsors):
            battle.add_unit(unit, core.Position(17, 3 + i * 3))
        for i in range(24):
            battle.add_unit(create_hero('elite_soldier', 1 if i % 2 else 2), core.Position(1 + i % 12, 16 + i // 12))
        pieces = [SimpleNamespace(code=u.hero_code) for u in sponsors]
        tags = {u.hero_code: {name:getattr(u, name) for name in ('role', 'race', 'attribute')} for u in sponsors}
        def swords(group):
            return next(e for e in synergy_counts(group, tags) if (e['category'], e['name']) == ('role', '剑士'))
        self.assertEqual(swords(pieces[:2])['tier'], 0)
        active = swords(pieces)
        self.assertEqual(active['tier'], 1)
        ability = 'chess_synergy_pierce'
        self.assertNotIn(ability, actor.skill_map())
        field = SynergyField({1:[active]})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        battle.configure_turn_order([actor.unit_id, *(u.unit_id for u in battle.all_units() if u is not actor)])
        battle.start_battle()
        self.assertIn(ability, actor.skill_map())
        self.assertNotIn(ability, foes[0].skill_map())
        if battle.current_turn_unit() is not actor or sum(u.alive and not u.banished and u.position is not None for u in battle.all_units()) != 30:
            self.skipTest('入场机制改变行动者或三十单位布阵')
        for enemy in foes:
            enemy.base_stats.defense = 1
            enemy.current_hp = 0.25
        self.save_board(battle, actor, '孤立己方剑士一级羁绊，两个连续敌格各余四分之一血', sponsors=[u.hero_code for u in sponsors])
        mana = actor.current_mana
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code=ability, cells=[c.to_dict() for c in cells]))
        self.settle(battle)
        self.assertFalse(foes[0].alive)
        self.assertFalse(foes[1].alive)
        self.assertEqual(actor.current_mana, mana)
        skill = actor.get_skill(ability)
        self.assertEqual(skill.uses_this_turn, 1)
        self.assertFalse(skill.can_use(battle, actor)[0])
