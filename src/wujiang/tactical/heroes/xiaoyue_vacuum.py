"""R140 vacuum storage and no-mana release of captured active skills."""

from __future__ import annotations

from copy import copy
from contextlib import contextmanager
from typing import Any, Iterator

from wujiang.tactical.engine.core import ActionError, Battle, Position, Skill, Unit
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, pattern_signature,
)
from wujiang.tactical.heroes.mechanics.mimic import MimicSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


class XiaoyueReleaseSkill(MimicSkill):
    """Use the normal copied-skill player flow with a free-mana payment policy."""

    public_copy_no_mana = True

    @property
    def public_duration(self):
        return f"储存至第 {self.owner_turn_ends_left} 次本人轮末" if self.owner_turn_ends_left else ""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    excluded_codes = MimicSkill.excluded_codes | {"xiaoyue_vacuum", "xiaoyue_release"}

    def __init__(self) -> None:
        super().__init__()
        self.code = "xiaoyue_release"
        self.name = "放出"
        self.description = "每本人回合最多五次；从当前吸尘器储存的主动技能中选一项，免其魔费施放。"
        self.max_uses_per_turn = 5
        self.stored_sources: dict[str, Unit] = {}
        self.stored_definitions: dict[tuple[str, str], Skill] = {}
        self.owner_turn_ends_left = 0

    def copyable(self, skill: Skill) -> bool:
        return skill.timing == "active" and skill.code not in self.excluded_codes

    def store(self, actor: Unit, source: Unit, skill: Skill) -> None:
        if not self.copyable(skill):
            return
        self.stored_sources[source.unit_id] = source
        self.stored_definitions[source.unit_id, skill.code] = skill
        self.borrowed_skill(actor, source, skill.code)
        self.owner_turn_ends_left = 2

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [source for source_id, source in self.stored_sources.items()
                if any(key[0] == source_id for key in self.stored_definitions)]

    def source_skills(self, source: Unit) -> list[Skill]:
        return [skill for (source_id, _), skill in self.stored_definitions.items()
                if source_id == source.unit_id]

    def borrowed_skill(self, actor: Unit, source: Unit, code: str) -> Skill:
        definition = self.stored_definitions.get((source.unit_id, code))
        if definition is None:
            raise ActionError("技能不在当前吸尘器的储存列表中。")
        own = actor.skill_map().get(code)
        if own is not None and own is not self:
            return own
        if code not in self.borrowed:
            fresh = next((skill for skill in source.build_skills() if skill.code == code), None)
            if fresh is None:
                fresh = copy(definition)
                fresh.uses_this_turn = fresh.uses_this_battle = 0
                fresh.cooldown_remaining = 0
                fresh._uses_turn_number = None
            fresh.bind(actor)
            self.borrowed[code] = fresh
        return self.borrowed[code]

    @contextmanager
    def copying(self, actor: Unit, copied: Skill,
                *, reserve_point: bool = False) -> Iterator[None]:
        original_skills = actor.skills
        had_override = "mana_cost_for_payload" in copied.__dict__
        previous_override = copied.__dict__.get("mana_cost_for_payload")
        actor.skills = original_skills if copied in original_skills else [*original_skills, copied]
        copied.mana_cost_for_payload = lambda battle, caster, payload=None: 0.0
        try:
            yield
        finally:
            actor.skills = original_skills
            if had_override:
                copied.mana_cost_for_payload = previous_override
            else:
                copied.__dict__.pop("mana_cost_for_payload", None)

    def _target_skill(self, battle: Battle, actor: Unit,
                      payload: dict[str, Any]) -> tuple[Unit, Skill, dict[str, Any]]:
        source_id = str(payload.get("mimic_source_id") or payload.get("target_unit_id") or "")
        code = str(payload.get("mimic_skill_code") or payload.get("copied_skill_code") or "")
        source = self.stored_sources.get(source_id)
        if source is None or (source_id, code) not in self.stored_definitions:
            raise ActionError("只能放出仍在吸尘器中储存的主动技能。")
        copied = self.borrowed_skill(actor, source, code)
        inner = dict(payload.get("mimic_payload") or payload.get("copied_payload") or {})
        for key in list(inner):
            if key.startswith(("declared_", "_")) or key in {
                "resources_prepaid", "queued_resolution", "resolved_target_unit_id", "declaration_id"
            }:
                inner.pop(key)
        inner.update(type="skill", unit_id=actor.unit_id, skill_code=copied.code)
        return source, copied, inner

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = Skill.can_use(self, battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.stored_definitions:
            return False, "吸尘器尚未储存主动技能。"
        if not payload:
            return True, ""
        if not (payload.get("mimic_skill_code") or payload.get("copied_skill_code")):
            return False, "请选择要放出的技能及实际目标。"
        try:
            _, copied, inner = self._target_skill(battle, actor, payload)
            with self.copying(actor, copied):
                ok, reason = copied.can_use(battle, actor, inner)
                if not ok:
                    return ok, reason
                self.validate_inner_selection(battle, actor, copied, inner)
                return True, ""
        except (ActionError, AttributeError, KeyError, TypeError, ValueError) as exc:
            return False, str(exc)

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> None:
        if not payload.get("mimic_source_id") or not payload.get("queued_resolution"):
            ok, reason = self.can_use(battle, actor, payload)
            if not ok:
                raise ActionError(reason)
            payload.update(self.build_wrapped_action(battle, actor, payload).payload)
        copied = self.declared_skill(actor, payload)
        with self.copying(actor, copied):
            copied.prepay_resources(battle, actor, payload["copied_payload"])
        self.sync_turn_scope(battle)
        self.uses_this_turn += 1
        self.uses_this_battle += 1

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = super().preview(battle, actor)
        for entry in (preview.get("selection") or {}).get("targets", []):
            for definition in entry.get("skills", []):
                action = definition["action"]
                action["available"] = not bool(action.get("reason"))
                action["mana_cost"] = 0
        return preview

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        shared = context.require_shared()
        battle, actor = context.battle, context.actor
        payloads = []
        for source in self.targets(battle, actor):
            for definition in self.source_skills(source):
                copied = self.borrowed_skill(actor, source, definition.code)
                with self.copying(actor, copied):
                    action = shared.copied_skill_action(battle, actor, copied)
                    inners = shared.skill_payloads_for_action(battle, actor, action)
                for inner in inners:
                    payload = {"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": self.code, "target_unit_id": source.unit_id,
                               "mimic_skill_code": copied.code, "copied_payload": inner}
                    if shared.payload_is_legal(battle, payload):
                        payloads.append(payload)
        return payloads

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        from wujiang.tactical.rooms.simple_ai import _skill_from_preview
        from wujiang.tactical.rooms.tendency.decide import _skill_payload

        payloads = []
        for entry in (action.get("preview") or self.preview(battle, actor)).get(
                "selection", {}).get("targets", []):
            source = self.stored_sources.get(str(entry.get("unit_id") or ""))
            if source is None:
                continue
            for definition in entry.get("skills", []):
                if not definition["action"].get("available"):
                    continue
                copied = self.borrowed_skill(actor, source, definition["code"])
                with self.copying(actor, copied):
                    inners = (_skill_from_preview(battle, actor, definition["action"]),
                              _skill_payload(battle, actor, definition["action"]))
                for inner in inners:
                    if inner is None:
                        continue
                    wrapped = {"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": self.code, "target_unit_id": source.unit_id,
                               "mimic_skill_code": copied.code, "copied_payload": inner}
                    if self.can_use(battle, actor, wrapped)[0] and wrapped not in payloads:
                        payloads.append(wrapped)
        return payloads

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        _, copied, inner = self._target_skill(battle, actor, payload)
        with self.copying(actor, copied):
            value = copied.ai_payload_value(battle, actor, inner)
        return float(value) if value is not None else 20.0

    def ai_priority_score(self, context: Any) -> float:
        try:
            _, copied, inner = self._target_skill(context.battle, context.actor, context.payload)
            if not self.can_use(context.battle, context.actor, context.payload)[0]:
                return -1000.0
            with self.copying(context.actor, copied):
                action = context.shared.copied_skill_action(context.battle, context.actor, copied)
                return context.shared.copied_skill_score(context, action, inner) - 5.0
        except (ActionError, AttributeError, KeyError, TypeError, ValueError):
            return -1000.0

    def on_owner_turn_end(self, battle: Battle) -> None:
        super().on_owner_turn_end(battle)
        if self.owner_turn_ends_left > 0:
            self.owner_turn_ends_left -= 1
            if self.owner_turn_ends_left == 0:
                self.stored_sources.clear()
                self.stored_definitions.clear()


class XiaoyueVacuumSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("xiaoyue_vacuum", "吸尘器",
                         "每本人回合一次；从当前范起选可裁边5×10区域，破魔且不可回避地储存命中武将的主动技能副本至下本人回合末。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        patterns = (remote_rectangle_patterns(battle, actor, 5, 10)
                    + remote_rectangle_patterns(battle, actor, 10, 5))
        seen = set()
        result = []
        for pattern in patterns:
            key = pattern_signature(pattern)
            if key not in seen:
                seen.add(key)
                result.append(pattern)
        return result

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有吸尘器可选区域。"
        if payload:
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择当前范起的合法5×10区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))
                if not unit.is_summon and not unit.is_clone
                and any(skill.timing == "active" for skill in unit.action_skills())]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        metadata = super().queued_payload_metadata(battle, actor, payload)
        metadata["declared_vacuum_cells"] = [cell.to_dict() for cell in self.chosen_cells(battle, actor, payload)]
        metadata["declared_vacuum_target_ids"] = [unit.unit_id for unit in
                                                   self.get_target_units_for_payload(battle, actor, payload)]
        return metadata

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        by_recipients = {}
        for cells in self.patterns(battle, actor):
            recipients = tuple(sorted(unit.unit_id for unit in battle.effect_units_at_cells(cells)
                                      if not unit.is_summon and not unit.is_clone
                                      and any(skill.timing == "active" for skill in unit.action_skills())))
            if not recipients:
                continue
            by_recipients.setdefault(recipients, {"type": "skill", "unit_id": actor.unit_id,
                                                  "skill_code": self.code,
                                                  "cells": [cell.to_dict() for cell in cells]})
        return sorted(by_recipients.values(),
                      key=lambda payload: self.ai_payload_value(battle, actor, payload),
                      reverse=True)[:18]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        release = actor.get_skill("xiaoyue_release")
        targets = [unit for unit in battle.effect_units_at_cells(cells)
                   if not unit.is_summon and not unit.is_clone
                   and any(release.copyable(skill) for skill in unit.action_skills())]
        if not targets:
            return -1000.0
        unique = {skill.code for unit in targets for skill in unit.action_skills()
                  if release.copyable(skill)}
        return 25.0 + min(len(unique), 5) * 13.0 + len(targets) * 7.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = (battle.payload_positions(payload, "declared_vacuum_cells")
                 if "declared_vacuum_cells" in payload else self.chosen_cells(battle, actor, payload))
        declared_ids = set(payload.get("declared_vacuum_target_ids") or [])
        release = actor.get_skill("xiaoyue_release")
        for target in battle.effect_units_at_cells(cells):
            if (target.is_summon or target.is_clone
                    or (declared_ids and target.unit_id not in declared_ids)):
                continue
            skills = [skill for skill in target.action_skills() if release.copyable(skill)]
            if not skills:
                continue
            checked = battle.validate_target(
                actor, target, action_name=self.name, is_skill=True,
                is_hostile=target.player_id != actor.player_id,
                ignore_shield=True, ignore_magic_immunity=True, cannot_evade=True,
                tags={"skill", self.code, "piercing"},
            )
            if checked.cancelled:
                continue
            if target.player_id != actor.player_id and target.total_shields() > 0:
                target.consume_one_shield()
            for skill in skills:
                release.store(actor, target, skill)
            battle.log_public_event(f"{actor.name} 储存了 {target.name} 的{len(skills)}项主动技能副本。",
                                    source=actor, target=target)
