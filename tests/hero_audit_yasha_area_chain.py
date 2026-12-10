"""R213 area basics keep their legal four cells and resolve whoever now occupies them."""

from hero_audit_yasha_mount import YashaMount
from wujiang.tactical.engine.core import Position, Trait
from wujiang.tactical.heroes.registry import create_hero


class YashaCannonReceipt(Trait):
    def __init__(self, evader, entrant, *, replace):
        super().__init__('炮击原格与实际伤害见证')
        self.evader = evader
        self.entrant = entrant
        self.old_position = evader.position
        self.replace = replace
        self.intervention = None
        self.hits = []

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (self.replace and declared.action_type == 'attack' and declared.actor_id == self.owner.unit_id
                and reaction.actor_id == self.evader.unit_id and reaction.payload.get('action_code') == 'evasion'):
            # The only test-controlled intervention. Run the engine's actual
            # one-cell forced movement after a native Evasion vacates the cell.
            move = battle.move_unit(self.entrant, self.old_position, via_skill=True,
                                    forced=True, triggered_by_reaction=True, max_distance=1)
            self.intervention = (move.start.to_dict(), move.end.to_dict(), move.cancelled)

    def on_battle_damage(self, battle, ctx):
        if ctx.source is self.owner and 'attack' in ctx.tags:
            self.hits.append((ctx.source.unit_id, ctx.source.player_id, ctx.target.unit_id,
                              ctx.target.player_id, ctx.actual_damage, ctx.is_skill))


class YashaAreaChain(YashaMount):
    def ordinary_ground_cannon_stays_on_old_area_and_hits_only_the_enemy_replacing_an_evader(self):
        branches = []
        for branch in ('skip', 'evade_empty', 'evade_enter'):
            rider, evader, stayer, entrant, friendly = (
                create_hero(code, side) for code, side in (
                    ('excel_r213', 1), ('excel_r168', 2), ('bard', 2), ('bard', 2), ('bard', 1)))
            battle = self.arena([(rider, (4, 4)), (evader, (8, 4)), (stayer, (7, 4)),
                                 (entrant, (9, 5)), (friendly, (7, 5))],
                                (rider, evader, stayer, entrant, friendly))
            ship = battle.mounted_unit_for(rider)
            self.assertEqual((ship.summoner_id, ship.mount_owner_id, ship.player_id, battle.unit_turn_slot_id(ship)),
                             (rider.unit_id, rider.unit_id, 1, rider.unit_id))
            self.assertFalse(battle.unit_in_weather('大海', ship))
            self.assertEqual(ship.stat('attack'), 5)
            rider.current_hp = rider.max_health = 4
            for unit in (evader, stayer, entrant, friendly):
                unit.current_hp = unit.max_health = 8
                unit.base_stats.defense, unit.current_mana = 5, 0
            evader.current_mana, entrant.current_mana, friendly.current_mana = 0.5, 1, 1
            receipt = YashaCannonReceipt(evader, entrant, replace=branch == 'evade_enter').bind(ship)
            ship.traits.append(receipt)
            command = dict(type='attack', unit_id=ship.unit_id, cells=[{'x': 7, 'y': 4}])
            battle.perform_action(command)
            window = battle.pending_chain
            self.assertIsNotNone(window)
            shot = window.queued_action
            original = {Position(x, y) for x in (7, 8) for y in (4, 5)}
            self.assertEqual((shot.action_type, shot.actor_id, shot.source_player_id, set(shot.target_cells)),
                             ('attack', ship.unit_id, 1, original))
            self.assertCountEqual(shot.target_unit_ids, [evader.unit_id, stayer.unit_id])
            self.assertNotIn(entrant.unit_id, window.options_by_unit)
            self.assertNotIn(friendly.unit_id, window.options_by_unit)
            self.assertEqual(window.current_unit_id(), evader.unit_id)
            self.assertIn('evasion', {choice.action_code for choice in window.options_by_unit[evader.unit_id]})
            if branch == 'skip':
                battle.perform_action({'type': 'chain_skip'})
            else:
                battle.perform_action(dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion',
                                           x=9, y=4))
            self.assertIsNone(battle.pending_chain)
            self.assertEqual(set(shot.target_cells), original)
            self.assertEqual((ship.attacks_used, rider.attacks_used, rider.current_hp), (1, 0, 4))
            self.assertIs(battle.mounted_unit_for(rider), ship)
            self.assertEqual((stayer.current_hp, friendly.current_hp), (7.5, 8))
            if branch == 'skip':
                self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (Position(8, 4), 7.5, 0.5))
            else:
                self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (Position(9, 4), 8, 0))
            if branch == 'evade_enter':
                self.assertEqual(receipt.intervention, ({'x': 9, 'y': 5}, {'x': 8, 'y': 4}, False))
                self.assertEqual((entrant.position, entrant.current_hp, entrant.current_mana), (Position(8, 4), 7.5, 1))
            else:
                self.assertIsNone(receipt.intervention)
                self.assertEqual((entrant.position, entrant.current_hp), (Position(9, 5), 8))
            damaged = [stayer]
            if branch == 'skip':
                damaged.append(evader)
            if branch == 'evade_enter':
                damaged.append(entrant)
            self.assertCountEqual(receipt.hits, [
                (ship.unit_id, 1, unit.unit_id, 2, 0.5, False) for unit in damaged
            ])
            branches.append(dict(branch=branch, declaration_reactor=evader.unit_id,
                                 original_targets=list(shot.target_unit_ids), late_enemy=entrant.unit_id,
                                 original_cells=[cell.to_dict() for cell in shot.target_cells],
                                 evader_hp=evader.current_hp, original_stayer_hp=stayer.current_hp,
                                 incoming_enemy_hp=entrant.current_hp, friendly_hp=friendly.current_hp,
                                 actual_damage_receipts=receipt.hits, replacement_move=receipt.intervention,
                                 new_reaction_window=False, hull_spent_one_and_rider_spent_zero=True))
        self.evidence(branches=branches, source_expectation='通用规则§3：普攻保留原格，命中新入格的合格单位；'
                                                            'R213-Q002=a：四脚巨船范围普攻只影响敌军。',
                      known_fixture_intervention='仅在真实回避结算后，测试见证用正式强制位移让敌人进入旧格。')
