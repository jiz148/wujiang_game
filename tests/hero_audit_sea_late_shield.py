"""A late hostile damage action that leaves R176's real Knockback shield unused."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LateSeaAuditStrike(core.BattleFieldEffect):
    def __init__(self, owner_id, target_id):
        super().__init__("轮末对照", "在行动结束处理期间排入一次普通可连锁技能伤害。")
        self.owner_id = owner_id
        self.target_id = target_id

    def on_any_turn_end(self, battle, ended_player_id):
        target = battle.current_turn_unit()
        if target is not None and target.unit_id == self.target_id:
            battle.queue_area_damage_effect(actor=battle.get_unit(self.owner_id), display_name="轮末对照伤害",
                                            cells=battle.unit_cells(target), attack_power=4)


class SeaLateShieldAudit(MirrorCommonAudit):
    def unused_knockback_shield_expires_after_a_late_immune_strike(self):
        actor, caster = create_hero("excel_r176", 1), create_hero("bard", 2)
        board = self.make_board([(actor, 5, 5), (caster, 9, 5)], (actor, caster))
        actor.magic_immunity, actor.current_mana = True, 1
        board.add_field_effect(LateSeaAuditStrike(caster.unit_id, actor.unit_id), source=caster)
        before_hp = actor.current_hp
        board.perform_action(dict(type="end_turn"))
        window = board.pending_chain
        self.assertIsNotNone(window)
        self.assertEqual((window.queued_action.payload["effect_code"], window.current_unit_id()),
                         ("area_damage", actor.unit_id))
        self.assertIn("knockback", {option.action_code for option in window.options_by_unit[actor.unit_id]})
        self.play(board, dict(type="chain_react", unit_id=actor.unit_id, action_code="knockback"))
        shield_granted = any("通过震开获得了 1 层护盾" in line for line in board.logs)
        immunity_applied = any("处于魔免状态" in line for line in board.logs)
        shield_consumed = any(event["kind"] == "shield_break" for event in board.summary_events)
        atomic_json(Path("outcome.json"), dict(shield_granted=shield_granted, immunity_applied=immunity_applied,
                    shield_consumed=shield_consumed, after=actor.total_shields(), next_actor=board.current_turn_unit().unit_id))
        self.assertTrue(shield_granted and immunity_applied)
        self.assertFalse(shield_consumed)
        self.assertIs(board.current_turn_unit(), caster)
        self.assertEqual((actor.current_hp, actor.current_mana, actor.total_shields()), (before_hp, 0, 0))
