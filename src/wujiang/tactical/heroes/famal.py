"""R163 法玛尔: conserved stat transformation, antlers, and paid giant form."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, QueuedAction,
    Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    FlyingTrait, match_payload_pattern, payload_cells, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.stat_allocation import StatAllocation


_BASE_STATS = {"attack": 4, "defense": 4, "attack_range": 4}


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class FamalDistribution(StatusEffect):
    def __init__(self, attack: int, defense: int, attack_range: int) -> None:
        super().__init__("法玛尔能力转化", "本人轮初在攻、守、范间守恒分配12点；各项1–7。")
        self.values = {"attack": attack, "defense": defense, "attack_range": attack_range}

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + self.values[stat_name] - _BASE_STATS[stat_name] if stat_name in self.values else value

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["allocation"] = dict(self.values)
        return data


class FamalRebalanceTrait(Trait):
    allocation = StatAllocation.attack_defense_range(total=12, maximum=7)
    ai_optional_choice_owned = True
    requires_initial_turn_choice = True
    requires_damage_choice = True

    def __init__(self) -> None:
        super().__init__("攻守范转化", "每本人进攻回合开始时可守恒分配攻、守、范共12点，各项最多7。")

    @staticmethod
    def allocations() -> list[tuple[int, int, int]]:
        return [(attack, defense, 12 - attack - defense)
                for attack in range(1, 8) for defense in range(1, 8)
                if 1 <= 12 - attack - defense <= 7]

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if not _present(owner):
            return
        giant = owner.get_status("法玛尔巨大化")
        if isinstance(giant, FamalGiantStatus):
            giant.on_owner_turn_start(battle)
        status = owner.get_status("法玛尔能力转化")
        current = tuple(status.values[key] for key in _BASE_STATS) if isinstance(status, FamalDistribution) else (4, 4, 4)
        options = [f"{a},{d},{r}" for a, d, r in self.allocations()]
        chosen = battle.optional_position_choice(
            owner, options, action_name="法玛尔：分配攻守范共12点", kind="required_option_selection",
            choice_context={"famal_rebalance": owner.unit_id,
                            "allocation": self.allocation.describe(current),
                            "option_labels": {option: "攻{} 守{} 范{}".format(*option.split(","))
                                              for option in options}},
        )
        if chosen not in options:
            return
        values = tuple(int(value) for value in chosen.split(","))
        if values == current:
            return
        if status is not None:
            owner.remove_status(status, battle)
        owner.add_status(FamalDistribution(*values), source=owner)
        battle.log_public_event(f"{owner.name} 将攻守范转化为{values}。", source=owner, target=owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (actor is not self.owner or prompt.get("kind") != "required_option_selection"
                or (prompt.get("choice_context") or {}).get("famal_rebalance") != actor.unit_id):
            return None
        try:
            attack, defense, attack_range = (int(value) for value in choice.split(","))
        except (ValueError, TypeError):
            return None
        if (attack, defense, attack_range) not in self.allocations():
            return None
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearest = min((battle.distance_between_units(actor, unit) for unit in enemies), default=attack_range)
        low_hp = actor.current_hp <= actor.max_health / 2
        current = actor.get_status("法玛尔能力转化")
        old = tuple(current.values[key] for key in _BASE_STATS) if isinstance(current, FamalDistribution) else (4, 4, 4)
        return (attack * (5.0 if nearest <= attack_range else 2.0)
                + defense * (8.0 if low_hp else 4.0)
                + min(attack_range, nearest) * 5.0
                + (18.0 if attack_range >= nearest else -6.0 * (nearest - attack_range))
                + (2.0 if (attack, defense, attack_range) == old else 0.0))


class FamalGiantStatus(StatusEffect):
    suppresses_native_flying = True

    def __init__(self, opened_turn: int) -> None:
        super().__init__("法玛尔巨大化", "攻守范各+1，原生飞行无效；每后续本人轮初魔−1。")
        self.last_paid_turn = opened_turn

    def bind(self, owner: Unit) -> "FamalGiantStatus":
        super().bind(owner)
        FlyingTrait.refresh_flight_state(owner, suppressing=True)
        return self

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            FlyingTrait.refresh_flight_state(self.owner)

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in _BASE_STATS else value

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or self not in owner.statuses or battle.turn_number <= self.last_paid_turn:
            return
        if owner.current_mana < 1:
            owner.remove_status(self, battle)
            battle.log_public_event(f"{owner.name} 魔不足，巨大化自动关闭。", source=owner, target=owner)
            return
        owner.spend_mana(1)
        self.last_paid_turn = battle.turn_number
        battle.log_public_event(f"{owner.name} 为维持巨大化支付1魔。", source=owner, target=owner)


class FamalGiantSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("famal_giant_form", "巨大化",
                         "本人轮开局每轮最多切换一次；开启花1魔，攻守范各+1，失去原生飞行；后续每本人轮初花1魔。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.move_used or actor.attacks_used or actor.performed_active_skill:
            return False, "巨大化只能在本人进攻回合开始时切换。"
        return True, ""

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        return 0.0 if actor.has_status("法玛尔巨大化") else 1.0

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [actor]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        active = actor.has_status("法玛尔巨大化")
        if active:
            return 32.0 if actor.current_mana <= 1 else -30.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        near = min((battle.distance_between_units(actor, unit) for unit in enemies), default=99)
        return (24.0 + (18.0 if near <= actor.targeting_range() + 1 else 0.0)
                - (25.0 if actor.current_mana <= 1 else 0.0))

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        existing = actor.get_status("法玛尔巨大化")
        if existing is not None:
            actor.remove_status(existing, battle)
            battle.log_public_event(f"{actor.name} 解除巨大化并恢复原生飞行。", source=actor, target=actor)
            return
        actor.add_status(FamalGiantStatus(battle.turn_number), source=actor)
        battle.log_public_event(f"{actor.name} 开启巨大化，攻守范各+1且原生飞行失效。",
                                source=actor, target=actor)


def _resolve_antler_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
    if not _present(target):
        return
    cells_hit = battle.unit_hit_count_for_cells(target, queued.target_cells)
    if not cells_hit:
        return
    ctx = battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"),
        is_skill=True, ignore_shield=True, action_name="鹿角",
        area_cell_hits=cells_hit,
        tags={"skill", "famal_antler"}))
    if not ctx.cancelled:
        battle.heal(HealContext(source=actor, target=actor, amount=0.25,
                                action_name="鹿角命中回血", tags={"skill", "famal_antler"}))


class FamalAntlerSkill(Skill):
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("famal_antler", "鹿角",
                         "每4本人轮一次；选范内远程2×2区域，棋盘边缘按实际格子；破魔造成当前攻技能伤，每命中一名回复1/4血。",
                         cooldown_turns=4, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 2, 2)

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        cells = payload_cells(payload)
        if len(cells) != len(set(cells)):
            raise ActionError("鹿角不能重复选择同一个格子。")
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "范内没有合法鹿角区域。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "鹿角区域不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update(target_unit_ids=[], secondary_cells=[], requires_target=True)
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def queued_payload_metadata(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.chosen(battle, actor, payload)
        return {"declared_antler_cells": positions_to_dict(cells),
                "declared_antler_targets": [unit.unit_id for unit in battle.effect_units_at_cells(cells)]}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            area = self.chosen(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        return self._area_value(battle, actor, area)

    def _area_value(self, battle: Battle, actor: Unit, area: list[Position]) -> float:
        value = -18.0
        for unit in battle.effect_units_at_cells(area):
            amount = 55.0 + (20.0 if actor.current_hp < actor.max_health else 0.0)
            if unit.magic_immunity:
                amount *= 0.2
            value += amount if unit.player_id != actor.player_id else -amount * 1.6
        return value

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        patterns = sorted(self.patterns(battle, actor),
                          key=lambda area: self._area_value(battle, actor, area), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(area)} for area in patterns[:24]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        area = (battle.payload_positions(payload, "declared_antler_cells")
                if "declared_antler_cells" in payload else self.chosen(battle, actor, payload))
        targets = battle.effect_units_at_cells(area)
        if "declared_antler_targets" in payload:
            frozen_ids = set(payload["declared_antler_targets"])
            targets = [unit for unit in targets if unit.unit_id in frozen_ids]
        for target in targets:
            battle.queue_skill_effect_action(
                actor=actor, display_name="鹿角", effect_code="famal_antler_hit",
                payload={"target_unit_id": target.unit_id, "ignore_shield": True},
                target_units=[target], target_cells=area,
                include_cell_units=False, hostile=target.player_id != actor.player_id,
                effect_resolver=_resolve_antler_hit)
