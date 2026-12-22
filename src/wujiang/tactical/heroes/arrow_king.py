"""R167 箭王: persistent arrow rain, a public rope anchor, and piercing restraint."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.heroes.ai_policy import AIReactionScoreContext
from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, QueuedAction,
    Skill, StatusEffect, Unit,
)
from wujiang.tactical.heroes.common import (
    FlagStatus, pattern_selection_preview, payload_cells, payload_position, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import (
    apply_piercing_status_effect, remote_rectangle_patterns,
)


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class ArrowRainSlow(StatusEffect):
    def __init__(self, source: Unit, created_turn: int) -> None:
        super().__init__("箭雨降速", "速−2，最低1；到受体下一本人回合结束。")
        self.source_player_id = source.player_id
        self.created_turn = created_turn

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - 2) if stat_name == "speed" else value

    def on_owner_turn_end(self, battle: Battle) -> None:
        if battle.turn_number > self.created_turn and self.owner is not None:
            self.owner.remove_status(self, battle)


def _rain_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
    if not _present(target):
        return
    hits = battle.unit_hit_count_for_cells(target, queued.target_cells)
    if not hits:
        return
    ctx = battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"),
        is_skill=True,
        action_name="箭雨", tags={"skill", "arrow_rain"}, area_cell_hits=hits))
    if ctx.actual_damage > 0 and _present(target):
        for status in list(target.statuses):
            if isinstance(status, ArrowRainSlow) and status.source_player_id == actor.player_id:
                target.remove_status(status, battle)
        target.add_status(ArrowRainSlow(actor, battle.turn_number), source=actor)


def _queue_rain(battle: Battle, actor: Unit, area: tuple[Position, ...]) -> None:
    cells = list(area)
    for target in battle.effect_units_at_cells(cells):
        if not _present(target):
            continue
        battle.queue_skill_effect_action(
            actor=actor, display_name="箭雨", effect_code="arrow_rain_hit",
            payload={"target_unit_id": target.unit_id, "after_death_effect": True},
            target_units=[target], target_cells=cells,
            include_cell_units=False, hostile=target.player_id != actor.player_id,
            effect_resolver=_rain_hit,
        )


class ArrowRainField(BattleFieldEffect):
    def __init__(self, source: Unit, area: list[Position]) -> None:
        super().__init__("箭雨区", "持续施术者3轮，每个敌方英雄回合末对区内单位再次造成箭雨伤害。", duration=3)
        self.source_id = source.unit_id
        self.source_player_id = source.player_id
        self.area = tuple(area)

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.area)

    def board_marker(self, battle: Battle) -> str:
        return "箭"

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if active_unit is not None and active_unit.unit_id == self.source_id and self.duration is not None:
            self.duration -= 1
            if self.duration <= 0:
                battle.remove_field_effect(self)

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        if destroyed_unit.unit_id == self.source_id:
            battle.remove_field_effect(self)

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        current = battle.current_turn_unit()
        if (ended_player_id == self.source_player_id or current is None
                or battle.is_army_turn() or current.player_id != ended_player_id):
            return
        source = battle.units.get(self.source_id)
        if source is not None:
            _queue_rain(battle, source, self.area)
        # Saved battles created before the field used the caster's clock retain
        # their old counter until their existing field expires.
        if self.duration is None:
            self.enemy_turns_left -= 1
            if self.enemy_turns_left <= 0:
                battle.remove_field_effect(self)


class ArrowRainSkill(Skill):
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("arrow_rain", "箭雨",
                         "每3本人轮一次；范10选3×3区域，可裁边。立即及持续3本人轮内的敌方英雄轮末造成技能伤；实际受伤速−2到受体下一个本人轮末。",
                         cooldown_turns=3, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 3, 3, attack_range=10)

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        cells = payload_cells(payload)
        if not cells or len(cells) > 9 or len(set(cells)) != len(cells) or any(not battle.in_bounds(cell) for cell in cells):
            raise ActionError("请选择合法的箭雨区域。")
        horizontal = [cell.x for cell in cells]
        vertical = [cell.y for cell in cells]
        left, right = min(horizontal), max(horizontal)
        top, bottom = min(vertical), max(vertical)
        width, height = right - left + 1, bottom - top + 1
        if (width > 3 or height > 3 or width * height != len(cells)
                or (width < 3 and left > 0 and right < battle.width - 1)
                or (height < 3 and top > 0 and bottom < battle.height - 1)
                or not any(battle.unit_distance_to_cell(actor, cell) <= 10 for cell in cells)):
            raise ActionError("箭雨必须选择触及范10的3×3区域，只有棋盘边界可截断。")
        return sorted(cells, key=lambda cell: (cell.y, cell.x))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有可选的箭雨区域。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择触及范10的3×3区域，棋盘边界可截断。"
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
        # Each actual hit gets its own queued chain window, without a duplicate
        # declaration window for the entire area.
        return []

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            area = self.chosen(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        score = -22.0
        for unit in battle.effect_units_at_cells(area):
            impact = 55.0 if unit.player_id != actor.player_id else -80.0
            if unit.magic_immunity:
                impact *= 0.2
            score += impact
        return score

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                       "cells": positions_to_dict(area)} for area in self.patterns(battle, actor)]
        return sorted(candidates, key=lambda item: self.ai_payload_value(battle, actor, item),
                      reverse=True)[:24]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        area = self.chosen(battle, actor, payload)
        battle.add_field_effect(ArrowRainField(actor, area), source=actor)
        _queue_rain(battle, actor, tuple(area))


class RopeAnchorField(BattleFieldEffect):
    def __init__(self, source: Unit, cell: Position) -> None:
        super().__init__("绳索点", "公开、不占格的绳索锚点；可随时回到这里。")
        self.source_id = source.unit_id
        self.cell = cell

    def affected_cells(self, battle: Battle) -> list[Position]:
        return [self.cell]

    def board_marker(self, battle: Battle) -> str:
        return "绳"

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        if destroyed_unit.unit_id == self.source_id:
            battle.remove_field_effect(self)


def _rope_anchor(battle: Battle, actor: Unit) -> RopeAnchorField | None:
    return next((field for field in battle.field_effects
                 if isinstance(field, RopeAnchorField) and field.source_id == actor.unit_id), None)


class RopeAnchorSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("rope_anchor", "绳索", "每本人轮一次；在自身当前范内设置或更新公开绳索点。",
                         max_uses_per_turn=1, target_mode="cell")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return battle.cells_within_distance(actor, actor.targeting_range())

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("x") is not None:
            try:
                if payload_position(payload) not in self.cells(battle, actor):
                    return False, "绳索点必须在自身当前范内。"
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "绳索点坐标无效。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.cells(battle, actor)), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        cells = self.cells(battle, actor)
        candidates = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                       "x": cell.x, "y": cell.y} for cell in cells]
        return sorted(candidates, key=lambda item: self.ai_payload_value(battle, actor, item),
                      reverse=True)[:16]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.cells(battle, actor):
            return -1000.0
        marker = _rope_anchor(battle, actor)
        if marker is not None and marker.cell == cell:
            return -30.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        distance = min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=4)
        return (9.0 + min(distance, 5) * 3.0 - (20.0 if marker is not None else 0.0)
                - (20.0 if any(_present(unit) and cell in battle.unit_cells(unit)
                             for unit in battle.all_units()) else 0.0))

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if not battle.in_bounds(cell):
            raise ActionError("绳索点已不合法。")
        old = _rope_anchor(battle, actor)
        if old is not None:
            battle.remove_field_effect(old)
        battle.add_field_effect(RopeAnchorField(actor, cell), source=actor)
        battle.log_public_event(f"{actor.name} 在({cell.x},{cell.y})设置绳索点。", source=actor)


class RopeReturnSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_pure_movement = True
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("rope_return", "绳索·回位",
                         "有绳索点时可随时以速度3移回；点被占用则选择其周围合法空格，回位不重设点。",
                         timing="instant", target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        marker = _rope_anchor(battle, actor)
        if marker is None or actor.position is None or actor.cannot_move:
            return []
        cell = marker.cell
        if battle.can_place_unit(actor, cell, ignore=actor, mover=actor):
            return [cell] if cell != actor.position else []
        return [candidate for candidate in (cell.offset(dx, dy) for dx in (-1, 0, 1)
                                             for dy in (-1, 0, 1) if dx or dy)
                if candidate != actor.position and battle.in_bounds(candidate)
                and battle.can_place_unit(actor, candidate, ignore=actor, mover=actor)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        destinations = self.destinations(battle, actor)
        if not destinations:
            return False, "没有绳索点可回位或没有合法落格。"
        if payload and payload.get("x") is not None and payload_position(payload) not in destinations:
            return False, "绳索回位落格不合法。"
        return True, ""

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        return (True, "") if ok and self.destinations(battle, actor) else (False, reason or "无法回绳索点。")

    def can_react_with_payload(self, battle: Battle, actor: Unit, queued_action: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok or payload is None:
            return ok, reason
        try:
            allowed = payload_position(payload) in self.destinations(battle, actor)
        except (ActionError, KeyError, TypeError, ValueError):
            allowed = False
        return (True, "") if allowed else (False, "绳索回位落格不合法。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def reaction_preview(self, battle: Battle, actor: Unit, queued_action: QueuedAction) -> dict[str, Any]:
        return self.preview(battle, actor)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.destinations(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        old = min((battle.distance_between_units(actor, enemy) for enemy in enemies), default=6)
        new = min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=6)
        return (new - old) * (25.0 if actor.current_hp <= actor.max_health / 2 else 9.0) - 15.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_reaction_score(self, context: AIReactionScoreContext) -> float:
        destination = context.destination()
        if destination not in self.destinations(context.battle, context.actor):
            return -1000.0
        retreat = self.ai_payload_value(context.battle, context.actor, context.payload)
        if (context.actor.unit_id in context.queued_action.target_unit_ids
                and not context.destination_still_targeted(destination)):
            return max(0.0, retreat) + context.threat(context.actor)
        return retreat

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError("绳索回位落格已失效。")
        battle.move_unit(actor, cell, via_skill=True, allow_anywhere=True,
                         tags={"rope_return", "teleport"})


class BindingLock(FlagStatus):
    def __init__(self, duration: int) -> None:
        super().__init__("束缚击封锁", "cannot_move", duration=duration,
                         description=f"{duration}个本人轮不能移动或使用主动技能。")

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return ((True, "束缚击禁止主动技能。") if actor is self.owner and skill.timing == "active"
                else (False, ""))


class BindingShotSkill(Skill):
    ai_payload_value_owned = True
    target_unit_is_anchor = True

    def __init__(self) -> None:
        super().__init__("binding_shot", "束缚击",
                         "每3本人轮一次；范内敌方无伤破魔；后方两格有单位或地形则禁移/主动技能三轮，否则禁下轮。",
                         cooldown_turns=3, target_mode="enemy")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.skill_can_select_rider(actor, self, unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def behind(self, battle: Battle, actor: Unit, target: Unit) -> tuple[Unit | None, bool]:
        if actor.position is None or target.position is None:
            return None, False
        body = min(battle.unit_cells(target), key=lambda cell: actor.position.distance_to(cell))
        dx = (body.x > actor.position.x) - (body.x < actor.position.x)
        dy = (body.y > actor.position.y) - (body.y < actor.position.y)
        for step in (1, 2):
            cell = body.offset(dx * step, dy * step)
            if not battle.in_bounds(cell):
                break
            other = next((unit for unit in battle.effect_units_at_cells([cell])
                          if unit is not target and _present(unit)), None)
            if other is not None:
                return other, False
            if ((cell.x, cell.y) in battle.blocked_cells
                    or any(getattr(field, "is_terrain", False)
                           and cell in field.affected_cells(battle) for field in battle.field_effects)):
                return None, True
        return None, False

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets or (payload and payload.get("target_unit_id")
                           and payload["target_unit_id"] not in {unit.unit_id for unit in targets}):
            return False, "束缚击没有合法目标。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        secondary = [cell for unit in targets for collateral, _ in [self.behind(battle, actor, unit)]
                     if collateral is not None and battle.unit_can_be_selected(collateral, actor=actor)[0]
                     for cell in battle.unit_cells(collateral)]
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": positions_to_dict(secondary), "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target is None:
            return []
        collateral = battle.units.get(str(payload.get("binding_collateral_id") or ""))
        if "binding_collateral_id" not in payload:
            collateral, _ = self.behind(battle, actor, target)
        return [target] + ([collateral] if collateral is not None else [])

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        collateral, terrain = self.behind(battle, actor, target) if target is not None else (None, False)
        return {"binding_collateral_id": collateral.unit_id if collateral is not None else "",
                "binding_recipient_cells": {unit.unit_id: positions_to_dict(battle.unit_cells(unit))
                                            for unit in (target, collateral) if unit is not None},
                "binding_duration": 3 if collateral is not None or terrain else 1}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.magic_immunity:
            return -1000.0
        collateral, terrain = self.behind(battle, actor, target)
        score = 35.0 if collateral is not None or terrain else 15.0
        if collateral is not None:
            score += 30.0 if collateral.player_id != actor.player_id else -55.0
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        metadata = payload if "binding_duration" in payload else self.queued_payload_metadata(battle, actor, payload)
        collateral = battle.units.get(str(metadata.get("binding_collateral_id") or ""))
        duration = int(metadata["binding_duration"])
        original_cells = metadata.get("binding_recipient_cells", {})
        recipients = [unit for unit in (target, collateral) if _present(unit)
                      and (unit.unit_id not in original_cells or battle.unit_hit_count_for_cells(
                          unit, battle.payload_positions(original_cells, unit.unit_id)))]
        for recipient in battle.effect_units(recipients):
            apply_piercing_status_effect(
                battle, actor, recipient, action_name="束缚击",
                status=BindingLock(duration), is_skill=True,
                tags={"skill", "binding_shot"}, cannot_evade=False)
