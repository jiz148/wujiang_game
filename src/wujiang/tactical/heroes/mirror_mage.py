"""R165 镜魔法师。银座: independently chainable reflection and linked movement."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import (
    ActionError, Battle, MoveContext, Position, QueuedAction, Skill, StatusEffect, Unit, battle_state_rollback,
)
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.ai_policy import AIReactionCandidateContext, AIReactionScoreContext
from wujiang.tactical.heroes.mechanics.mimic import MimicSkill
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient
from wujiang.tactical.prediction import expected_local
from wujiang.tactical.skill_damage_catalog import skill_declares_damage


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


class MirrorReactionSkill(MimicSkill):
    """Copy the declared damage skill with this caster's own targets and costs."""

    ai_owned_reaction_only = True
    excluded_codes = MimicSkill.excluded_codes | {"mirror_reaction"}

    def __init__(self) -> None:
        Skill.__init__(self, "mirror_reaction", "镜面反应",
                       "敌方发动伤害技能时可连锁，每本人回合最多3次。重选目标并支付原技能费用，复制的技能以速度2先于原技能结算，只有速度3可以再连锁。",
                       timing="passive", max_uses_per_turn=3, target_mode="none")
        self.requires_direct_unit_target_line = False
        self.target_unit_is_anchor = True
        self.borrowed: dict[str, Skill] = {}
        self.uses_since_owner_turn = 0

    def on_owner_turn_start(self, battle: Battle) -> None:
        super().on_owner_turn_start(battle)
        self.uses_since_owner_turn = 0

    @contextmanager
    def copying(self, actor: Unit, copied: Skill, *, for_declaration: bool = False, **kwargs: Any):
        original_skills, original_timing = actor.skills, copied.timing
        actor.skills = original_skills if copied in original_skills else [*original_skills, copied]
        if for_declaration and copied.timing == "active":
            copied.timing = "instant"
        try:
            yield
        finally:
            copied.timing = original_timing
            actor.skills = original_skills

    def source_skill(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[Unit, Skill] | None:
        if queued_action.action_type != "skill" or queued_action.source_player_id == actor.player_id:
            return None
        source = battle.units.get(queued_action.actor_id)
        if not _present(source):
            return None
        native = source.skill_map().get(str(queued_action.payload.get("skill_code") or ""))
        if native is None or native.code == self.code:
            return None
        try:
            effective = native.effective_skill_for_payload(battle, source, queued_action.payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return None
        if not self.copyable(effective):
            return None
        if skill_declares_damage(effective):
            return source, effective
        affected = {unit_id for unit_id in queued_action.reaction_target_unit_ids if unit_id in battle.units}
        affected.update(unit.unit_id for unit in battle.effect_units_at_cells(queued_action.reaction_target_cells))
        if any(battle.queued_action_would_damage_unit(queued_action, battle.units[unit_id])
               for unit_id in affected):
            return source, effective
        return None

    def copied_skill(self, actor: Unit, source: Unit, definition: Skill) -> Skill:
        own = next((skill for skill in actor.skills if skill.code == definition.code), None)
        if own is not None:
            return own
        if definition.code not in self.borrowed:
            copied = deepcopy(definition, {id(source): actor})
            copied.bind(actor)
            copied.component_id = f"mirror-{actor.unit_id}-{definition.component_id}"
            copied.uses_this_turn = copied.uses_this_battle = 0
            copied.cooldown_remaining = 0
            copied._uses_turn_number = None
            self.borrowed[definition.code] = copied
        return self.borrowed[definition.code]

    def inner_payload(self, actor: Unit, copied: Skill,
                      payload: dict[str, Any]) -> dict[str, Any]:
        inner = dict(payload.get("copied_payload") or {})
        for key in tuple(inner):
            if key.startswith(("declared_", "_")) or key in {
                "resources_prepaid", "queued_resolution", "resolved_target_unit_id", "declaration_id"
            }:
                inner.pop(key)
        inner.update(type="skill", unit_id=actor.unit_id, skill_code=copied.code)
        return inner

    def effective_skill_for_payload(self, battle: Battle, actor: Unit,
                                    payload: dict[str, Any]) -> Skill:
        code = str(payload.get("mirror_skill_code") or "")
        return self.borrowed.get(code) or next(
            (skill for skill in actor.skills if skill.code == code), self)

    def declared_copy(self, battle: Battle, actor: Unit, queued_action: QueuedAction,
                      payload: dict[str, Any]) -> tuple[Unit, Skill, QueuedAction]:
        source_definition = self.source_skill(battle, actor, queued_action)
        if source_definition is None:
            raise ActionError("只能镜反敌方已声明的伤害技能。")
        source, definition = source_definition
        copied = self.copied_skill(actor, source, definition)
        inner = self.inner_payload(actor, copied, payload)
        with self.copying(actor, copied, for_declaration=True):
            self.validate_inner_selection(battle, actor, copied, inner)
            declared = battle.build_queued_action(inner)
        # The copied skill supplies the effect and cost. The reaction sets its speed.
        declared.speed = self.reaction_chain_speed
        return source, copied, declared

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        if self.uses_since_owner_turn >= 3:
            return False, "本次本人回合周期已使用三次镜面反应。"
        ok, reason = Skill.can_react_to(self, battle, actor, queued_action)
        if not ok:
            return ok, reason
        source_definition = self.source_skill(battle, actor, queued_action)
        if source_definition is None:
            return False, "镜面反应只针对敌方伤害技能。"
        source, definition = source_definition
        try:
            copied = self.copied_skill(actor, source, definition)
            with self.copying(actor, copied, for_declaration=True):
                return copied.can_use(battle, actor, {})
        except (ActionError, KeyError, TypeError, ValueError) as exc:
            return False, str(exc)

    def can_react_with_payload(self, battle: Battle, actor: Unit,
                               queued_action: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = Skill.can_react_with_payload(self, battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        try:
            self.declared_copy(battle, actor, queued_action, payload or {})
            return True, ""
        except (ActionError, KeyError, TypeError, ValueError) as exc:
            return False, str(exc)

    def queued_reaction_payload_metadata(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any]) -> dict[str, Any]:
        source_action = battle.pending_chain.queued_action
        source, copied, declared = self.declared_copy(battle, actor, source_action, payload)
        return {"mirror_source_id": source.unit_id, **self._copy_action_metadata(copied, declared)}

    @staticmethod
    def _copy_action_metadata(copied: Skill, declared: QueuedAction) -> dict[str, Any]:
        return {
            "mirror_skill_code": copied.code,
            "mirror_copy_speed": declared.speed,
            "mirror_copy_target_ids": list(declared.target_unit_ids),
            "mirror_copy_target_cells": [cell.to_dict() for cell in declared.target_cells],
            "copied_payload": dict(declared.payload),
        }

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        assert payload is not None
        copied = self.borrowed.get(str(payload.get("mirror_skill_code") or "")) or actor.get_skill(
            str(payload.get("mirror_skill_code") or ""))
        with self.copying(actor, copied):
            copied.prepay_resources(battle, actor, payload["copied_payload"])
        Skill.prepay_resources(self, battle, actor, payload)
        self.uses_since_owner_turn += 1

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        if action_type != "skill" or payload.get("skill_code") != self.code:
            return
        code = str(payload.get("mirror_skill_code") or "")
        copied = self.borrowed.get(code) or next(
            (skill for skill in self.owner.skills if skill.code == code), None)
        if copied is not None:
            copied.on_owner_action_declared(battle, action_type,
                                            dict(payload.get("copied_payload") or {}))

    def _copied_followup(self, battle: Battle, actor: Unit, copied: Skill,
                          payload: dict[str, Any]) -> QueuedAction:
        copied_payload = dict(payload["copied_payload"])
        copied_payload.update(skill_code=self.code, mirror_skill_code=payload["mirror_skill_code"],
                              copied_payload=dict(payload["copied_payload"]),
                              resources_prepaid=True, queued_resolution=True)
        return QueuedAction(
            action_type="skill", actor_id=actor.unit_id,
            display_name=f"镜面反应·{copied.name}", speed=self.reaction_chain_speed,
            payload=copied_payload,
            target_unit_ids=list(payload["mirror_copy_target_ids"]),
            target_cells=[Position(int(cell["x"]), int(cell["y"]))
                          for cell in payload["mirror_copy_target_cells"]],
            source_player_id=actor.player_id,
            hostile=any(battle.units[unit_id].player_id != actor.player_id
                        for unit_id in payload["mirror_copy_target_ids"] if unit_id in battle.units),
        )

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        copied = self.borrowed.get(str(payload["mirror_skill_code"])) or actor.get_skill(
            str(payload["mirror_skill_code"]))
        declared = self._copied_followup(battle, actor, copied, payload)
        battle.queue_before_reaction_source(declared)
        battle.log_public_event(f"{actor.name} 镜反【{copied.name}】，以速度{declared.speed}先于原技能结算。", source=actor)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        code = str(payload["mirror_skill_code"])
        copied = self.borrowed.get(code) or actor.get_skill(code)
        inner = dict(payload["copied_payload"], resources_prepaid=True, queued_resolution=True)
        target = battle.resolve_declared_target_unit(actor, inner,
                                                     ignore_stealth=bool(inner.get("ignore_stealth")))
        inner["resolved_target_unit_id"] = target.unit_id if target is not None else None
        with self.copying(actor, copied):
            battle.use_skill(actor, code, inner)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": [], "target_unit_ids": [], "requires_target": False}

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: QueuedAction) -> dict[str, Any]:
        source_definition = self.source_skill(battle, actor, queued_action)
        if source_definition is None:
            return self.preview(battle, actor)
        source, definition = source_definition
        copied = self.copied_skill(actor, source, definition)
        with self.copying(actor, copied, for_declaration=True):
            available, reason = copied.can_use(battle, actor, {})
            action = copied.to_public_dict(battle)
            preview = battle.filter_preview_targets(
                actor, copied.preview(battle, actor),
                replace_cells=copied.target_mode in {"ally", "enemy", "unit"},
                require_line_targeting=copied.requires_direct_unit_target_line
                and copied.target_mode in {"ally", "enemy", "unit"},
                line_target_range=copied.direct_unit_target_range(battle, actor, {}),
            )
        action.update(kind="skill", available=available, reason=reason, preview=preview,
                      timing=self.reaction_timing, chain_speed=self.reaction_chain_speed)
        return {"cells": [], "target_unit_ids": [], "requires_target": True,
                "selection": {"mode": "mimic_skill", "wrapper_code": self.code,
                              "targets": [{"unit_id": source.unit_id, "name": "被反射技能",
                                           "skills": [{"code": copied.code, "name": copied.name,
                                                       "action": action}]}]}}

    def ai_reaction_candidate_payloads(
        self, context: AIReactionCandidateContext,
    ) -> list[dict[str, Any]]:
        source_definition = self.source_skill(context.battle, context.actor,
                                              context.queued_action)
        if source_definition is None:
            return []
        source, definition = source_definition
        copied = self.copied_skill(context.actor, source, definition)
        shared = context.require_shared()
        with self.copying(context.actor, copied, for_declaration=True):
            copied_action = shared.copied_skill_action(context.battle, context.actor, copied)
            inner_payloads = shared.skill_payloads_for_action(
                context.battle, context.actor, copied_action)
        result = []
        for inner in inner_payloads:
            wrapped = {**context.base_payload, "copied_payload": inner}
            if self.can_react_with_payload(context.battle, context.actor,
                                           context.queued_action, wrapped)[0]:
                result.append(wrapped)
        return shared.dedupe_payloads(result)

    def ai_lightweight_reaction_score(
        self, battle: Battle, actor: Unit, queued_action: QueuedAction,
        payload: dict[str, Any],
    ) -> float:
        try:
            _, copied, declared = self.declared_copy(battle, actor, queued_action, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        targets = [battle.units[unit_id] for unit_id in declared.target_unit_ids
                   if unit_id in battle.units]
        if not targets:
            return -1000.0
        declared.payload["resources_prepaid"] = True
        with self.copying(actor, copied):
            value = sum((28.0 if target.player_id != actor.player_id else -42.0)
                        for target in targets
                        if battle.queued_action_would_damage_unit(declared, target))
        if value <= 0:
            return value
        return value - copied.mana_cost_for_payload(battle, actor,
                                                    payload.get("copied_payload")) * 7.0

    def ai_reaction_score(self, context: AIReactionScoreContext) -> float:
        try:
            source, copied, declared = self.declared_copy(
                context.battle, context.actor, context.queued_action, context.payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        targets = [context.battle.units[unit_id] for unit_id in declared.target_unit_ids
                   if unit_id in context.battle.units]
        if not targets or all(target.player_id == context.actor.player_id for target in targets):
            return -1000.0
        exact_impact = self.ai_lightweight_reaction_score(
            context.battle, context.actor, context.queued_action, context.payload)
        if exact_impact <= 0:
            return -1000.0
        with self.copying(context.actor, copied, for_declaration=True):
            context.prepare_copied_skill(copied)
            value = context.score_as(copied.code, context.payload["copied_payload"])
        score = max(exact_impact, value - 45.0 * sum(
            target.player_id == context.actor.player_id for target in targets))
        if source in targets and not context.queued_action.payload.get("after_death_effect"):
            danger = context.remaining_loss(context.actor)
            if danger > 0:
                score += danger * self._copy_interrupts_source(context.battle, context.actor, copied, declared,
                                                               context.queued_action)
        return score

    def _copy_interrupts_source(self, battle: Battle, actor: Unit, copied: Skill,
                                declared: QueuedAction, original: QueuedAction) -> float:
        @expected_local(battle)
        def prevented() -> float:
            with isolated_ids(), battle_state_rollback(battle), battle.suppress_logs():
                probe = self._copied_followup(battle, actor, copied, self._copy_action_metadata(copied, declared))
                try:
                    if battle.create_reaction_window(probe) is not None:
                        return 0.0
                    battle.resolve_queued_action(probe)
                    return float(not battle.queued_action_source_is_available(
                        battle.units.get(original.actor_id), original))
                except (ActionError, KeyError, TypeError, ValueError):
                    return 0.0

        return prevented()


def _mirror_directions(ctx: MoveContext) -> tuple[list[tuple[int, int]], bool]:
    steps = [(end.x - start.x, end.y - start.y) for start, end in zip(ctx.path, ctx.path[1:])]
    if steps and all(max(abs(dx), abs(dy)) == 1 for dx, dy in steps):
        return steps, True
    dx, dy = ctx.end.x - ctx.start.x, ctx.end.y - ctx.start.y
    sx, sy = (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
    return [(sx if index < abs(dx) else 0, sy if index < abs(dy) else 0)
            for index in range(max(abs(dx), abs(dy)))], False


def _mirror_step(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("mirror_target_id") or ""))
    link = actor.get_status("镜面移动")
    if (not _present(actor) or not _present(target) or target is actor
            or not isinstance(link, MirrorMovementStatus) or link.target_id != target.unit_id):
        return
    relay_token = queued.payload.setdefault("mirror_relay_token", battle._current_action_resolution_token)
    directions = queued.payload["mirror_directions"]
    for index, (dx, dy) in enumerate(directions):
        if not _present(target):
            return
        destination = target.position.offset(dx, dy)
        try:
            moved = battle.move_unit(target, destination, via_skill=True, forced=True,
                                     max_distance=1, tags={"mirror_movement_follow"})
        except ActionError:
            moved = None
        if moved is None or moved.cancelled or target.position != destination:
            if not queued.payload["mirror_has_path"]:
                return
            continue
        remaining = directions[index + 1:]
        if remaining and isinstance(target.get_status("镜面移动"), MirrorMovementStatus):
            # A relay must reach its boundary before a later path step can change direction.
            battle.queue_skill_effect_action(
                actor=actor, display_name="镜面移动牵引", effect_code="mirror_movement_path",
                include_cell_units=False,
                payload={"mirror_target_id": target.unit_id, "mirror_directions": remaining,
                         "mirror_has_path": queued.payload["mirror_has_path"],
                         "mirror_relay_token": relay_token},
                hostile=False, effect_resolver=_mirror_step,
            )
            return


class MirrorMovementStatus(StatusEffect):
    def __init__(self, target_id: str) -> None:
        super().__init__("镜面移动", "本体真实位移时，指定单位向相同方向尽量位移。",
                         duration=4, tick_scope="owner_turn_end")
        self.target_id = target_id

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        target = battle.units.get(self.target_id)
        if owner is None or ctx.unit is not owner or not _present(target) or target is owner:
            return
        directions, has_path = _mirror_directions(ctx)
        if not directions:
            return
        payload = {"mirror_target_id": target.unit_id, "mirror_directions": directions,
                   "mirror_has_path": has_path, "ignore_shield": True}
        continuation = None
        if "mirror_movement_follow" in ctx.tags and battle.resolving_action is not None:
            relay_token = battle.resolving_action.payload["mirror_relay_token"]
            payload["mirror_relay_token"] = relay_token
            continuation = next((action for action in battle.pending_followup_actions
                                 if action.payload.get("effect_code") == "mirror_movement_path"
                                 and action.payload.get("mirror_relay_token") == relay_token), None)
        queued = battle.build_skill_effect_action(
            actor=owner, display_name="镜面移动牵引", effect_code="mirror_movement_follow",
            target_units=[target], include_cell_units=False, payload=payload, effect_resolver=_mirror_step,
        )
        battle.queue_followup_action(queued, before=continuation)


class MirrorMovementSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("mirror_movement", "镜面移动",
                         "每4本人轮一次；破魔；选场上单位，四本人轮内本体位移时其同向尽量位移。",
                         cooldown_turns=4, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError("镜面移动须选择场上一个可见单位。")
        return target

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "没有镜面移动可选单位。"
        if payload and payload.get("target_unit_id"):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.selected(battle, actor, payload)]

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {**super().queued_payload_metadata(battle, actor, payload), "ignore_shield": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "x": target.position.x, "y": target.position.y}
                for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if target is actor or target.magic_immunity or actor.cannot_move:
            return -1000.0
        # Permanent terrain can make every possible first step of the pull fail.
        if not any(all((cell.x, cell.y) not in battle.blocked_cells and battle.in_bounds(cell)
                       for cell in battle.unit_cells_at(target, destination))
                   for destination in battle.neighbors(target.position)):
            return -1000.0
        return 32.0 if target.player_id != actor.player_id else 14.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected(battle, actor, payload)
        recipient = piercing_nondamage_recipient(
            battle, actor, target, action_name=self.name, code=self.code)
        if recipient is None:
            return
        for status in tuple(actor.statuses):
            if isinstance(status, MirrorMovementStatus):
                actor.remove_status(status, battle)
        actor.add_status(MirrorMovementStatus(recipient.unit_id), source=actor)
        battle.log_public_event(f"{actor.name} 与 {recipient.name} 建立镜面移动联系。",
                                source=actor, target=recipient)
