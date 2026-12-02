"""R312 Special Force Ranger Zero: dual-mode thrust and quantum escape."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Unit,
)
from wujiang.tactical.heroes.common import DashMoveSkill, PassiveEvasionSkill, payload_position, positions_to_dict
from wujiang.tactical.heroes.special_force_energy import energy_of, spend_energy


def _safe_cells(battle: Battle, actor: Unit, distance: int, *, exact: bool) -> list[Position]:
    if actor.position is None or actor.cannot_move:
        return []
    return sorted(battle.reachable_positions(
        actor, max_distance=distance, exact_distance=distance if exact else None,
        ignore_units=True, straight_only=exact,
    ), key=lambda cell: (cell.y, cell.x))


def _landing_value(battle: Battle, actor: Unit, cell: Position, *, defensive: bool) -> float:
    distances = [battle.unit_distance_to_cell(enemy, cell) for enemy in battle.enemy_units(actor.player_id)
                 if enemy.alive and not enemy.banished and enemy.position is not None]
    nearest = min(distances, default=8)
    return (nearest * 15.0 if defensive else 45.0 - nearest * 7.0)


class RangerThrustSkill(DashMoveSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("special_thrust", "推力",
                         "耗1新能源计数点，主动飞跃最多5格并重置本轮普攻次数；可在连锁中改用被动3格回避。",
                         max_distance=5, mana_cost=0, max_uses_per_turn=6,
                         ignore_units=True)

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return _safe_cells(battle, actor, 5, exact=False)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if energy_of(actor) < 1:
            return False, "推力需要1个新能源计数点。"
        cells = self.cells(battle, actor)
        if not cells:
            return False, "推力没有合法落格。"
        if payload and "x" in payload:
            try:
                if payload_position(payload) not in cells:
                    return False, "推力落格不合法。"
            except (ActionError, TypeError, ValueError):
                return False, "推力落格不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.cells(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        cell = payload_position(payload)
        if cell not in self.cells(battle, actor):
            raise ActionError("推力落格不合法。")
        return [cell]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if energy_of(actor) < 1:
            return []
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.cells(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        except (ActionError, TypeError, ValueError):
            return -1000.0
        return _landing_value(battle, actor, cell, defensive=False) + 12.0 * actor.attacks_used - 15.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        if not spend_energy(actor, 1):
            raise ActionError("推力没有新能源计数点。")
        moved = battle.move_unit(actor, cell, via_skill=True, ignore_units=True,
                                 max_distance=5, tags={self.code})
        if not moved.cancelled:
            actor.attacks_used = 0
            battle.log_public_event(f"{actor.name} 用推力飞跃并重置普攻次数。", source=actor)


class RangerThrustReaction(PassiveEvasionSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "special_thrust_reaction"
        self.name = "推力（被动）"
        self.description = "连锁中耗1新能源计数点，直线回避恰好3格。"
        self.mana_cost = 0

    def evade_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return _safe_cells(battle, actor, 3, exact=True)

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        return (ok, reason) if not ok or energy_of(actor) else (False, "推力需要1个新能源计数点。")

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        cell = payload_position(payload)
        if cell not in self.evade_cells(battle, actor) or not spend_energy(actor, 1):
            raise ActionError("被动推力落格或新能源无效。")
        original_id = battle.effect_recipient(actor).unit_id
        battle.move_unit(actor, cell, via_skill=True, straight_only=True,
                         ignore_units=True, triggered_by_reaction=True,
                         max_distance=3, exact_distance=3,
                         tags={"evasion", self.code})
        if queued_action.action_type == "attack":
            for key, unit_id in (("evaded_unit_ids", actor.unit_id),
                                 ("completed_evasion_unit_ids", original_id)):
                entries = queued_action.payload.setdefault(key, [])
                if unit_id not in entries:
                    entries.append(unit_id)


class RangerQuantumProtection(StatusEffect):
    def __init__(self) -> None:
        super().__init__("量子列车免伤", "直到当前全局英雄回合结束前不受到任何血量伤害。",
                         duration=1, tick_scope="any_turn_end")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner:
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 在量子列车中免受伤害。"


class RangerQuantumTrain(PassiveEvasionSkill):
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "special_quantum_train"
        self.name = "量子列车"
        self.description = "本战一次；被动位移恰好4格，直到当前回合结束前免所有血量伤害。"
        self.mana_cost = 0
        self.max_uses_per_turn = None
        self.max_uses_per_battle = 1

    def evade_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return _safe_cells(battle, actor, 4, exact=True)

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = Skill.can_react_to(self, battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.source_player_id == actor.player_id or actor.unit_id not in queued_action.reaction_target_unit_ids:
            return False, "当前没有影响自己的敌方动作。"
        return (True, "") if self.evade_cells(battle, actor) else (False, "没有四格合法落点。")

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        cell = payload_position(payload)
        if cell not in self.evade_cells(battle, actor):
            raise ActionError("量子列车落格不合法。")
        actor.add_status(RangerQuantumProtection())
        battle.move_unit(actor, cell, via_skill=True, straight_only=True,
                         ignore_units=True, triggered_by_reaction=True,
                         max_distance=4, exact_distance=4,
                         tags={"evasion", self.code})
        battle.log_public_event(f"{actor.name} 启动量子列车，本回合免受血量伤害。", source=actor)
