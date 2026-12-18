"""Follow Silver Horn from a formal death to its post-revival ultimate."""
from pathlib import Path
import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SilverRebirth(Factory):
    def board(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.chess_rng = random.Random(seed)
        actor = create_hero('excel_r108', 1)
        killer = create_hero('excel_r102', 2)
        ally = create_hero('elite_soldier', 1)
        leaver, entrant = (create_hero('elite_soldier', 2) for _ in range(2))
        for unit, coords in ((killer, (4, 3)), (actor, (5, 3)), (ally, (11, 10)),
                             (leaver, (8, 4)), (entrant, (9, 5))):
            battle.add_unit(unit, core.Position(*coords))
        for i in range(25):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(unit, core.Position(1 + i % 12, 13 + i // 12))
        battle.configure_turn_order([unit.unit_id for unit in battle.all_units()])
        battle.start_battle()
        killer.base_stats.attack = 8
        for unit in (killer, leaver, entrant):
            unit.max_health = unit.current_hp = 10
        actor.current_hp = 0.25
        return battle, actor, killer, leaver, entrant

    def basic_does_not_rebirth(self):
        battle, actor, killer, _, _ = self.board()
        battle.perform_action(dict(type='attack', unit_id=killer.unit_id, target_unit_id=actor.unit_id))
        self.settle(battle)
        self.assertFalse(actor.alive)
        self.assertNotIn(actor.unit_id, battle.hell_rebirth_unit_ids)
        battle.perform_action(dict(type='end_turn'))
        self.assertIsNone(battle.current_respawn_prompt())
        self.assertFalse(actor.alive)

    def revived_board(self):
        battle, actor, killer, leaver, entrant = self.board()
        rock = actor.get_skill('hell_silver_rock')
        self.assertFalse(getattr(actor, '_hell_horn_rebirths', 0))
        battle.perform_action(dict(type='skill', unit_id=killer.unit_id, skill_code='pierce',
                                   cells=[dict(x=5, y=3), dict(x=6, y=3)]))
        self.settle(battle)
        self.assertFalse(actor.alive)
        self.assertIn(actor.unit_id, battle.hell_rebirth_unit_ids)
        self.assertIsNone(battle.current_respawn_prompt())
        battle.perform_action(dict(type='end_turn'))
        prompt = battle.current_respawn_prompt()
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt.kind, prompt.unit_id), ('hell_rebirth', actor.unit_id))
        landing = core.Position(4, 4)
        self.assertIn(landing, prompt.options)
        battle.perform_action(dict(type='respawn_select', unit_id=actor.unit_id, **landing.to_dict()))
        self.assertTrue(actor.alive)
        self.assertEqual((actor.position, actor.current_mana, rock.uses_this_battle), (landing, 0, 0))
        for _ in range(len(battle.turn_order_unit_ids)):
            if battle.active_turn_unit_id == actor.unit_id:
                break
            battle.perform_action(dict(type='end_turn'))
            self.settle(battle)
        self.assertEqual(battle.active_turn_unit_id, actor.unit_id)
        self.assertTrue(rock.can_use(battle, actor)[0])
        self.save_board(battle, actor, '正式被敌方穿刺击破，回场轮末选择合法位置，零魔解锁大招')
        return battle, actor, killer, leaver, entrant

    def rock_declared_recipients(self):
        battle, actor, stay, leave, enter = self.revived_board()
        caster_hp = actor.current_hp
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='hell_silver_rock'))
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(set(chain.queued_action.target_unit_ids) - {actor.unit_id}, {stay.unit_id, leave.unit_id})
        battle.move_unit(leave, core.Position(9, 4), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(enter, core.Position(8, 5), via_skill=True, forced=True, triggered_by_reaction=True)
        self.settle(battle)
        rows = {label: dict(hp=unit.current_hp, stunned=unit.has_status("Hell's Rock"))
                for label, unit in [('stay', stay), ('leave', leave), ('enter', enter)]}
        atomic_json(Path('rock.json'), rows)
        self.assertEqual(actor.current_hp, caster_hp)
        damage = battle.damage_rule.calculate_damage(4, stay.stat('defense'))
        self.assertEqual(rows, dict(stay=dict(hp=10 - damage, stunned=True), leave=dict(hp=10, stunned=False),
                                    enter=dict(hp=10, stunned=False)))
