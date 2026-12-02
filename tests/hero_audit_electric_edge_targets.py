"""Board-edge Electric Wind with visible, hidden and banished recipients."""

from pathlib import Path

from hero_audit_electric_common import ElectricCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ElectricEdgeTargets(ElectricCommonAudit):
    def clipped_rectangle_hits_hidden_but_ignores_banished(self):
        actor = create_hero('excel_r166', 1)
        visible, hidden, absent, outside = (create_hero('elite_soldier', 2) for _ in range(4))
        battle = self.make_board([(actor, 0, 7), (visible, 0, 3), (hidden, 1, 4),
                                  (absent, 1, 3), (outside, 2, 4)], (actor, visible))
        for unit in (visible, hidden, absent, outside):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense = 4
        hidden.add_status(core.StatusEffect('隐身'))
        battle.banish_unit(absent, 1)
        self.assertTrue(absent.banished)
        self.assertEqual(absent.banish_return_position, core.Position(1, 3))
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=0, y=5))
        self.assertEqual(actor.position, core.Position(0, 5))
        wind = actor.get_skill('electric_wind')
        preview_ids = wind.preview(battle, actor)['target_unit_ids']
        self.assertIn(visible.unit_id, preview_ids)
        self.assertNotIn(hidden.unit_id, preview_ids)
        self.assertNotIn(absent.unit_id, preview_ids)
        self.assertTrue(hidden.is_stealthed())
        self.assertFalse(battle.unit_can_be_selected(hidden, actor=actor)[0])

        clipped = [core.Position(x, y) for x in (0, 1) for y in (3, 4)]
        cast = self.skill(actor, 'electric_wind', cells=[cell.to_dict() for cell in clipped])
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast | {'cells': cast['cells'][:-1]})
        self.assertEqual(wind.uses_this_turn, 0)
        declaration = battle.build_queued_action(cast)
        self.assertCountEqual(declaration.target_cells, clipped)
        self.assertCountEqual(declaration.target_unit_ids, [visible.unit_id, hidden.unit_id])
        self.play(battle, cast)
        self.assertEqual((wind.uses_this_turn, wind.cooldown_remaining), (1, 2))
        for unit in (visible, hidden):
            self.assertEqual((unit.current_hp, unit.get_status('电风').duration), (7.75, 2))
        for unit in (absent, outside):
            self.assertEqual((unit.current_hp, unit.has_status('电风')), (8, False))
        atomic_json(Path('outcome.json'), dict(cast=cast, selectable=preview_ids,
                    actual_recipients=list(declaration.target_unit_ids), hidden_hp=hidden.current_hp,
                    absent_hp=absent.current_hp, absent_banished=absent.banished, outside_hp=outside.current_hp))

    def opposing_view_keeps_hidden_recipients_private_during_the_wind_chain(self):
        from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer

        actor, defender = (create_hero('excel_r166', side) for side in (1, 2))
        hidden = create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 3, 5), (defender, 7, 4), (hidden, 7, 5)], (actor, defender))
        hidden.current_hp = hidden.max_health = 8
        hidden.base_stats.defense = 4
        hidden.add_status(core.StatusEffect('隐身'))
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=5, y=5))
        cast = self.skill(actor, 'electric_wind', cells=[dict(x=x, y=y) for x in (6, 7) for y in (4, 5, 6)])
        battle.perform_action(cast)
        self.assertIsNotNone(battle.pending_chain)
        actual = battle.pending_chain.queued_action.target_unit_ids
        caster_view = battle_state_for_viewer(battle, 1)
        defender_view = battle_state_for_viewer(battle, 2)
        caster_action = caster_view['pending_chain']['queued_action']
        defender_action = defender_view['pending_chain']['queued_action']
        self.settle(battle)
        atomic_json(Path('outcome.json'), dict(cast=cast, actual=actual,
                    caster_action=caster_action, defender_action=defender_action,
                    hidden_in_enemy_unit_list=hidden.unit_id in [unit['id'] for unit in caster_view['units']],
                    hidden_hp=hidden.current_hp, hidden_sealed=hidden.has_status('电风')))
        self.assertCountEqual(actual, [defender.unit_id, hidden.unit_id])
        self.assertNotIn(hidden.unit_id, [unit['id'] for unit in caster_view['units']])
        self.assertIn(hidden.unit_id, defender_action['target_unit_ids'])
        self.assertEqual((hidden.current_hp, hidden.get_status('电风').duration), (7.75, 2))
        self.assertEqual(caster_action['target_unit_ids'], [defender.unit_id])
        self.assertNotIn(hidden.unit_id, str(caster_action['payload']))

    def hidden_defender_can_protect_without_exposing_the_pending_reaction(self):
        from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer

        actor, hidden = (create_hero('excel_r166', side) for side in (1, 2))
        visible = create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 3, 5), (hidden, 7, 4), (visible, 7, 5)], (actor, hidden))
        hidden.current_hp = hidden.max_health = 8
        visible.current_hp = visible.max_health = 8
        visible.base_stats.defense = 4
        hidden.current_mana = 1
        hidden.add_status(core.StatusEffect('隐身'))
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=5, y=5))
        cast = self.skill(actor, 'electric_wind', cells=[dict(x=x, y=y) for x in (6, 7) for y in (4, 5, 6)])
        battle.perform_action(cast)
        self.assertEqual(battle.pending_chain.current_unit_id(), hidden.unit_id)
        enemy_chain = battle_state_for_viewer(battle, 1)['pending_chain']
        own_chain = battle_state_for_viewer(battle, 2)['pending_chain']
        self.assertEqual(own_chain['current_unit_id'], hidden.unit_id)
        self.assertIn('protection', {option['action_code'] for option in own_chain['options_by_unit'][hidden.unit_id]})
        self.assertEqual(enemy_chain['reactive_player_id'], 2)
        self.assertNotIn(hidden.unit_id, str(enemy_chain))
        protect = dict(type='chain_react', unit_id=hidden.unit_id, action_code='protection')
        self.play(battle, protect)
        self.assertEqual((hidden.current_hp, hidden.current_mana, hidden.total_shields(), hidden.has_status('电风')),
                         (8, 0, 1, False))
        self.assertEqual((visible.current_hp, visible.get_status('电风').duration), (7.75, 2))
        atomic_json(Path('outcome.json'), dict(cast=cast, protect=protect, enemy_chain=enemy_chain,
                    defender_chain=own_chain, defender_hp=hidden.current_hp, defender_mana=hidden.current_mana,
                    remaining_shields=hidden.total_shields(), other_recipient_sealed=visible.has_status('电风')))
