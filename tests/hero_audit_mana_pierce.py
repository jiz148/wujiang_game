"""Check declared pierce recipients and the actual mounted damage recipient."""

from pathlib import Path
from unittest.mock import patch

from hero_audit_mana_interactions import ManaMessengerInteractions
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy_effects import SynergyPierceSkill
from wujiang.tools.ai_stress import atomic_json


class MessengerPierce(ManaMessengerInteractions):
    def large_line_freezes_declared_recipients(self):
        actor = create_hero('excel_r150', 1)
        hisoka = create_hero('excel_r156', 2)
        stays, entrant = (create_hero('elite_soldier', 2) for _ in range(2))
        battle = self.make_board([(actor, 5, 5), (hisoka, 6, 5), (stays, 7, 5), (entrant, 8, 6)],
                                 (actor, hisoka, stays, entrant))
        actor.current_mana = 3
        for unit in (hisoka, stays, entrant):
            unit.current_hp = unit.max_health = 12
            unit.base_stats.defense = 4
        payload = dict(type='skill', unit_id=actor.unit_id, skill_code='large_pierce',
                       cells=[core.Position(x, 5).to_dict() for x in (6, 7, 8)])
        battle.perform_action(payload)
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.current_unit_id(), hisoka.unit_id)
        self.assertEqual(set(chain.queued_action.target_unit_ids), {hisoka.unit_id, stays.unit_id})
        battle.move_unit(entrant, core.Position(8, 5), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                   action_code='hisoka_reactive_move', x=6, y=6))
        self.settle(battle)
        actual = dict(held=stays.current_hp, left=hisoka.current_hp, entrant=entrant.current_hp, mana=actor.current_mana)
        atomic_json(Path('outcome.json'), actual)
        self.assertEqual(actual, dict(held=11.5, left=12, entrant=12, mana=1.5))

    def large_pierce_only_damages_mount_once(self):
        actor = create_hero('excel_r150', 1)
        rider, mount = (create_hero('elite_soldier', 2) for _ in range(2))
        mount.is_mount, mount.mount_owner_id = True, rider.unit_id
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        battle = self.make_board([(actor, 1, 5), (mount, 2, 5), (rider, 3, 5)], (actor, rider))
        battle.set_mounted_state(rider, mount)
        self.assertIs(battle.effect_recipient(rider), mount)
        mount.current_hp = mount.max_health = rider.current_hp = rider.max_health = 12
        mount.base_stats.defense = 4
        request = dict(type='skill', unit_id=actor.unit_id, skill_code='large_pierce',
                       cells=[core.Position(x, 5).to_dict() for x in range(2, 5)])
        battle.perform_action(request)
        self.settle(battle)
        atomic_json(Path('outcome.json'), dict(rider_hp=rider.current_hp, mount_hp=mount.current_hp))
        self.assertEqual((rider.current_hp, mount.current_hp), (12, 11))
        edge = create_hero('elite_soldier', 2)
        edge.current_hp = edge.max_health = 12
        edge.base_stats.defense = 4
        battle.add_unit(edge, core.Position(0, 5))
        battle.perform_action(request | {'cells': [{'x': 0, 'y': 5}]})
        self.settle(battle)
        self.assertEqual(edge.current_hp, 11.5)

    def shared_base_pierce_keeps_declared_cells_at_edge(self):
        actor = create_hero('excel_r150', 1)
        hisoka = create_hero('excel_r156', 2)
        entrant = create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 1, 5), (hisoka, 0, 5), (entrant, 0, 6)], (actor, hisoka, entrant))
        code = 'chess_synergy_pierce'
        actor.skills.append(SynergyPierceSkill().bind(actor))
        actor.current_mana = 3
        for unit in (hisoka, entrant):
            unit.current_hp = unit.max_health = 12
            unit.base_stats.defense = 4
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code=code, cells=[{'x': 0, 'y': 5}]))
        window = battle.pending_chain
        self.assertIsNotNone(window)
        self.assertEqual(window.current_unit_id(), hisoka.unit_id)
        self.assertEqual(window.queued_action.target_unit_ids, [hisoka.unit_id])
        # Stage the later occupant after the genuine response moves the original.
        move = battle.move_unit

        def insert_entrant(unit, destination, **options):
            result = move(unit, destination, **options)
            if unit is hisoka:
                move(entrant, core.Position(0, 5), via_skill=True, forced=True, triggered_by_reaction=True)
            return result

        with patch.object(battle, 'move_unit', side_effect=insert_entrant):
            battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                       action_code='hisoka_reactive_move', x=1, y=6))
        self.settle(battle)
        atomic_json(Path('outcome.json'), dict(left=hisoka.current_hp, entrant=entrant.current_hp))
        self.assertEqual((hisoka.current_hp, entrant.current_hp, actor.current_mana), (12, 12, 3))
