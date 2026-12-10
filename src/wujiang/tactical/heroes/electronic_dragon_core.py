"""R229 electronic core: give another mecha stats and independently usable skills."""

from __future__ import annotations

from copy import copy
from typing import Any

from wujiang.tactical.engine.core import Battle, Skill, Unit
from wujiang.tactical.heroes.common import MachineGunSkill, positions_to_dict


_STATS = ("attack", "defense", "speed", "attack_range", "mana")
_STAT_CAP = 10


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _printed_core_skills(actor: Unit) -> list[Skill]:
    return [skill for skill in actor.skills
            if skill.code in {"machine_gun", "ion_shield", "electronic_multiform_dragon"}
            and not getattr(skill, "_electronic_core_borrowed", False)]


class CoreGrantedMachineGunSkill(MachineGunSkill):
    """The separately counted core gun keeps its own AI pattern contract."""

    ai_payload_value_owned = True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]
        return sorted(payloads, key=lambda payload: self.ai_payload_value(battle, actor, payload),
                      reverse=True)

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_line(battle, actor, payload)
        except Exception:
            return -1000.0
        score = -9.0
        for target in battle.effect_units_at_cells(cells):
            if target.magic_immunity:
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            value = damage * 105.0 + (18.0 if target.total_shields() else 0.0)
            score += value if target.player_id != actor.player_id else -value * 1.5
        return score

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


def _fresh_borrowed_skill(source: Skill, recipient: Unit, grant_number: int,
                          origin_unit_id: str) -> Skill:
    granted = CoreGrantedMachineGunSkill() if source.code == "machine_gun" else copy(source)
    granted.code = f"core_grant__{origin_unit_id}__{grant_number}__{source.code}"
    granted.name = f"核心增授·{source.name}"
    granted.description = source.description
    granted.uses_this_turn = 0
    granted.uses_this_battle = 0
    granted.cooldown_remaining = 0
    granted._uses_turn_number = None
    granted._electronic_core_borrowed = True
    granted.source_skill_code = source.code
    if hasattr(granted, "ai_area_bonus_codes"):
        granted.ai_area_bonus_codes = frozenset({granted.code})
    if isinstance(granted, ElectronicMultiformDragonSkill):
        granted.source_definitions = list(getattr(source, "source_definitions", ()) or
                                          _printed_core_skills(source.owner))
    return granted.bind(recipient)


class ElectronicMultiformDragonSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("electronic_multiform_dragon", "电子多变龙",
                         "使范内另一名己方机甲的攻守速范魔各增加本单位相应能力，每项最高到10，并可每回合额外使用本单位的技能。",
                         target_mode="ally")
        self.source_definitions: list[Skill] = []

    def _stat_gains(self, actor: Unit, recipient: Unit) -> dict[str, float]:
        return {name: max(0, min(actor.stat(name), _STAT_CAP - getattr(recipient.base_stats, name)))
                for name in _STATS}

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id)
                if unit is not actor and _present(unit) and unit.qualifies_as_race("机甲")
                and battle.distance_between_units(actor, unit) <= actor.targeting_range()
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = {unit.unit_id for unit in self.targets(battle, actor)}
        if not targets:
            return False, "范内没有其他可增幅的己方机甲。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in targets:
            return False, "电子多变龙只能作用于范内另一名己方机甲。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True,
                "stat_bonus": {name: actor.stat(name) for name in _STATS},
                "granted_skill_codes": [skill.code for skill in
                                        (self.source_definitions or _printed_core_skills(actor))]}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        survival = min(1.0, max(0.15, target.current_hp / max(target.max_health, 0.01)))
        gains = self._stat_gains(actor, target)
        stat_value = (gains["attack"] * 35 + gains["defense"] * 30
                      + gains["speed"] * 24 + gains["attack_range"] * 16
                      + gains["mana"] * 5)
        skill_value = 28.0 * len(self.source_definitions or _printed_core_skills(actor))
        return (stat_value + skill_value) * survival - 24.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id") or
                                      payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            battle.log_public_event(f"{actor.name} 的电子多变龙目标已离开有效范围。", source=actor)
            return
        outcome = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                         is_hostile=False, record_effect_on_validation=False)
        recipient = outcome.target
        if (outcome.cancelled or not _present(recipient) or recipient.player_id != actor.player_id
                or not recipient.qualifies_as_race("机甲")
                or recipient.skill_non_damage_effects_blocked()):
            battle.log_public_event(outcome.reason or f"{target.name} 未接受电子多变龙。",
                                    source=actor, target=target)
            return
        bonuses = self._stat_gains(actor, recipient)
        definitions = self.source_definitions or _printed_core_skills(actor)
        grant_number = int(getattr(recipient, "_electronic_core_grants", 0)) + 1
        recipient._electronic_core_grants = grant_number
        for name, bonus in bonuses.items():
            setattr(recipient.base_stats, name, getattr(recipient.base_stats, name) + bonus)
        for skill in definitions:
            recipient.skills.append(_fresh_borrowed_skill(skill, recipient, grant_number, actor.unit_id))
        battle.record_skill_effect(recipient)
        growth = "，能力值提升" if any(bonuses.values()) else ""
        battle.log_public_event(f"{recipient.name} 受到电子多变龙增幅{growth}，获得额外技能。",
                                source=actor, target=recipient)
