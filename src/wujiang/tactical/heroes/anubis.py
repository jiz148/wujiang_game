"""R288 Anubis: declare a visible skill, borrow one free use, then restrict the sky."""

from __future__ import annotations

from copy import copy
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleComponent, Position, Skill, StatusEffect, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect


def _source_skill(source: Unit, code: str) -> Skill | None:
    return next((skill for skill in source.action_skills() if skill.code == code), None)


def _fresh_borrowed_skill(source: Unit, skill: Skill, actor: Unit) -> Skill:
    """Prefer a fresh source definition, preserving special constructor settings."""
    build = getattr(source, "build_skills", None)
    fresh = (next((item for item in build() if item.code == skill.code), None)
             if callable(build) else None)
    borrowed = fresh if fresh is not None else copy(skill)
    if borrowed is skill or fresh is None:
        BattleComponent.__init__(borrowed, borrowed.name, borrowed.description)
    borrowed.uses_this_turn = 0
    borrowed.uses_this_battle = 0
    borrowed.cooldown_remaining = 0
    borrowed._uses_turn_number = None
    return borrowed.bind(actor)


class CabinetGrantStatus(StatusEffect):
    """The declaration remains visible for two owner turns; its free use is separate."""

    def __init__(self, code: str, borrowed: Skill | None) -> None:
        super().__init__("黄金柜宣告", "宣告技能在本轮及下一本人轮内有一次额外免费使用。")
        self.declared_code = code
        self.borrowed_skill = borrowed
        self.available = True
        self.owner_turns_remaining = 2

    def extra_turn_skill_use_available(self, battle: Battle, actor: Unit, skill: Skill) -> bool:
        return actor is self.owner and self.available and skill.code == self.declared_code

    def consume_extra_turn_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        self.available = False
        battle.log_public_event(f"{actor.name} 免费使用黄金柜宣告的【{skill.name}】。", source=actor)

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill is self.borrowed_skill and not self.available:
            return True, "黄金柜授予的技能次数已用完。"
        return False, ""

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if self.owner is not None and battle.unit_belongs_to_current_turn(self.owner):
            self.owner_turns_remaining -= 1
            if self.owner_turns_remaining <= 0:
                self.owner.remove_status(self, battle)

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None and self.borrowed_skill is not None:
            if self.borrowed_skill in self.owner.skills:
                self.owner.skills.remove(self.borrowed_skill)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data.update(declared_skill_code=self.declared_code,
                    free_uses_remaining=int(self.available),
                    owner_turns_remaining=self.owner_turns_remaining)
        return data


def _grant(actor: Unit) -> CabinetGrantStatus | None:
    return next((status for status in actor.statuses if isinstance(status, CabinetGrantStatus)), None)


class GoldenCabinetSkill(Skill):
    public_grant_note = "本轮及下一本人轮内，额外免费使用一次"
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("golden_cabinet", "阿奴比斯的黄金柜",
                         "每2本人轮一次：宣告场上一个公开技能，在本轮及下一本人轮额外免费使用一次。",
                         cooldown_turns=2, target_mode="self")

    def visible_skill_sources(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if unit.alive and unit.position is not None and not unit.banished
                and battle.skill_can_select_rider(actor, self, unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and any(skill.code for skill in unit.action_skills())]

    def choices(self, battle: Battle, actor: Unit) -> list[tuple[Unit, Skill]]:
        return [(source, skill) for source in self.visible_skill_sources(battle, actor)
                for skill in source.action_skills() if skill.code]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        choices = self.choices(battle, actor)
        if not choices:
            return False, "场上没有可宣告的公开技能。"
        if payload and ("target_unit_id" in payload or "copied_skill_code" in payload):
            pair = (str(payload.get("target_unit_id") or ""),
                    str(payload.get("copied_skill_code") or ""))
            if not any((source.unit_id, skill.code) == pair for source, skill in choices):
                return False, "请选择场上可见单位的一项公开技能。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        sources = self.visible_skill_sources(battle, actor)
        return {"cells": positions_to_dict([cell for source in sources for cell in battle.unit_cells(source)]),
                "target_unit_ids": [source.unit_id for source in sources],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_skill_declare", "prompt": "选择要收入黄金柜的公开技能。",
                              "verb": "宣告", "targets": [
                                  {"unit_id": source.unit_id, "name": source.name,
                                   "skills": [{"code": skill.code, "name": skill.name}
                                              for skill in source.action_skills() if skill.code]}
                                  for source in sources]}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        source = battle.units.get(str(payload.get("target_unit_id") or ""))
        return battle.unit_cells(source) if source is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": source.unit_id, "copied_skill_code": skill.code}
                for source, skill in self.choices(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        pair = (str(payload.get("target_unit_id") or ""),
                str(payload.get("copied_skill_code") or ""))
        selected = next(((source, skill) for source, skill in self.choices(battle, actor)
                         if (source.unit_id, skill.code) == pair), None)
        if selected is None:
            return -1000.0
        _, skill = selected
        own = actor.skill_map().get(skill.code)
        enemy_count = sum(1 for unit in battle.enemy_units(actor.player_id)
                          if unit.alive and unit.position is not None and not unit.banished)
        enemy_has_code = any(skill.code in unit.skill_map() for unit in battle.enemy_units(actor.player_id))
        if own is not None and (own.cooldown_remaining > 1 or
                                (own.max_uses_per_battle is not None and
                                 own.uses_this_battle >= own.max_uses_per_battle)):
            return -100.0
        value = (31.0 if own is None else 23.0) + min(3.0, skill.mana_cost) * 8.0
        value += 16.0 if skill.target_mode in {"enemy", "cell", "unit"} else 8.0
        if skill.timing in {"passive", "reaction"}:
            value -= 9.0
        if skill.code == self.code:
            value -= 35.0
        if skill.code == "sky_sandstorm":
            value -= 20.0
        value += min(3, enemy_count) * (11.0 if not enemy_has_code else -5.0)
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        source_id = str(payload.get("target_unit_id") or "")
        code = str(payload.get("copied_skill_code") or "")
        source = battle.units.get(source_id)
        if source is None:
            source = next((unit for unit in battle.destroyed_units if unit.unit_id == source_id), None)
        elif not battle.skill_can_select_rider(actor, self, source):
            raise ActionError("黄金柜不能直接宣告坐骑上单位的技能。")
        skill = _source_skill(source, code) if source is not None else None
        if skill is None:
            raise ActionError("黄金柜宣告的来源技能已不可辨认。")
        old = _grant(actor)
        if old is not None:
            actor.remove_status(old, battle)
        borrowed = None
        if code not in actor.skill_map():
            borrowed = _fresh_borrowed_skill(source, skill, actor)
            actor.skills.append(borrowed)
        actor.add_status(CabinetGrantStatus(code, borrowed), source=actor)
        battle.log_public_event(f"{actor.name} 从{source.name}宣告【{skill.name}】收入黄金柜。",
                                source=actor)


class SkySandstormEffect(SimpleGlobalWeatherEffect):
    ignores_direct_effect_immunity = True

    def __init__(self, allowed_code: str) -> None:
        super().__init__("天神的狂沙", duration=2, marker="沙")
        self.allowed_code = allowed_code
        self.description = f"全场只能使用黄金柜宣告的技能：{allowed_code}；持续2个全局英雄轮。"

    def merge_into_existing(self, battle: Battle, existing_effects: list[Any]) -> bool:
        for effect in existing_effects:
            if isinstance(effect, SkySandstormEffect):
                effect.allowed_code = self.allowed_code
                effect.duration = 2
                battle.log_public_event(f"天神的狂沙刷新，只允许技能【{self.allowed_code}】。")
                return True
        return False

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if skill.code != self.allowed_code:
            return True, f"天神的狂沙期间只能使用黄金柜宣告的技能【{self.allowed_code}】。"
        return False, ""


class SkySandstormSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("sky_sandstorm", "天神的狂沙",
                         "每2本人轮一次，仅本人轮起手：全场天气2轮，仅允许黄金柜宣告的技能。",
                         cooldown_turns=2, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.move_used or actor.attacks_used or actor.performed_active_skill:
            return False, "天神的狂沙只能在本人回合开始时使用。"
        if _grant(actor) is None:
            return False, "先用黄金柜宣告一个技能。"
        return True, ""

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        grant = _grant(actor)
        if grant is None:
            return -1000.0
        allowed = grant.declared_code
        value = 12.0
        for unit in battle.all_units():
            if not unit.alive or unit.position is None or unit.banished:
                continue
            lost = sum(1 for skill in unit.action_skills()
                       if skill.code != allowed and skill.timing in {"active", "instant", "passive"})
            value += (min(5, lost) * (17.0 if unit.player_id != actor.player_id else -12.0))
            if allowed in unit.skill_map():
                value += -14.0 if unit.player_id != actor.player_id else 12.0
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        grant = _grant(actor)
        if grant is None:
            raise ActionError("黄金柜尚未宣告技能。")
        battle.add_field_effect(SkySandstormEffect(grant.declared_code), source=actor)
        battle.log_public_event(f"{actor.name} 令全场只能使用【{grant.declared_code}】。", source=actor)
