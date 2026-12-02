"""Prove the seven-cell laser and its actual damage-selection boundary."""

from pathlib import Path

from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LaserAttackAudit(GoldHornAudit):
    compare = GreatGodChoices.compare

    def laser_declaration_and_live_attack(self):
        dragon = create_hero('excel_r224', 1)
        hisoka = create_hero('excel_r156', 2)
        low, exits, enters = (create_hero('elite_soldier', 2) for _ in range(3))
        battle = self.make_board([(dragon, 5, 5), (hisoka, 8, 5), (low, 10, 5),
                                 (exits, 11, 5), (enters, 12, 6)], (dragon, hisoka, low))
        for enemy in (hisoka, low, exits, enters):
            enemy.current_hp = enemy.max_health = 12
            enemy.base_stats.attack = 3
            enemy.base_stats.defense = 4
        cells = [core.Position(x, 5).to_dict() for x in range(6, 13)]
        cast = dict(type='skill', unit_id=dragon.unit_id, skill_code='electronic_laser', cells=cells)
        battle.perform_action(cast)
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.current_unit_id(), hisoka.unit_id)
        self.assertEqual(set(chain.queued_action.target_unit_ids), {hisoka.unit_id, low.unit_id, exits.unit_id})
        battle.move_unit(exits, core.Position(11, 6), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(enters, core.Position(12, 5), via_skill=True, forced=True, triggered_by_reaction=True)
        hisoka.add_status(StatModifierStatus('审计中的临时攻击提升', attack_delta=1), source=hisoka)
        battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                   action_code='hisoka_reactive_move', x=9, y=5))
        self.settle(battle)
        atomic_json(Path('outcome.json'), dict(low=low.current_hp, equal=hisoka.current_hp,
                                              left=exits.current_hp, entrant=enters.current_hp))
        self.assertEqual((dragon.stat('attack'), hisoka.stat('attack')), (4, 4))
        self.assertEqual(low.current_hp, 11)
        self.assertEqual(hisoka.current_hp, 11.5)
        self.assertEqual((exits.current_hp, enters.current_hp), (12, 12))

    def laser_free_choice_at_seventh_cell(self):
        dragon = create_hero('excel_r224', 1)
        targets = [create_hero('elite_soldier', 2) for _ in range(3)]
        battle = self.make_board([(dragon, 5, 5), (targets[0], 10, 5), (targets[1], 12, 5),
                                 (targets[2], 13, 5)], (dragon, *targets))
        for enemy in targets:
            enemy.current_hp = 0.25
            enemy.base_stats.defense = 1
        cast = dict(type='skill', unit_id=dragon.unit_id, skill_code='electronic_laser',
                    cells=[core.Position(x, 5).to_dict() for x in range(6, 13)])

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            actor = board.get_unit(dragon.unit_id)
            actual = [victim.unit_id for victim in targets[:2] if victim.unit_id not in board.units]
            self.assertEqual(actual, [victim.unit_id for victim in targets[:2]])
            self.assertEqual(board.get_unit(targets[2].unit_id).current_hp, 0.25)
            self.assertEqual((actor.current_mana, actor.get_skill('electronic_laser').uses_this_turn), (0, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            return dict(destroyed=actual, mana=actor.current_mana)

        self.compare(battle, dragon, '东向第五与第七格残血，两人远超机枪；第八格敌人不受影响', cast, play)
