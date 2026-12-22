"""R109 神气魔导师: recovery, public skill replay, and allied clones."""

from __future__ import annotations

from itertools import combinations
from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, HealContext, Position, Skill, Unit
from wujiang.tactical.heroes.ai_policy import AISkillCandidateContext, AISkillScoreContext
from wujiang.tactical.heroes.common import HealSkill, ensure_ally, ensure_distance, payload_target_unit, positions_to_dict
from wujiang.tactical.heroes.gale_birdman_joe import JoeTouchdownSkill
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon, maybe_swap_new_clones
from wujiang.tactical.heroes.mechanics.mimic import MimicSkill


class MageRecoverySkill(HealSkill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "mage_recovery"
        self.name = "回复"
        self.description = "费1魔；范内己方目标回复1/4生命并回魔1。"
        self.max_uses_per_turn = None

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target is None or target.player_id != actor.player_id:
            return -1000.0
        hp_gap = max(0.0, target.max_health - target.current_hp)
        mana_gap = max(0.0, target.max_mana() - target.current_mana)
        if target.attribute == "暗" or target.race in {"灵体", "恶魔"}:
            hp_gap = 0.0
        return (17.0 * min(0.25, hp_gap / max(1.0, target.max_health)) / 0.25
                + 12.0 * min(1.0, mana_gap) - 6.0) if hp_gap or mana_gap else -1000.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.effect_recipient(payload_target_unit(battle, payload))
        ensure_ally(actor, target)
        ensure_distance(actor, target, actor.targeting_range())
        if target.attribute == "暗" or target.race in {"灵体", "恶魔"}:
            super().execute(battle, actor, payload)
            if target.alive:
                target.gain_mana(1)
            return
        validation = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                            is_hostile=False, record_effect_on_validation=False)
        if validation.cancelled:
            return
        healed = battle.heal(HealContext(source=actor, target=target, amount=0.25, action_name=self.name))
        if not healed.cancelled and target.alive:
            target.gain_mana(1)


class DivineGraceSkill(JoeTouchdownSkill):
    """Replay an active skill already completed publicly in this battle."""

    excluded_codes = JoeTouchdownSkill.excluded_codes | {"divine_grace"}

    def __init__(self) -> None:
        super().__init__()
        self.code = "divine_grace"
        self.name = "神圣恩惠"
        self.description = "本人轮一次；按原规则使用场上已成功施放的主动技能，每个技能代码只可借用一次。"
        self.used_codes: set[str] = set()

    def _source(self, battle: Battle, source_id: str) -> Unit | None:
        return battle.units.get(source_id) or next(
            (unit for unit in battle.destroyed_units if unit.unit_id == source_id), None)

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        seen: set[str] = set()
        sources: list[Unit] = []
        for source_id, code in battle.successful_active_skill_history:
            if source_id in seen or code in self.used_codes:
                continue
            source = self._source(battle, source_id)
            if source is not None and any(self.copyable(skill) and skill.code == code
                                          for skill in self.source_skills(source)):
                seen.add(source_id)
                sources.append(source)
        return sources

    def source_skills(self, source: Unit) -> list[Skill]:
        return getattr(source, "_mimic_source_skills", source.skills)

    def _available_skills(self, battle: Battle, source: Unit) -> list[Skill]:
        codes = {code for source_id, code in battle.successful_active_skill_history
                 if source_id == source.unit_id and code not in self.used_codes}
        return [skill for skill in getattr(source, "_mimic_source_skills", source.skills)
                if skill.code in codes and self.copyable(skill)]

    def copyable(self, skill: Skill) -> bool:
        return skill.timing == "active" and skill.code not in self.excluded_codes

    def _target_skill(self, battle: Battle, actor: Unit,
                      payload: dict[str, Any]) -> tuple[Unit, Skill, dict[str, Any]]:
        source_id = str(payload.get("mimic_source_id") or payload.get("target_unit_id") or "")
        source = self._source(battle, source_id)
        code = str(payload.get("mimic_skill_code") or payload.get("copied_skill_code") or "")
        if source is None or code not in {skill.code for skill in self._available_skills(battle, source)}:
            raise ActionError("只能选择已经成功使用、尚未借用的主动技能。")
        copied = self.borrowed_skill(actor, source, code)
        inner = dict(payload.get("mimic_payload") or payload.get("copied_payload") or {})
        for key in list(inner):
            if key.startswith(("declared_", "_")) or key in {
                    "resources_prepaid", "queued_resolution", "resolved_target_unit_id", "declaration_id"}:
                inner.pop(key)
        inner.update(type="skill", unit_id=actor.unit_id, skill_code=code)
        return source, copied, inner

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = Skill.can_use(self, battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "场上尚无可借用的成功主动施法。"
        if not payload:
            return True, ""
        if not (payload.get("mimic_skill_code") or payload.get("copied_skill_code")):
            return False, "请选择已经成功使用的技能及目标。"
        try:
            _, copied, inner = self._target_skill(battle, actor, payload)
            with self.copying(actor, copied):
                return copied.can_use(battle, actor, inner)
        except (ActionError, AttributeError, KeyError, TypeError, ValueError) as exc:
            return False, str(exc)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        entries = []
        for source in self.targets(battle, actor):
            skills = []
            for definition in self._available_skills(battle, source):
                copied = self.borrowed_skill(actor, source, definition.code)
                with self.copying(actor, copied):
                    ok, reason = copied.can_use(battle, actor, {})
                    data = copied.to_public_dict(battle)
                    preview = battle.filter_preview_targets(
                        actor, copied.preview(battle, actor),
                        ignore_stealth=copied.ignores_stealth_for_payload(battle, actor, {}),
                        replace_cells=copied.target_mode in {"ally", "enemy", "unit"},
                        require_line_targeting=(copied.target_mode in {"ally", "enemy", "unit"}
                                                and copied.requires_direct_unit_target_line),
                        line_target_range=copied.direct_unit_target_range(battle, actor, {}))
                data.update(kind="skill", available=ok, reason=reason, preview=preview)
                skills.append({"code": copied.code, "name": copied.name, "action": data})
            entries.append({"unit_id": source.unit_id, "name": source.name, "skills": skills})
        return {"cells": positions_to_dict([cell for source in self.targets(battle, actor)
                                            for cell in battle.unit_cells(source)]),
                "target_unit_ids": [entry["unit_id"] for entry in entries],
                "requires_target": True,
                "selection": {"mode": "mimic_skill", "targets": entries}}

    def ai_candidate_payloads(self, context: AISkillCandidateContext) -> list[dict[str, Any]]:
        shared = context.require_shared()
        battle, actor = context.battle, context.actor
        result: list[dict[str, Any]] = []
        for source in self.targets(battle, actor):
            for definition in self._available_skills(battle, source):
                copied = self.borrowed_skill(actor, source, definition.code)
                with self.copying(actor, copied):
                    action = shared.copied_skill_action(battle, actor, copied)
                    inners = shared.skill_payloads_for_action(battle, actor, action)
                for inner in inners:
                    payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                               "target_unit_id": source.unit_id, "mimic_skill_code": copied.code,
                               "copied_payload": inner}
                    if shared.payload_is_legal(battle, payload):
                        result.append(payload)
        return result

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        from wujiang.tactical.rooms.simple_ai import _skill_from_preview
        from wujiang.tactical.rooms.tendency.decide import _skill_payload

        result: list[dict[str, Any]] = []
        for entry in (action.get("preview") or self.preview(battle, actor)).get("selection", {}).get("targets", []):
            source = self._source(battle, str(entry.get("unit_id") or ""))
            if source is None:
                continue
            for definition in entry.get("skills", []):
                copied = self.borrowed_skill(actor, source, definition["code"])
                if not definition["action"].get("available"):
                    continue
                with self.copying(actor, copied):
                    inners = (_skill_from_preview(battle, actor, definition["action"]),
                              _skill_payload(battle, actor, definition["action"]))
                for inner in inners:
                    if inner is None:
                        continue
                    payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                               "target_unit_id": source.unit_id, "mimic_skill_code": copied.code,
                               "copied_payload": inner}
                    if self.can_use(battle, actor, payload)[0] and payload not in result:
                        result.append(payload)
        return result

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        MimicSkill.execute(self, battle, actor, payload)
        self.used_codes.add(str(payload["mimic_skill_code"]))


class CleverTrickSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("clever_trick", "灵巧把戏", "费1魔；选范内友军，在其周围5×5造两具分身；全灭后才可再用。",
                         mana_cost=1, target_mode="cell")
        self.clone_ids: list[str] = []

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id)
                if unit.position is not None and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.skill_can_select_rider(actor, self, unit)
                and battle.distance_between_units(actor, unit) <= actor.targeting_range()]

    def destinations(self, battle: Battle, target: Unit) -> list[Position]:
        if target.position is None:
            return []
        probe = StandardCloneSummon(target.player_id, target)
        return [Position(x, y) for x in range(battle.width) for y in range(battle.height)
                if battle.unit_distance_to_cell(target, Position(x, y)) <= 2
                and battle.can_place_unit(probe, Position(x, y))]

    def patterns(self, battle: Battle, target: Unit) -> list[list[Position]]:
        probe = StandardCloneSummon(target.player_id, target)
        return [[left, right] for left, right in combinations(self.destinations(battle, target), 2)
                if not ({(cell.x, cell.y) for cell in battle.unit_cells_at(probe, left)}
                        & {(cell.x, cell.y) for cell in battle.unit_cells_at(probe, right)})]

    def _selection(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> tuple[Unit, list[Position]]:
        target = battle.units.get(str(payload.get("choice_code") or ""))
        if target is None or target not in self.targets(battle, actor):
            raise ActionError("请选择范内己方单位作为分身模板。")
        raw = payload.get("cells")
        if not isinstance(raw, list) or len(raw) != 2 or any(not isinstance(cell, dict) for cell in raw):
            raise ActionError("请选择两处合法的分身位置。")
        selected = [Position(int(cell["x"]), int(cell["y"])) for cell in raw]
        if tuple(sorted((cell.x, cell.y) for cell in selected)) not in {
                tuple(sorted((cell.x, cell.y) for cell in pair)) for pair in self.patterns(battle, target)}:
            raise ActionError("两处落格须在友军周围5×5内且不能重叠。")
        return target, selected

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if any(unit_id in battle.units for unit_id in self.clone_ids):
            return False, "此前灵巧把戏的分身尚未全部破坏。"
        if not any(self.patterns(battle, target) for target in self.targets(battle, actor)):
            return False, "没有可以放置两具分身的友军与落格。"
        if payload and ("choice_code" in payload or "cells" in payload):
            try:
                self._selection(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices, cells = [], set()
        for target in self.targets(battle, actor):
            patterns = self.patterns(battle, target)
            if not patterns:
                continue
            choices.append({"code": target.unit_id, "label": target.name,
                            "patterns": [positions_to_dict(pair) for pair in patterns]})
            cells.update(cell for pair in patterns for cell in pair)
        return {"cells": positions_to_dict(sorted(cells, key=lambda cell: (cell.y, cell.x))),
                "target_unit_ids": [choice["code"] for choice in choices],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "choice_pattern", "ordered": False, "choices": choices,
                              "choice_prompt": "选择己方分身模板。", "cell_prompt": "选择两处不重叠落格。"}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for target in self.targets(battle, actor):
            for pair in self.patterns(battle, target)[:8]:
                result.append({"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                               "choice_code": target.unit_id, "cells": positions_to_dict(pair)})
        return result

    def ai_candidate_payloads(self, context: AISkillCandidateContext) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        target, _ = self._selection(battle, actor, payload)
        return 12.0 + 4.0 * target.stat("attack") + 2.0 * target.stat("defense")

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target, destinations = self._selection(battle, actor, payload)
        clones = []
        for cell in destinations:
            clone = StandardCloneSummon(target.player_id, target)
            battle.summon_unit(clone, cell, summoner=actor)
            clones.append(clone)
        self.clone_ids = [clone.unit_id for clone in clones]
        maybe_swap_new_clones(battle, target, clones)
