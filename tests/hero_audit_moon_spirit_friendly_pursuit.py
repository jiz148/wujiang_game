"""R168 follows an actual allied Evasion on a formally controlled attack."""

from pathlib import Path

from hero_audit_moon_spirit_defenses import MoonSpiritDefenseAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MoonSpiritFriendlyPursuitAudit(MoonSpiritDefenseAudit):
    def follows_an_allied_evasion_without_charging_arcana(self):
        def play_controlled_attack(*, evade):
            actor = create_hero('excel_r168', 1)
            friend = create_hero('excel_r162', 1)
            controller = create_hero('excel_r159', 2)
            board = core.Battle(width=12, height=10)
            origin, landing = core.Position(9, 5), core.Position(10, 5)
            for unit, position in ((actor, core.Position(5, 5)), (friend, origin),
                                   (controller, core.Position(9, 4))):
                board.add_unit(unit, position)
            board.configure_turn_order([unit.unit_id for unit in (controller, actor, friend)])
            board.start_battle()
            friend.current_mana, friend.shields = 1, 0
            friend.current_hp = friend.max_health = 8
            friend.base_stats.defense = 4
            coincidence = controller.get_skill('r159_coincidence')
            attack = next(payload for controlled, payload, _ in coincidence.choices(board, controller)
                          if controlled is actor and payload.get('type') == 'attack'
                          and payload.get('target_unit_id') == friend.unit_id)
            order = self.skill(controller, coincidence.code, target_unit_id=actor.unit_id,
                               option_code=coincidence.option_code(attack))
            board.perform_action(order)

            window = board.pending_chain
            self.assertIsNotNone(window)
            declared = window.queued_action
            self.assertEqual((declared.action_type, declared.actor_id, declared.source_player_id),
                             ('attack', actor.unit_id, controller.player_id))
            self.assertEqual((declared.target_unit_ids, declared.target_cells), ([friend.unit_id], [origin]))
            self.assertEqual(window.current_unit_id(), friend.unit_id)
            self.assertIn('evasion', {option.action_code for option in window.options_by_unit[friend.unit_id]})

            response = (dict(type='chain_react', action_code='evasion', unit_id=friend.unit_id,
                             **landing.to_dict()) if evade else dict(type='chain_skip'))
            self.play(board, response)
            position = landing if evade else origin
            self.assertEqual((friend.position, friend.current_mana, friend.get_skill('evasion').uses_this_battle),
                             (position, 0.5 if evade else 1, int(evade)))
            self.assertEqual((actor.attacks_used, self.arcana(actor).arcana_points), (1, 0))
            self.assertEqual(declared.payload.get('completed_evasion_unit_ids', []),
                             [friend.unit_id] if evade else [])
            self.assertFalse(board.pending_followup_actions)
            self.assertIsNone(board.pending_chain)
            return dict(order=order, attack=attack, response=response, landing=position.to_dict(),
                        final_target_cells=[cell.to_dict() for cell in declared.target_cells],
                        recipient_hp=friend.current_hp, points=self.arcana(actor).arcana_points,
                        attacks_spent=actor.attacks_used)

        skipped = play_controlled_attack(evade=False)
        evaded = play_controlled_attack(evade=True)
        atomic_json(Path('outcome.json'), dict(skipped=skipped, evaded=evaded))
        self.assertEqual(skipped['recipient_hp'], 7.75)
        self.assertEqual(evaded['recipient_hp'], skipped['recipient_hp'])
        self.assertEqual(evaded['final_target_cells'], [dict(x=10, y=5)])
