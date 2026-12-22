"""R226 电子麒麟: permanent same-stat transfer and ten-point reallocation."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Skill, Stats, StatusEffect, Unit
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.stat_allocation import StatAllocation


ALLOCATION_TOTAL = 10
_ALLOCATION = StatAllocation.all_stats(ALLOCATION_TOTAL)
STATS = _ALLOCATION.order
LABELS = {"attack": "攻", "defense": "守", "speed": "速",
          "attack_range": "范", "mana": "魔上限"}
MINIMA = dict(zip(STATS, _ALLOCATION.minimums))


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _allocations() -> tuple[tuple[int, int, int, int, int], ...]:
    return tuple((attack, defense, speed, attack_range,
                  ALLOCATION_TOTAL - attack - defense - speed - attack_range)
                 for attack in range(1, 8) for defense in range(1, 8)
                 for speed in range(1, 8) for attack_range in range(1, 8)
                 if attack + defense + speed + attack_range <= ALLOCATION_TOTAL)


ALLOCATIONS = _allocations()


class KirinTransferDelta(StatusEffect):
    is_skill_effect = True

    def __init__(self, stat_name: str, amount: int) -> None:
        super().__init__("电子传导能力变化",
                         f"本场{LABELS[stat_name]}{'+' if amount > 0 else ''}{amount}。")
        self.stat_name = stat_name
        self.amount = amount

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + self.amount if stat_name == self.stat_name else value


class ElectronicTransferSkill(Skill):
    """Choose the same stat on both sides; a blocked recipient costs nothing."""
    public_option_text = "自身永久{choice}，范内另一名名称含「电子」的单位同项永久加 1。"

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("electronic_transfer", "电子传导",
                         "每本人轮一次：自身一项攻守速范或魔上限永久−1，范内名称含电子的另一单位同项永久+1。",
                         max_uses_per_turn=1, target_mode="unit")

    @staticmethod
    def stats(actor: Unit) -> list[str]:
        return [stat for stat in STATS if actor.stat(stat) > MINIMA[stat]]

    @staticmethod
    def targets(battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if unit is not actor and _present(unit)
                and "电子" in unit.name
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[str, Unit]:
        stat = str(payload.get("option_code") or payload.get("stat_name") or "")
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if stat not in self.stats(actor):
            raise ActionError("电子传导必须选择本人仍可降低的一项能力。")
        if target not in self.targets(battle, actor):
            raise ActionError("电子传导目标必须在当前范内，且名称含电子。")
        return stat, target

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.stats(actor) or not self.targets(battle, actor):
            return False, "没有可降低的能力或范内合法电子受体。"
        if payload and any(key in payload for key in ("option_code", "stat_name", "target_unit_id")):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for target in targets for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": True,
                              "prompt": "先选本人永久转出的能力，再选范内电子受体。",
                              "options": [{"code": stat, "label": LABELS[stat] + "−1"}
                                          for stat in self.stats(actor)]}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.selected(battle, actor, payload)[1]]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "option_code": stat, "target_unit_id": target.unit_id,
                 "x": target.position.x, "y": target.position.y}
                for target in self.targets(battle, actor) for stat in self.stats(actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            stat, target = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if target.player_id != actor.player_id or target.skill_non_damage_effects_blocked():
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        target_near = min((battle.distance_between_units(target, enemy) for enemy in enemies), default=99)
        actor_near = min((battle.distance_between_units(actor, enemy) for enemy in enemies), default=99)
        target_threatened = any(battle.distance_between_units(target, enemy)
                                <= enemy.stat("speed") + enemy.targeting_range() for enemy in enemies)
        actor_threatened = any(battle.distance_between_units(actor, enemy)
                               <= enemy.stat("speed") + enemy.targeting_range() for enemy in enemies)
        target_need = {
            "attack": 48 if target_near <= target.stat("speed") + target.targeting_range() else 12,
            "defense": 66 if target_threatened or target.current_hp <= target.max_health / 2 else 22,
            "speed": 43 if target_near > target.stat("speed") + target.targeting_range() else 12,
            "attack_range": 48 if target_near > target.stat("speed") + target.targeting_range() else 10,
            "mana": 55 if target.stat("mana") > 0 and any(skill.mana_cost > 0 for skill in target.skills) else 0,
        }[stat]
        actor_cost = {
            "attack": 34 if actor_near <= actor.stat("speed") + actor.targeting_range() else 18,
            "defense": 42 if actor_threatened or actor.current_hp <= actor.max_health / 2 else 22,
            "speed": 25 if actor_near > actor.stat("speed") + actor.targeting_range() else 14,
            "attack_range": 28 if actor_near > actor.stat("speed") + actor.targeting_range() else 16,
            "mana": 12,
        }[stat]
        value = target_need - actor_cost - 14
        return value if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        stat, target = self.selected(battle, actor, payload)
        checked = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=target.player_id != actor.player_id)
        if checked.cancelled:
            return
        target = checked.target
        loss = KirinTransferDelta(stat, -1)
        actor.add_status(loss, source=actor)
        if loss not in actor.statuses:
            return
        gain = KirinTransferDelta(stat, 1)
        target.add_status(gain, source=actor)
        if gain not in target.statuses:
            actor.remove_status(loss, battle)
            return
        actor.clamp_mana()
        battle.record_skill_effect(target)
        battle.log_public_event(f"{actor.name} 向{target.name}传导1点{LABELS[stat]}。",
                                source=actor, target=target)


class QuantumReallocationSkill(Skill):
    """Four compact numeric prompts cover every legal five-stat allocation."""

    requires_choice_replay_when_used = True
    requires_damage_choice = True
    ai_optional_choice_owned = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("quantum_reallocation", "量子化",
                         "每3本人轮一次。取消旧状态的能力修正，重新分配10点。攻、守、速、范各至少1点，其余点数归魔上限。",
                         cooldown_turns=3, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False,
                "allocation": _ALLOCATION.from_base(actor.base_stats)}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    @staticmethod
    def _mana_transfer_valuable(battle: Battle, actor: Unit) -> bool:
        return any(unit is not actor and unit.player_id == actor.player_id
                   and _present(unit) and "电子" in unit.name and unit.stat("mana") > 0
                   and battle.distance_between_units(actor, unit) <= 4
                   for unit in battle.all_units())

    def allocation_value(self, battle: Battle, actor: Unit,
                         values: tuple[int, int, int, int, int]) -> float:
        attack, defense, speed, attack_range, mana = values
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearest = min((battle.distance_between_units(actor, unit) for unit in enemies), default=8)
        reach = speed + attack_range
        threatened = any(battle.distance_between_units(actor, enemy)
                         <= enemy.stat("speed") + enemy.targeting_range() for enemy in enemies)
        low_hp = actor.current_hp <= actor.max_health / 2
        mana_value = 13.0 if self._mana_transfer_valuable(battle, actor) else -32.0
        return (attack * (12.0 if reach >= nearest else 3.0)
                + defense * (12.0 if threatened or low_hp else 4.0)
                + min(speed, nearest) * 4.0 + min(attack_range, nearest) * 4.0
                + (35.0 if reach >= nearest else -7.0 * min(4, nearest - reach))
                + mana * mana_value)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        current = tuple(int(actor.stat(stat)) for stat in STATS)
        best = max(self.allocation_value(battle, actor, values) for values in ALLOCATIONS)
        return best - self.allocation_value(battle, actor, current) - 12.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (prompt.get("kind") != "required_option_selection"
                or context.get("quantum_reallocation") != actor.unit_id):
            return None
        try:
            prefix = tuple(int(value) for value in context.get("selected", ())) + (int(choice),)
        except (TypeError, ValueError):
            return -1000.0
        options = [values for values in ALLOCATIONS if values[:len(prefix)] == prefix]
        return max((self.allocation_value(battle, actor, values) for values in options),
                   default=-1000.0)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        selected: list[int] = []
        remaining = ALLOCATION_TOTAL
        for index, stat in enumerate(STATS[:4]):
            minimum_rest = 3 - index
            options = [str(value) for value in range(1, remaining - minimum_rest + 1)]
            choice = battle.optional_position_choice(
                actor, options, action_name=f"量子化：分配{LABELS[stat]}（余{remaining}点）",
                kind="required_option_selection",
                choice_context={"quantum_reallocation": actor.unit_id,
                                "selected": list(selected), "stat_name": stat,
                                "remaining": remaining,
                                "allocation": _ALLOCATION.from_base(actor.base_stats, selected),
                                "option_labels": {option: f"{LABELS[stat]} {option}；余{remaining-int(option)}点"
                                                  for option in options}},
            )
            if choice not in options:
                return
            value = int(choice)
            selected.append(value)
            remaining -= value
        allocation = (*selected, remaining)
        if allocation not in ALLOCATIONS:
            raise ActionError("量子化能力分配不满足总点数或下限。")
        for status in tuple(actor.statuses):
            status.stat_modifiers_suppressed = True
        actor.base_stats = Stats(*allocation)
        actor.clamp_mana()
        battle.log_public_event(
            f"{actor.name} 量子化重分配：攻{allocation[0]}守{allocation[1]}速{allocation[2]}范{allocation[3]}魔{allocation[4]}。",
            source=actor, target=actor)
