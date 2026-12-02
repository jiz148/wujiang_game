"""R222 four-cell placement and original enemy ownership after actual entry."""
from pathlib import Path
import time

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class Entry(Factory):
    def enemy(self):
        battle, actor, _, _ = self.board()
        fallen = create_hero('excel_r222', 2)
        away = create_hero('excel_r221', 2)
        battle.add_unit(fallen, core.Position(9, 6))
        battle.add_unit(away, core.Position(10, 9))
        battle.configure_turn_order([actor.unit_id, fallen.unit_id, *(u.unit_id for u in battle.all_units()
                                                                     if u not in (actor, fallen))])
        battle.start_battle()
        slot = battle.turn_order_unit_ids.index(fallen.unit_id)
        fallen_skill = fallen.get_skill('electronic_repair')
        fallen_skill.uses_this_battle = 1
        battle.banish_unit(away, 2)
        self.assertTrue(away.banished)
        battle.resolve_damage(core.DamageContext(source=None, target=fallen, attack_power=0, raw_damage=99,
                              is_skill=False, from_field_effect=True, action_name='致命伤破坏敌方工厂'))
        repair = actor.get_skill('electronic_repair')
        self.assertEqual([u.unit_id for u in repair.destroyed_candidates(battle)], [fallen.unit_id])
        valid, blocked, distant = core.Position(6, 4), core.Position(6, 2), core.Position(7, 4)
        self.assertIn(blocked, repair.legal_destinations(battle, actor, fallen))
        battle.blocked_cells.add((7, 3))  # Secondary body cell only.
        choices = repair.legal_destinations(battle, actor, fallen)
        self.assertNotIn(blocked, choices)
        self.assertNotIn(distant, choices)
        self.assertIn(valid, choices)
        live = sum(u.alive and not u.banished and u.position is not None for u in battle.all_units())
        self.assertEqual(live, 30)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code=repair.code,
                                   revive_unit_id=fallen.unit_id, **valid.to_dict()))
        self.settle(battle)
        duration = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual(set(battle.unit_cells(fallen)), {core.Position(x, y) for x in (6, 7) for y in (4, 5)})
        self.assertEqual(fallen.player_id, 2)
        self.assertFalse(fallen.turn_ready)
        self.assertEqual(fallen_skill.uses_this_battle, 1)
        self.assertEqual(battle.turn_order_unit_ids.index(fallen.unit_id), slot)
        self.assertTrue(away.banished)
        battle.perform_action(dict(type='end_turn', unit_id=actor.unit_id))
        self.assertIs(battle.current_turn_unit(), fallen)
        self.assertTrue(fallen.turn_ready)
        atomic_json(Path('trigger.json'), dict(verified_components=['body_footprint'], actual_units=live,
                    requested_units=30, wall_ms=duration[0], cpu_ms=duration[1],
                    action='维修另一座工厂，正式结算时完整放入四格身体'))
