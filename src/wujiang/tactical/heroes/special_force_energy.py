"""Public new-energy counters and shared skills for the Special Force family."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import PassiveEvasionSkill, positions_to_dict


class NewEnergyCounters(StatusEffect):
    def __init__(self, amount: int = 0) -> None:
        super().__init__("新能源计数点", "公开的新能源计数点；与魔和魔力点分开。")
        self.amount = max(0, int(amount))

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["amount"] = self.amount
        return data


class NewEnergyCapacity(Trait):
    def __init__(self, cap: int = 6) -> None:
        super().__init__("新能源容量", f"最多携带{cap}个新能源计数点。")
        self.cap = cap


def energy_of(unit: Unit) -> int:
    status = next((status for status in unit.statuses if isinstance(status, NewEnergyCounters)), None)
    return status.amount if status is not None else 0


def energy_capacity(unit: Unit) -> int | None:
    return next((trait.cap for trait in unit.traits if isinstance(trait, NewEnergyCapacity)), None)


def add_energy(unit: Unit, amount: int) -> int:
    if amount <= 0:
        return 0
    status = next((status for status in unit.statuses if isinstance(status, NewEnergyCounters)), None)
    if status is None:
        status = NewEnergyCounters()
        unit.add_status(status)
    capacity = energy_capacity(unit)
    added = min(amount, max(0, capacity - status.amount)) if capacity is not None else amount
    status.amount += added
    return added


def spend_energy(unit: Unit, amount: int) -> bool:
    if amount < 0 or energy_of(unit) < amount:
        return False
    if amount == 0:
        return True
    status = next(status for status in unit.statuses if isinstance(status, NewEnergyCounters))
    status.amount -= amount
    return True


def special_force_targets(battle: Battle, actor: Unit) -> list[Unit]:
    return [unit for unit in battle.player_units(actor.player_id)
            if unit is not actor and unit.alive and not unit.banished and unit.position is not None
            and "特警" in unit.name and battle.distance_between_units(actor, unit) <= actor.targeting_range()
            and (energy_capacity(unit) is None or energy_of(unit) < energy_capacity(unit))]


class NewEnergySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("special_new_energy", "新能源",
                         "每本人轮一次，给范内一个目标（包括自己）放置1个新能源计数点。",
                         max_uses_per_turn=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if unit.alive and not unit.banished
                and unit.position is not None
                and (unit is actor or battle.distance_between_units(actor, unit) <= actor.targeting_range())
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and (energy_capacity(unit) is None or energy_of(unit) < energy_capacity(unit))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "范内没有可放置新能源的目标。"
        if payload and payload.get("target_unit_id") and payload["target_unit_id"] not in {u.unit_id for u in self.targets(battle, actor)}:
            return False, "新能源目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in self.targets(battle, actor)
                if unit.unit_id == payload.get("target_unit_id")]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        target = targets[0]
        if target.player_id != actor.player_id:
            return -20.0
        return (55.0 if target is actor and energy_of(actor) == 0 else 28.0
                if "特警" in target.name else 0.0) - energy_of(target) * 4.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            raise ActionError("新能源目标已离开范围。")
        target = targets[0]
        added = add_energy(target, 1)
        battle.log_public_event(f"{actor.name} 给 {target.name} 放置{added}个新能源计数点。",
                                source=actor, target=target)


class EnergyExchangeSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("special_energy_exchange", "能源交换",
                         "每本人轮一次，把自己任意正数的新能源计数点转给范内其他名称含特警的友军。",
                         max_uses_per_turn=1, target_mode="ally")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return special_force_targets(battle, actor) if energy_of(actor) else []

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "没有可接收新能源的特警友军。"
        if payload and payload.get("target_unit_id") and payload["target_unit_id"] not in {u.unit_id for u in self.targets(battle, actor)}:
            return False, "能源交换目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in self.targets(battle, actor)
                if unit.unit_id == payload.get("target_unit_id")]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        target = targets[0]
        reserve = 1 if any(skill.code == "special_thrust" for skill in actor.skills) else 0
        transferable = min(max(0, energy_of(actor) - reserve),
                           (energy_capacity(target) if energy_capacity(target) is not None else 99)
                           - energy_of(target))
        return 18.0 * transferable - 12.0 if transferable else -20.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if prompt.get("kind") != "required_option_selection" or prompt.get("choice_context", {}).get("energy_exchange") != actor.unit_id:
            return None
        try:
            count = int(choice)
        except ValueError:
            return None
        return count * 4.0 - (5.0 if energy_of(actor) - count == 0 else 0.0)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            raise ActionError("能源交换目标已离开范围。")
        target = targets[0]
        cap = energy_capacity(target)
        maximum = min(energy_of(actor), (cap - energy_of(target)) if cap is not None else energy_of(actor))
        options = [str(number) for number in range(1, maximum + 1)]
        choice = battle.optional_position_choice(
            actor, options, action_name="能源交换：选择转移数量", kind="required_option_selection",
            choice_context={"source_unit_id": actor.unit_id, "energy_exchange": actor.unit_id,
                            "option_labels": {option: f"转移 {option} 个新能源计数点" for option in options}},
        )
        if choice not in options:
            return
        count = int(choice)
        if spend_energy(actor, count):
            added = add_energy(target, count)
            battle.log_public_event(f"{actor.name} 向 {target.name} 转移{added}个新能源计数点。",
                                    source=actor, target=target)


class ElectricEvasionSkill(PassiveEvasionSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "special_electric_evasion"
        self.name = "电流回避"
        self.description = "每本人轮一次，0魔回避1格。"
        self.mana_cost = 0
        self.max_uses_per_turn = 1
