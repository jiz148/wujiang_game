"""R091 天使则拉: source-owned gate geometry and its follow-up skills."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, HealContext, Position, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.ai_candidate_plan import RANKED_CANDIDATES
from wujiang.tactical.heroes.common import match_payload_pattern, positions_to_dict
from wujiang.tactical.heroes.mechanics.area_helpers import area_patterns_preview, resolve_area_damage
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


def _gate(battle: Battle, actor: Unit) -> HeavenGateField | None:
    return next((effect for effect in battle.field_effects
                 if isinstance(effect, HeavenGateField) and effect.owner_id == actor.unit_id), None)


class HeavenGateField(BattleFieldEffect):
    def __init__(self, owner_id: str, cells: list[Position]) -> None:
        super().__init__("天堂之门", "不占格的公开3×3门区。")
        self.owner_id = owner_id
        self.cells = frozenset(cells)

    def affected_cells(self, battle: Battle) -> list[Position]:
        return sorted(self.cells, key=lambda cell: (cell.y, cell.x))

    def board_marker(self, battle: Battle) -> str:
        return "门"

    def contains(self, battle: Battle, unit: Unit) -> bool:
        return (unit.alive and not unit.banished and unit.position is not None
                and any(cell in self.cells for cell in battle.unit_cells(unit)))

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["source_unit_id"] = self.owner_id
        return data


class HeavenGateRecoveryTrait(Trait):
    def __init__(self) -> None:
        super().__init__("门中自然回复", "在自己的天堂之门中，本人轮初自然回血1/4。")

    def on_owner_turn_start(self, battle: Battle) -> None:
        actor = self.owner
        if actor is not None and (gate := _gate(battle, actor)) is not None and gate.contains(battle, actor):
            battle.heal(HealContext(source=actor, target=actor, amount=0.25,
                                    action_name="天堂之门自然回复", tags={"natural_recovery"}))


class HeavenGateSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_candidate_plan = RANKED_CANDIDATES
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("heavens_gate", "天堂之门",
                         "每3本人轮一次，范10内声明一个3×3不占格门区；再用时重置旧门。",
                         cooldown_turns=3, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [cells for cells in remote_rectangle_patterns(
            battle, actor, 3, 3, attack_range=10) if len(cells) == 9]

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("cells"):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return (True, "") if self.patterns(battle, actor) else (False, "没有合法的3×3门区。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        previous = _gate(battle, actor)
        if previous is not None:
            battle.remove_field_effect(previous)
        battle.add_field_effect(HeavenGateField(actor.unit_id, cells))
        battle.log_public_event(f"{actor.name} 在3×3区域打开天堂之门。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = set(self.chosen_cells(battle, actor, payload))
        except (ActionError, TypeError, ValueError):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished and unit.position is not None]
        if not enemies:
            return -1000.0
        value = 20.0 + (20.0 if any(cell in cells for cell in battle.unit_cells(actor)) else 0.0)
        value += 12.0 * sum(any(cell in cells for cell in battle.unit_cells(unit)) for unit in enemies)
        value += 4.0 * sum(any(cell in cells for cell in battle.unit_cells(unit))
                           for unit in battle.player_units(actor.player_id) if unit is not actor)
        if (old := _gate(battle, actor)) is not None:
            value -= 15.0 + 10.0 * old.contains(battle, actor)
        return value

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class KnockGateSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("knock_gate", "敲门",
                         "每本人轮一次，取消自己的天堂之门，并对门区内敌军造成破魔技能伤。",
                         max_uses_per_turn=1)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if _gate(battle, actor) is not None else (False, "尚未声明天堂之门。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        gate = _gate(battle, actor)
        cells = gate.affected_cells(battle) if gate is not None else []
        targets = [unit.unit_id for unit in battle.effect_units_at_cells(cells)
                   if unit.player_id != actor.player_id]
        return {"cells": positions_to_dict(cells), "target_unit_ids": targets,
                "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        gate = _gate(battle, actor)
        return gate.affected_cells(battle) if gate is not None else []

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(
            self.get_target_cells_for_payload(battle, actor, payload))
                if unit.player_id != actor.player_id]

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        gate = _gate(battle, actor)
        if gate is None:
            battle.log_public_event(f"{actor.name} 的敲门因门已消失而失效。", source=actor)
            return
        cells = gate.affected_cells(battle)
        battle.remove_field_effect(gate)
        resolve_area_damage(battle, actor, action_name=self.name, cells=cells,
                            attack_power=actor.stat("attack"), tags={"skill", self.code},
                            enemy_only=True, ignore_shield=True)
        battle.log_public_event(f"{actor.name} 敲碎天堂之门。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        gate = _gate(battle, actor)
        if gate is None:
            return -1000.0
        enemies = self.get_target_units_for_payload(battle, actor, payload)
        value = sum(28.0 + max(0.0, float(battle.damage_rule.calculate_damage(
            actor.stat("attack"), unit.stat("defense")))) * 60.0
                    for unit in enemies if not unit.magic_immunity)
        return value - 24.0 - (18.0 if gate.contains(battle, actor) else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return any(not unit.magic_immunity for unit in self.get_target_units_for_payload(
            battle, actor, payload))


_DIRECTIONS = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
               if (dx, dy) != (0, 0)]


def _placement_choices(battle: Battle, target: Unit, gate: HeavenGateField,
                       reserved: set[Position] | None = None) -> list[Position]:
    """Offer free gate cells first, then the nearest legal surrounding cells."""
    reserved = reserved or set()
    inside = [cell for cell in gate.affected_cells(battle)
              if all(body in gate.cells for body in target.footprint_cells_at(cell))
              and not any(body in reserved for body in target.footprint_cells_at(cell))
              and battle.can_place_unit(target, cell, ignore=target, mover=target)]
    if inside:
        return inside
    distances: list[tuple[int, Position]] = []
    for y in range(battle.height):
        for x in range(battle.width):
            cell = Position(x, y)
            if any(body in reserved for body in target.footprint_cells_at(cell)):
                continue
            if not battle.can_place_unit(target, cell, ignore=target, mover=target):
                continue
            distance = min(cell.distance_to(gate_cell) for gate_cell in gate.cells)
            if distance > 0:
                distances.append((distance, cell))
    nearest = min((distance for distance, _ in distances), default=None)
    return [cell for distance, cell in distances if distance == nearest]


class StairwayToHeavenSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    requires_choice_replay_when_used = True
    ai_optional_choice_owned = True
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("stairway_to_heaven", "Stairway_to_Heaven",
                         "每本人轮一次，直线移动最多6格，再任选周围单位；各自可连锁的破魔、不可回避效果把它们瞬移到天堂之门。",
                         max_uses_per_turn=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None or actor.cannot_move or _gate(battle, actor) is None:
            return []
        result = []
        for dx, dy in _DIRECTIONS:
            for steps in range(1, 7):
                cell = actor.position.offset(dx * steps, dy * steps)
                if not battle.in_bounds(cell) or not battle.can_place_unit(actor, cell, mover=actor):
                    continue
                try:
                    battle.find_path(actor, cell, max_distance=6, straight_only=True)
                except ActionError:
                    continue
                result.append(cell)
        return result

    def selected_destination(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> Position:
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("Stairway须选择直线移动落格。") from exc
        if cell not in self.destinations(battle, actor):
            raise ActionError("Stairway落格不是当前可到达的六格直线路径。")
        return cell

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if _gate(battle, actor) is None:
            return False, "尚未声明天堂之门。"
        if not self.destinations(battle, actor):
            return False, "没有可到达的直线落格。"
        if payload and ("x" in payload or "y" in payload):
            try:
                self.selected_destination(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.destinations(battle, actor)
        return {"cells": positions_to_dict(cells), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [self.selected_destination(battle, actor, payload)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            destination = self.selected_destination(battle, actor, payload)
            moved = battle.move_unit(actor, destination, via_skill=True, straight_only=True,
                                     max_distance=6, tags={self.code})
        except ActionError:
            battle.log_public_event(f"{actor.name} 的Stairway移动被阻挡。", source=actor)
            return
        if moved.cancelled or actor.position != destination or (gate := _gate(battle, actor)) is None:
            return
        candidates = [unit for unit in battle.all_units()
                      if unit is not actor and unit.alive and not unit.banished
                      and unit.position is not None
                      and battle.distance_between_units(actor, unit) <= 1
                      and battle.unit_can_be_selected(unit, actor=actor)[0]]
        reserved: set[Position] = set()
        for target in candidates:
            selected = battle.optional_position_choice(
                actor, [target.unit_id], action_name=f"Stairway：是否搬送{target.name}",
                kind="optional_unit_selection",
                choice_context={"stairway_to_heaven": actor.unit_id,
                                "target_unit_id": target.unit_id,
                                "option_labels": {target.unit_id: target.name}},
            )
            if selected != target.unit_id:
                continue
            positions = _placement_choices(battle, target, gate, reserved)
            options = [f"{cell.x},{cell.y}" for cell in positions]
            choice = battle.optional_position_choice(
                actor, options, action_name=f"Stairway：选择{target.name}落格",
                kind="required_placement",
                choice_context={"stairway_to_heaven": actor.unit_id,
                                "target_unit_id": target.unit_id,
                                "placement_cells": positions_to_dict(positions)},
            )
            if choice not in options:
                continue
            landing = positions[options.index(choice)]
            reserved.update(target.footprint_cells_at(landing))
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"Stairway搬送{target.name}",
                effect_code="stairway_to_heaven_transfer", target_units=[target],
                target_cells=[cell for cell in battle.unit_cells(target)],
                include_cell_units=False,
                payload={"landing_x": landing.x, "landing_y": landing.y,
                         "ignore_shield": True, "cannot_evade": True},
                effect_resolver=self._resolve_transfer,
            )

    def _resolve_transfer(self, battle: Battle, actor: Unit, queued: Any) -> None:
        target = battle.units.get(queued.target_unit_ids[0]) if queued.target_unit_ids else None
        gate = _gate(battle, actor)
        if target is None or not target.alive or target.banished or gate is None:
            return
        checked = battle.validate_target(
            actor, target, action_name=self.name, is_skill=True,
            is_hostile=target.player_id != actor.player_id,
            ignore_shield=True, cannot_evade=True,
            tags={"skill", self.code, "displacement"},
        )
        if checked.cancelled or checked.target is not target:
            return
        if target.player_id != actor.player_id and target.total_shields() > 0:
            target.consume_one_shield()
            battle.log_public_event(f"{target.name} 的一层护盾被Stairway贯穿并打碎。",
                                    source=actor, target=target)
        landing = Position(int(queued.payload["landing_x"]), int(queued.payload["landing_y"]))
        if not battle.can_place_unit(target, landing, ignore=target, mover=target):
            battle.log_public_event(f"{target.name} 的天堂之门落格已被占用。", source=actor, target=target)
            return
        try:
            battle.move_unit(target, landing, via_skill=True, forced=True,
                             allow_anywhere=True, tags={self.code, "displacement"})
        except ActionError:
            battle.log_public_event(f"{target.name} 未能被Stairway搬送。", source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            landing = self.selected_destination(battle, actor, payload)
        except ActionError:
            return -1000.0
        value = -10.0
        for unit in battle.all_units():
            if unit is actor or not unit.alive or unit.banished or unit.position is None:
                continue
            distance = min(landing.distance_to(cell) for cell in battle.unit_cells(unit))
            if distance <= 1:
                value += 48.0 if unit.player_id != actor.player_id else 8.0
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 pending: dict[str, Any], choice: str) -> float | None:
        context = pending.get("choice_context") or {}
        if context.get("stairway_to_heaven") != actor.unit_id:
            return None
        target = battle.units.get(str(context.get("target_unit_id") or ""))
        if target is None:
            return -1000.0
        if pending.get("kind") == "optional_unit_selection":
            return (50.0 if target.player_id != actor.player_id else -25.0) if choice != "decline" else 0.0
        if pending.get("kind") == "required_placement":
            if choice == "decline":
                return -1000.0
            try:
                x, y = (int(piece) for piece in choice.split(",", 1))
            except (TypeError, ValueError):
                return -1000.0
            enemy_positions = [unit.position for unit in battle.enemy_units(actor.player_id)
                               if unit is not target and unit.position is not None and unit.alive]
            if not enemy_positions:
                return 1.0
            nearest = min(Position(x, y).distance_to(pos) for pos in enemy_positions)
            return (20.0 + nearest * 3.0 if target.player_id != actor.player_id
                    else 20.0 - nearest * 3.0)
        return None


class HeavenGateStepSkill(Skill):
    """A gate landing and the immediately following ordinary action form one choice."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("heaven_gate_step", "门前瞬移",
                         "己方行动前可先落在天堂之门内，再从新位置完成一次合法行动。",
                         timing="instant", target_mode="cell")
        self._checking_followups = False

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: Any) -> tuple[bool, str]:
        return False, "门前瞬移只可作为己方行动的前段，不能在连锁中使用。"

    def landings(self, battle: Battle, actor: Unit) -> list[Position]:
        gate = _gate(battle, actor)
        if gate is None or actor.position is None or actor.cannot_move:
            return []
        return [cell for cell in gate.affected_cells(battle)
                if cell != actor.position
                and all(body in gate.cells for body in actor.footprint_cells_at(cell))
                and battle.can_place_unit(actor, cell, ignore=actor, mover=actor)]

    def viable_landings(self, battle: Battle, actor: Unit) -> list[Position]:
        if self._checking_followups:
            return []
        can_move = (not actor.cannot_move and not actor.cannot_normal_move
                    and actor.remaining_normal_move_distance(battle) > 0
                    and actor.normal_move_actions_used < actor.normal_move_actions_per_turn())
        can_attack = not actor.cannot_attack and actor.attacks_used < actor.attack_actions_per_turn()
        can_use_skill = any(skill is not self and skill.timing in {"active", "instant"}
                            and skill.cooldown_remaining <= 0
                            and (skill.max_uses_per_turn is None
                                 or skill.uses_this_turn < skill.max_uses_per_turn)
                            and (skill.max_uses_per_battle is None
                                 or skill.uses_this_battle < skill.max_uses_per_battle)
                            for skill in actor.action_skills())
        return self.landings(battle, actor) if can_move or can_attack or can_use_skill else []

    def selected_landing(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> Position:
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("须选择天堂之门内的合法落格。") from exc
        if cell not in self.viable_landings(battle, actor):
            raise ActionError("天堂之门瞬移落格已经失效。")
        return cell

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        if self._checking_followups:
            return False, "门前瞬移不能作为自身的后续行动。"
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.player_id != battle.active_player or not actor.can_take_turn_actions(battle):
            return False, "仅能在自己的己方行动前使用门前瞬移。"
        if not self.viable_landings(battle, actor):
            return False, "天堂之门中没有可接合法行动的落格。"
        if payload and ("x" in payload or "y" in payload):
            try:
                self.selected_landing(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.viable_landings(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [self.selected_landing(battle, actor, payload)]

    @staticmethod
    def _option_code(inner: dict[str, Any]) -> str:
        encoded = json.dumps(inner, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return "action:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:20]

    def followups(self, battle: Battle, actor: Unit) -> list[tuple[str, dict[str, Any], str]]:
        from wujiang.tactical.rooms.ai import attack_payloads_for_action, skill_payloads_for_action

        result: dict[str, tuple[str, dict[str, Any], str]] = {}
        self._checking_followups = True
        try:
            actions = battle.action_snapshot_for(actor)["actions"]
        finally:
            self._checking_followups = False
        for action in actions:
            if not action.get("available") or action.get("code") == self.code:
                continue
            kind = action.get("kind")
            if kind == "move":
                payloads = [{"type": "move", "unit_id": actor.unit_id,
                             "x": cell["x"], "y": cell["y"]}
                            for cell in action.get("preview", {}).get("cells", [])]
            elif kind == "attack":
                payloads = attack_payloads_for_action(battle, actor, action)
            elif kind == "skill" and action.get("timing") in {"active", "instant"}:
                payloads = skill_payloads_for_action(battle, actor, action)
            else:
                continue
            for inner in payloads:
                if inner.get("type") not in {"move", "attack", "skill"}:
                    continue
                code = self._option_code(inner)
                target = battle.units.get(str(inner.get("target_unit_id") or ""))
                cells = inner.get("cells") or []
                detail = (f"→{target.name}" if target is not None
                          else f"→({inner['x']},{inner['y']})" if "x" in inner and "y" in inner
                          else f"→({cells[0]['x']},{cells[0]['y']})" if cells else "")
                result.setdefault(code, (code, inner, f"{action.get('name') or kind}{detail}"))
        return list(result.values())

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            landing = self.selected_landing(battle, actor, payload)
            origin = actor.position
            actor.position = landing
            try:
                available = bool(self.followups(battle, actor))
            finally:
                actor.position = origin
            if not available:
                battle.log_public_event(f"{actor.name} 无法从天堂之门完成后续行动。", source=actor)
                return
            moved = battle.move_unit(actor, landing, via_skill=True, allow_anywhere=True,
                                     tags={self.code})
        except ActionError:
            battle.log_public_event(f"{actor.name} 的门前瞬移落格已失效。", source=actor)
            return
        if moved.cancelled or actor.position != landing:
            return
        options = self.followups(battle, actor)
        if not options:
            battle.log_public_event(f"{actor.name} 瞬移后没有可执行的行动。", source=actor)
            return
        chosen = battle.optional_position_choice(
            actor, [code for code, _, _ in options], action_name="门前瞬移：选择后续行动",
            kind="required_option_selection",
            choice_context={"heaven_gate_step": actor.unit_id,
                            "option_labels": {code: label for code, _, label in options},
                            "option_values": {code: self._followup_value(battle, actor, inner)
                                              for code, inner, _ in options}},
        )
        inner = next((item for code, item, _ in options if code == chosen), None)
        if inner is None:
            return
        try:
            battle.build_queued_action(inner)
            battle.start_action_or_chain(inner)
        except ActionError:
            battle.log_public_event(f"{actor.name} 瞬移后的选定行动已失效。", source=actor)

    def _followup_value(self, battle: Battle, actor: Unit,
                        inner: dict[str, Any]) -> float:
        kind = inner["type"]
        if kind == "move":
            destination = Position(int(inner["x"]), int(inner["y"]))
            enemies = [unit for unit in battle.enemy_units(actor.player_id)
                       if unit.alive and unit.position is not None]
            return (5.0 + max(0, 5 - min(destination.distance_to(unit.position)
                                          for unit in enemies)) * 2.0) if enemies else 0.0
        if kind == "attack":
            target = battle.units.get(str(inner.get("target_unit_id") or ""))
            return (55.0 + max(0.0, actor.stat("attack") - target.stat("defense")) * 20.0
                    if target is not None and target.player_id != actor.player_id else -20.0)
        skill = actor.skill_map().get(str(inner.get("skill_code") or ""))
        if skill is None:
            return -1000.0
        try:
            own_value = skill.ai_payload_value(battle, actor, inner)
        except (ActionError, TypeError, ValueError):
            own_value = None
        return float(own_value) if own_value is not None else 10.0

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.viable_landings(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            landing = self.selected_landing(battle, actor, payload)
        except ActionError:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        if not enemies:
            return -1000.0
        near_after = min(landing.distance_to(cell) for unit in enemies
                         for cell in battle.unit_cells(unit))
        near_before = min(actor.position.distance_to(cell) for unit in enemies
                          for cell in battle.unit_cells(unit))
        return 8.0 + max(0.0, near_before - near_after) * 14.0 + (16.0 if near_after <= actor.targeting_range() else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 pending: dict[str, Any], choice: str) -> float | None:
        context = pending.get("choice_context") or {}
        if context.get("heaven_gate_step") != actor.unit_id:
            return None
        return float((context.get("option_values") or {}).get(choice, -1000.0))


class HeavenGateStepTrait(Trait):
    def __init__(self) -> None:
        super().__init__("门前瞬移", "己方每次行动时可先瞬移至自己天堂之门内合法格。")
        self.granted: HeavenGateStepSkill | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        actor = self.owner
        if actor is None or actor.skill_map().get("heaven_gate_step") is not None:
            return
        self.granted = HeavenGateStepSkill().bind(actor)
        actor.skills.append(self.granted)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.owner is not None and self.granted in self.owner.skills:
            self.owner.skills.remove(self.granted)
        self.granted = None
