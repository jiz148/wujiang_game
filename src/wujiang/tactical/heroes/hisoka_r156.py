"""R156's source-confirmed nondamage controls."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Skill, StatusEffect, Unit
from wujiang.tactical.heroes.common import FlagStatus, positions_to_dict


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


class HisokaControlSkill(Skill):
    """Share range and target legality for Hisoka's nondamage controls."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def target_range(self, actor: Unit) -> int:
        return actor.targeting_range()

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return self.target_range(actor)

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if unit is not actor and _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, self.target_range(actor))]

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> Unit:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if battle.is_declared_resolution(actor, payload, {"skill"}):
            if _present(target) and target is not actor:
                return target
        elif target in self.targets(battle, actor):
            return target
        raise ActionError(f"{self.name}须选择范围内其他可见单位。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "范围内没有可选单位。"
        if payload and payload.get("target_unit_id"):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for target in targets
                                            for cell in battle.unit_cells(target)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.selected(battle, actor, payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)
                if target.player_id != actor.player_id]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected(battle, actor, payload)
        check = battle.validate_target(actor, target, action_name=self.name,
                                       is_skill=True, is_hostile=target.player_id != actor.player_id,
                                       tags={"skill", self.code})
        if check.cancelled:
            if check.reason:
                battle.log_public_event(check.reason, source=actor, target=target)
            return
        recipient = check.target
        status = self.make_status()
        existing = recipient.get_status(status.name)
        if existing is not None and type(existing) is type(status):
            existing.duration = status.duration
        else:
            recipient.add_status(status, source=actor)
            if status not in recipient.statuses:
                battle.log_public_event(f"{recipient.name} 未受到【{self.name}】的控制。",
                                        source=actor, target=recipient)
                return
        battle.record_skill_effect(recipient)
        battle.log_public_event(f"{recipient.name} 被【{self.name}】击中。",
                                source=actor, target=recipient)

    def make_status(self) -> StatusEffect:
        raise NotImplementedError


class HisokaStickyStatus(FlagStatus):
    def __init__(self) -> None:
        super().__init__("粘着力封锁", "cannot_normal_move", duration=3,
                         description="3个本人回合内不能普通移动。")


class HisokaStickySkill(HisokaControlSkill):
    def __init__(self) -> None:
        super().__init__("hisoka_stick", "粘着力",
                         "每本人回合一次；范6内单位无伤命中后，3本人轮不能移动。",
                         max_uses_per_turn=1, target_mode="unit")

    def target_range(self, actor: Unit) -> int:
        return 6

    def make_status(self) -> StatusEffect:
        return HisokaStickyStatus()

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if (target.player_id == actor.player_id or target.magic_immunity
                or target.cannot_move or target.cannot_normal_move or target.normal_move_distance() <= 0):
            return -1000.0
        return 18.0 + target.normal_move_distance() * 14.0 - target.total_shields() * 8.0


class HisokaPokerLockStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("扑克炸弹封被动", "直到下个本人回合开始前不能使用被动技能。",
                         duration=1, tick_scope="owner_turn_start")

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.timing == "passive":
            return True, "扑克炸弹封锁了被动技能。"
        return False, ""


class HisokaPokerBombSkill(HisokaControlSkill):
    def __init__(self) -> None:
        super().__init__("hisoka_poker_bomb", "扑克炸弹",
                         "每本人回合一次；当前范内单位无伤命中后，到目标下次本人回合开始前不能使用被动技能。",
                         max_uses_per_turn=1, target_mode="unit")

    def make_status(self) -> StatusEffect:
        return HisokaPokerLockStatus()

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if (target.player_id == actor.player_id or target.magic_immunity
                or target.has_status("扑克炸弹封被动")):
            return -1000.0
        passive_count = sum(skill.timing == "passive" for skill in target.action_skills())
        return 20.0 + passive_count * 25.0 - target.total_shields() * 8.0 if passive_count else -1000.0
