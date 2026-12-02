"""R174 Millennium Scorpion: persistent burrowing and victim-chosen eye."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.army import is_army_soldier
from wujiang.tactical.engine.core import (
    ActionError, Battle, Position, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.common import (
    InvincibleUntilActionStatus, payload_direction, positions_to_dict,
)


_DIRECTIONS = tuple((dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and unit.position is not None and not unit.banished


class ScorpionDigStatus(InvincibleUntilActionStatus):
    def __init__(self) -> None:
        super().__init__(duration=None)
        self.description = "隐身且速+2；隐身破除或主动再次使用挖地时同步结束。"

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 2 if stat_name == "speed" else value

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        if action_type == "skill" and payload.get("skill_code") == "scorpion_dig":
            return
        super().on_owner_action_declared(battle, action_type, payload)


class ScorpionDigSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("scorpion_dig", "挖地", "付0.5魔进入隐身并速+2，至破隐或再次免费使用主动解除。",
                         mana_cost=0.5, target_mode="self")

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        return 0.0 if isinstance(actor.get_status("隐身"), ScorpionDigStatus) else super().mana_cost_for_payload(battle, actor, payload)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not isinstance(actor.get_status("隐身"), ScorpionDigStatus) and battle.unit_in_weather("沙尘", actor):
            return False, "沙尘天气中不能挖地隐身。"
        return True, ""

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        current = actor.get_status("隐身")
        if isinstance(current, ScorpionDigStatus):
            actor.remove_status(current, battle)
            battle.log_public_event(f"{actor.name} 主动解除挖地隐身，速+2同步结束。", source=actor, target=actor)
            return
        if current is not None:
            actor.remove_status(current, battle)
        actor.add_status(ScorpionDigStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 挖地潜行，速+2。", source=actor, target=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if isinstance(actor.get_status("隐身"), ScorpionDigStatus):
            return -100.0
        if battle.unit_in_weather("沙尘", actor):
            return -100.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearest = min((battle.distance_between_units(actor, unit) for unit in enemies), default=99)
        return 39.0 if nearest <= 4 else (20.0 if nearest <= 7 else -10.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class ScorpionEyeSlowStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("千年眼降速", "速-3，最低1；持续3个本人轮。",
                         duration=3, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - 3) if stat_name == "speed" else value


class ScorpionEyeSkill(Skill):
    ai_payload_value_owned = True
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("scorpion_eye", "千年眼",
                         "3轮一次；范内敌方目标，破魔、不可回避、无伤害。受体选沿声明方向尽量移动5格或速-3三轮。",
                         cooldown_turns=3, target_mode="enemy")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.distance_between_units(actor, unit) <= actor.targeting_range()
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def _direction(self, payload: dict[str, Any]) -> tuple[int, int] | None:
        try:
            chosen = payload_direction(payload)
        except (KeyError, TypeError, ValueError):
            return None
        return chosen if chosen in _DIRECTIONS else None

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "千年眼范内没有合法敌人。"
        if payload and payload.get("target_unit_id"):
            if str(payload["target_unit_id"]) not in {unit.unit_id for unit in self.targets(battle, actor)}:
                return False, "千年眼目标不合法。"
            if self._direction(payload) is None:
                return False, "千年眼必须选择八方向之一。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_direction", "directions": [
                    {"dx": dx, "dy": dy, "label": f"{dx:+d},{dy:+d}"} for dx, dy in _DIRECTIONS]}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"ignore_shield": True, "cannot_evade": True}

    @staticmethod
    def landing(battle: Battle, target: Unit, direction: tuple[int, int]) -> Position | None:
        if target.position is None:
            return None
        start = target.position
        furthest = start
        for distance in range(1, 6):
            cell = start.offset(direction[0] * distance, direction[1] * distance)
            if not battle.in_bounds(cell) or not battle.can_place_unit(target, cell, mover=target):
                break
            furthest = cell
        return furthest

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "direction": {"dx": dx, "dy": dy}}
                for target in self.targets(battle, actor) for dx, dy in _DIRECTIONS]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def _choice_costs(self, battle: Battle, target: Unit,
                      direction: tuple[int, int]) -> tuple[float, float]:
        landing = self.landing(battle, target, direction)
        if landing is None or target.position is None:
            move_cost = 0.0
        else:
            move_cost = target.position.distance_to(landing) * 12.0
        slow_cost = min(3.0, max(0.0, target.stat("speed") - 1)) * 18.0
        return move_cost, slow_cost

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        direction = self._direction(payload)
        if target not in self.targets(battle, actor) or direction is None:
            return -100.0
        if target.skill_non_damage_effects_blocked():
            return -100.0
        move_cost, slow_cost = self._choice_costs(battle, target, direction)
        return min(move_cost, slow_cost) + 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 8.0

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (prompt.get("kind") != "required_option_selection" or actor.unit_id != context.get("target_unit_id")
                or self.owner is None or self.owner.unit_id != context.get("source_unit_id")):
            return None
        direction = (int(context.get("dx", 0)), int(context.get("dy", 0)))
        move, slow = self._choice_costs(battle, actor, direction)
        if choice not in {"move", "slow"}:
            return None
        cost = move if choice == "move" else slow
        if not move:
            return -cost

        from wujiang.tactical.rooms.ai_effect_late_scoring import r19_incoming_position_risk
        from wujiang.tactical.rooms.ai_probe import ai_probe_rollback

        with ai_probe_rollback(battle):
            battle.pending_damage_choice = None
            if choice == "move":
                if not self._move_recipient(battle, actor, direction):
                    cost = 0.0
            else:
                self._slow_recipient(battle, self.owner, actor)
            if not actor.alive:
                return -cost - 1000.0
            return -cost - r19_incoming_position_risk(battle, actor, until_next_enemy_end=True)

    def _move_recipient(self, battle: Battle, recipient: Unit, direction: tuple[int, int]) -> bool:
        destination = self.landing(battle, recipient, direction)
        if destination is None or destination == recipient.position:
            return True
        try:
            battle.move_unit(recipient, destination, via_skill=True, forced=True,
                             straight_only=True, max_distance=5, tags={self.code})
        except ActionError:
            return False
        return True

    @staticmethod
    def _slow_recipient(battle: Battle, source: Unit, recipient: Unit) -> None:
        for status in list(recipient.statuses):
            if isinstance(status, ScorpionEyeSlowStatus):
                recipient.remove_status(status, battle)
        recipient.add_status(ScorpionEyeSlowStatus(), source=source)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        direction = self._direction(payload)
        if target not in self.targets(battle, actor) or direction is None:
            return
        checked = battle.validate_target(actor, battle.effect_recipient(target), action_name=self.name,
                                         is_skill=True, is_hostile=True, ignore_shield=True,
                                         cannot_evade=True, damage_target=False, record_effect_on_validation=False,
                                         tags={"skill", self.code})
        if checked.cancelled or not _present(checked.target) or checked.target.skill_non_damage_effects_blocked():
            return
        recipient = checked.target
        if recipient.consume_one_shield():
            battle.record_shield_break_summary(actor, recipient, self.name)
            battle.emit_defense_visual_event(source=actor, target=recipient, action_name=self.name,
                                             defense_reason="shield_break")
            battle.log_public_event(f"{recipient.name} 的 1 层护盾被【{self.name}】贯穿并打碎。",
                                    source=actor, target=recipient)
        if battle.destroy_clone_for_skill_effect(recipient, source=actor, action_name=self.name):
            return
        battle.record_skill_effect(recipient)
        choice = battle.optional_position_choice(
            recipient, ["move", "slow"], action_name="千年眼：选择承受效果",
            kind="required_option_selection",
            choice_context={"source_unit_id": actor.unit_id, "target_unit_id": recipient.unit_id,
                            "dx": direction[0], "dy": direction[1],
                            "option_labels": {"move": "沿声明方向尽量移动5格", "slow": "速-3，持续3轮"}},
        )
        if choice == "move":
            if not self._move_recipient(battle, recipient, direction):
                battle.log_public_event(f"{recipient.name} 选择千年眼位移，但路径被阻。",
                                        source=actor, target=recipient)
            battle.log_public_event(f"{recipient.name} 选择千年眼：沿声明方向移动。",
                                    source=actor, target=recipient)
        elif choice == "slow":
            self._slow_recipient(battle, actor, recipient)
            battle.log_public_event(f"{recipient.name} 选择千年眼：速-3，持续3轮。",
                                    source=actor, target=recipient)


class ScorpionHeroKillTrait(Trait):
    def __init__(self) -> None:
        super().__init__("千年猎杀", "真正击破其他敌方武将后，永久每本人轮多普攻一次。")
        self.extra_attacks = 0

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + self.extra_attacks

    @staticmethod
    def qualifies(owner: Unit, target: Unit) -> bool:
        return (target.player_id != owner.player_id and not target.is_summon
                and not target.is_clone and not is_army_soldier(target))

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        owner = self.owner
        if (owner is None or not self.qualifies(owner, destroyed_unit)
                or str(getattr(destroyed_unit, "_destroying_source_unit_id", "")) != owner.unit_id):
            return
        self.extra_attacks += 1
        battle.log_public_event(f"{owner.name} 真正击破 {destroyed_unit.name}，此后每轮额外普攻+1。",
                                source=owner, target=destroyed_unit)


class ScorpionAIPolicy(HeroAIPolicy):
    def attack_followup_bonus(self, battle: Battle, actor: Unit, target: Unit,
                              payload: dict, expected_damage: float) -> float:
        recipient = battle.effect_recipient(target)
        if not ScorpionHeroKillTrait.qualifies(actor, recipient):
            return 0.0
        kill_probability = getattr(expected_damage, "kill_probability",
                                   float(expected_damage >= recipient.current_hp - 1e-9))
        if kill_probability <= 0 or not any(isinstance(trait, ScorpionHeroKillTrait)
                                            for trait in actor.iter_components()):
            return 0.0
        return 100.0 * kill_probability

    def skill_score_bonus(self, battle: Battle, actor: Unit, action: dict,
                          payload: dict, score: float) -> float:
        if payload.get("skill_code") != "pierce":
            return 0.0
        free = actor.skill_map().get("chess_synergy_pierce")
        if free is not None and free.can_use(battle, actor, {**payload, "skill_code": free.code})[0]:
            return -1e-6
        return 0.0
