"""R217 Joe: short range dispel and one captured friendly active skill."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, Skill, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AISkillCandidateContext, AISkillScoreContext
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.mimic import MimicSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient


class JoeFeatherFanSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("joe_feather_fan", "羽毛扇",
                         "本人轮一次；自身周围7×7无伤破魔，结束命中者全部有限持续状态。",
                         max_uses_per_turn=1, target_mode="self")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), 3)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.cells(battle, actor)),
                "target_unit_ids": [unit.unit_id for unit in self.get_target_units_for_payload(battle, actor, {})],
                "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.cells(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return list(battle.effect_units_at_cells(self.cells(battle, actor)))

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        score = 0.0
        for unit in self.get_target_units_for_payload(context.battle, context.actor, context.payload):
            if unit.magic_immunity or unit.skill_non_damage_effects_blocked():
                continue
            for status in unit.statuses:
                if status.duration is None:
                    continue
                delta = sum(status.modify_stat(stat, 4.0) - 4.0
                            for stat in ("attack", "defense", "speed", "attack_range"))
                value = (15.0 + 18.0 * delta) * (1 if unit.player_id != context.actor.player_id else -1)
                score += value
        return score - 12.0 if score > 12.0 else -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            recipient = piercing_nondamage_recipient(battle, actor, target,
                                                       action_name=self.name, code=self.code)
            if recipient is None:
                continue
            removed = [status for status in list(recipient.statuses) if status.duration is not None]
            for status in removed:
                recipient.remove_status(status, battle)
            if removed:
                battle.record_skill_effect(recipient)
                battle.log_public_event(f"{recipient.name} 的{len(removed)}项持续状态被羽毛扇结束。",
                                        source=actor, target=recipient)


class JoeTouchdownSkill(MimicSkill):
    """A single captured definition uses the existing copied-skill player UI."""

    ai_payload_value_owned = True
    excluded_codes = MimicSkill.excluded_codes | {"joe_touchdown"}

    def __init__(self) -> None:
        super().__init__()
        self.code = "joe_touchdown"
        self.name = "达阵"
        self.description = "本人轮一次；按原技能费用与次数施放当前储存的一项己方主动技能。"
        self.max_uses_per_turn = 1
        self.stored_source_id: str | None = None
        self.stored_code: str | None = None

    def store(self, battle: Battle, source: Unit, skill: Skill) -> None:
        self.stored_source_id = source.unit_id
        self.stored_code = skill.code

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        source = battle.units.get(self.stored_source_id or "")
        return [source] if source is not None and self.stored_code is not None else []

    def source_skills(self, source: Unit) -> list[Skill]:
        return [skill for skill in source.skills if skill.code == self.stored_code]

    def copyable(self, skill: Skill) -> bool:
        return skill.timing in {"active", "instant"} and skill.code not in self.excluded_codes

    @contextmanager
    def copying(self, actor: Unit, copied: Skill, *, reserve_point: bool = False) -> Iterator[None]:
        original = actor.skills
        actor.skills = [*original] if copied in original else [*original, copied]
        try:
            yield
        finally:
            actor.skills = original

    def _target_skill(self, battle: Battle, actor: Unit,
                      payload: dict[str, Any]) -> tuple[Unit, Skill, dict[str, Any]]:
        source = battle.units.get(self.stored_source_id or "")
        if source is None or self.stored_code is None:
            raise ActionError("乔尚未储存技能。")
        selected = str(payload.get("mimic_source_id") or payload.get("target_unit_id") or "")
        if selected and selected != source.unit_id:
            raise ActionError("只能放出当前储存的技能。")
        chosen = str(payload.get("mimic_skill_code") or payload.get("copied_skill_code") or "")
        if chosen and chosen != self.stored_code:
            raise ActionError("储存的技能已经改变。")
        copied = self.borrowed_skill(actor, source, self.stored_code)
        inner = dict(payload.get("mimic_payload") or payload.get("copied_payload") or {})
        for key in list(inner):
            if key.startswith(("declared_", "_")) or key in {
                    "resources_prepaid", "queued_resolution", "resolved_target_unit_id", "declaration_id"}:
                inner.pop(key)
        inner.update(type="skill", unit_id=actor.unit_id, skill_code=copied.code)
        return source, copied, inner

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = Skill.can_use(self, battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "乔尚未储存技能。"
        if not payload:
            return True, ""
        if not (payload.get("mimic_skill_code") or payload.get("copied_skill_code")):
            return False, "请选择储存的技能及其目标。"
        try:
            _, copied, inner = self._target_skill(battle, actor, payload)
            with self.copying(actor, copied):
                return copied.can_use(battle, actor, inner)
        except (ActionError, AttributeError, KeyError, TypeError, ValueError) as exc:
            return False, str(exc)

    def prepay_resources(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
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

    def ai_candidate_payloads(self, context: AISkillCandidateContext) -> list[dict[str, Any]]:
        battle, actor = context.battle, context.actor
        shared = context.require_shared()
        payloads: list[dict[str, Any]] = []
        for source in self.targets(battle, actor):
            copied = self.borrowed_skill(actor, source, self.stored_code or "")
            with self.copying(actor, copied):
                copied_action = shared.copied_skill_action(battle, actor, copied)
                inner_payloads = shared.skill_payloads_for_action(battle, actor, copied_action)
            for inner in inner_payloads:
                payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                           "target_unit_id": source.unit_id, "mimic_skill_code": copied.code,
                           "copied_payload": inner}
                if shared.payload_is_legal(battle, payload):
                    payloads.append(payload)
        return payloads

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        from wujiang.tactical.rooms.simple_ai import _skill_from_preview
        from wujiang.tactical.rooms.tendency.decide import _skill_payload

        results: list[dict[str, Any]] = []
        for entry in (action.get("preview") or self.preview(battle, actor)).get(
                "selection", {}).get("targets", []):
            source = battle.units.get(str(entry.get("unit_id") or ""))
            if source is None:
                continue
            for definition in entry.get("skills", []):
                copied = self.borrowed_skill(actor, source, definition["code"])
                copied_action = definition["action"]
                if not copied_action.get("available"):
                    continue
                with self.copying(actor, copied):
                    inners = (_skill_from_preview(battle, actor, copied_action),
                              _skill_payload(battle, actor, copied_action))
                for inner in inners:
                    if inner is None:
                        continue
                    wrapped = {"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": self.code, "target_unit_id": source.unit_id,
                               "mimic_skill_code": copied.code, "copied_payload": inner}
                    if self.can_use(battle, actor, wrapped)[0] and wrapped not in results:
                        results.append(wrapped)
        return results

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        _, copied, inner = self._target_skill(battle, actor, payload)
        with self.copying(actor, copied):
            score = copied.ai_payload_value(battle, actor, inner)
        if score is not None:
            return score
        target = battle.units.get(str(inner.get("target_unit_id") or ""))
        if target is not None:
            if copied.target_mode == "enemy" and target.player_id == actor.player_id:
                return -1000.0
            if copied.target_mode == "ally" and target.player_id != actor.player_id:
                return -1000.0
        return 25.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        try:
            _, copied, inner = self._target_skill(context.battle, context.actor, context.payload)
            if not self.can_use(context.battle, context.actor, context.payload)[0]:
                return -1000.0
        except (ActionError, AttributeError, KeyError, TypeError, ValueError):
            return -1000.0
        with self.copying(context.actor, copied):
            copied_action = {"code": copied.code, "name": copied.name, "kind": "skill",
                             "timing": copied.timing, "target_mode": copied.target_mode,
                             "preview": copied.preview(context.battle, context.actor),
                             "_skill_object": copied}
            return context.shared.copied_skill_score(context, copied_action, inner) - 10.0

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = super().preview(battle, actor)
        for entry in (preview.get("selection") or {}).get("targets", []):
            for definition in entry.get("skills", []):
                if definition["code"] == self.stored_code:
                    definition["action"]["available"] = bool(definition["action"].get("reason") == "")
        return preview

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        super().execute(battle, actor, payload)
        self.stored_source_id = None
        self.stored_code = None


class JoeSkillStorageTrait(Trait):
    def __init__(self) -> None:
        super().__init__("友技暂存", "己方其他单位主动技能仅对本人无效，并储存最新一项。")
        self.last_capture: tuple[int, str, str] | None = None

    def _capture(self, battle: Battle, source: Unit | None, target: Unit,
                 *, is_skill: bool, from_field_effect: bool) -> bool:
        owner = self.owner
        if (owner is None or target is not owner or source is None or source is owner
                or source.player_id != owner.player_id or not is_skill or from_field_effect):
            return False
        queued = battle.resolving_action
        if queued is None or queued.action_type not in {"skill", "skill_effect"}:
            return False
        if (queued.action_type == "skill_effect"
                and queued.payload.get("origin_action_type") != "skill"):
            return False
        code = str(queued.payload.get("origin_skill_code") or queued.payload.get("skill_code") or "")
        skill = source.skill_map().get(code)
        if skill is None or skill.timing not in {"active", "instant"}:
            return False
        storage = owner.skill_map().get("joe_touchdown")
        if not isinstance(storage, JoeTouchdownSkill):
            return False
        key = (battle.turn_number, str(queued.payload.get("declaration_id") or ""), code)
        if key != self.last_capture:
            storage.store(battle, source, skill)
            self.last_capture = key
            battle.log_public_event(f"{owner.name} 抵消并储存了己方【{skill.name}】。", source=source, target=owner)
        return True

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self._capture(battle, ctx.actor, ctx.target,
                         is_skill=ctx.is_skill, from_field_effect=ctx.from_field_effect):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 储存己方主动技能，该技能对本人无效。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self._capture(battle, ctx.source, ctx.target,
                         is_skill=ctx.is_skill, from_field_effect=ctx.from_field_effect):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 储存己方主动技能，该技能对本人无效。"
