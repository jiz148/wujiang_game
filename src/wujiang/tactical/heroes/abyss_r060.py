"""R060 深渊：可变尺寸黑洞、双区域普攻、虚空吸魔和暗影移形。"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Trait, Unit
from wujiang.tactical.heroes.ai_candidate_plan import RANKED_CANDIDATES
from wujiang.tactical.heroes.common import is_mana_drain_immune, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.mechanics.square_basic_attack import SquareAreaBasicAttackTrait
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.terrain_helpers import _destroy_terrain_in_cells
from wujiang.tactical.heroes.common import match_payload_pattern


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


class AbyssManaNineTrait(Trait):
    def __init__(self) -> None:
        super().__init__("魔上限9", "魔上限为9；初始魔仍为基础魔能力值。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return 9.0 if stat_name == "mana" else value


class AbyssSquareAttackTrait(SquareAreaBasicAttackTrait):
    def __init__(self) -> None:
        super().__init__("深渊")
        self.description = "每次普通攻击依次选择两片互不重叠的2×2区域，各结算一次，共耗一次攻击机会。"

    def paired_patterns(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position], Position, list[Position]]]:
        patterns = self.patterns(battle, actor)
        return [(first_anchor, first, second_anchor, second)
                for first_anchor, first in patterns
                for second_anchor, second in patterns
                if first_anchor != second_anchor and not set(first).intersection(second)]

    def selected_areas(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any] | None) -> tuple[list[Position], list[Position]]:
        data = payload or {}
        if data.get("queued_resolution") and data.get("attack_cells"):
            first = battle.payload_positions(data, "attack_cells")
            return first, battle.payload_positions(data, "second_attack_cells")
        anchors = battle.payload_positions(data, "cells")
        if len(anchors) == 2:
            for first_anchor, first, second_anchor, second in self.paired_patterns(battle, actor):
                if anchors == [first_anchor, second_anchor]:
                    return first, second
        if data.get("reaction_attack") and not anchors:
            target = battle.units.get(str(data.get("target_unit_id") or ""))
            for _, first, _, second in self.paired_patterns(battle, actor):
                if target is not None and set(first).intersection(battle.unit_cells(target)):
                    return first, second
        raise ActionError("深渊普攻须依次选择两片不重叠的合法2×2区域。")

    def area(self, battle: Battle, actor: Unit,
             payload: dict[str, Any] | None) -> list[Position]:
        return self.selected_areas(battle, actor, payload)[0]

    def validate_declaration(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> None:
        self.selected_areas(battle, actor, payload)

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        if not data.get("cells") and not data.get("reaction_attack"):
            return {}
        first, second = self.selected_areas(battle, actor, data)
        result = {"attack_cells": positions_to_dict(first), "area_attack": True,
                  "single_hit_per_recipient": True, "allow_empty_attack_cell": True,
                  "attack_name": "深渊双向普攻第一击"}
        if "declared_area_target_ids" not in data:
            result["declared_area_target_ids"] = [unit.unit_id for unit in
                                                  battle.effect_units_at_cells(first)
                                                  if unit.player_id != actor.player_id]
        if second and not data.get("second_attack_cells"):
            result["second_attack_cells"] = positions_to_dict(second)
            result["second_attack_target_ids"] = [unit.unit_id for unit in
                                                  battle.effect_units_at_cells(second)
                                                  if unit.player_id != actor.player_id]
        return result

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        pairs = self.paired_patterns(battle, actor)
        targets = sorted({unit.unit_id for _, first, _, second in pairs
                          for unit in battle.effect_units_at_cells([*first, *second])
                          if unit.player_id != actor.player_id
                          and battle.unit_can_be_selected(unit, actor=actor)[0]})
        return {"cells": positions_to_dict({anchor for first, _, second, _ in pairs
                                            for anchor in (first, second)}),
                "target_unit_ids": targets, "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [
                    {"pattern": positions_to_dict([first_anchor, second_anchor]),
                     "destination_cells": positions_to_dict([*first, *second])}
                    for first_anchor, first, second_anchor, second in pairs],
                "selection": {"mode": "pattern_cells", "ordered": True,
                              "required_cells": 2,
                              "patterns": [positions_to_dict([first_anchor, second_anchor])
                                           for first_anchor, _, second_anchor, _ in pairs]}}

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        if (actor is not self.owner or not payload.get("second_attack_cells")
                or payload.get("basic_attack_cancelled")
                or payload.get("action_failed_by_effect")):
            return
        cells = battle.payload_positions(payload, "second_attack_cells")
        targets = [battle.units[unit_id] for unit_id in payload.get("second_attack_target_ids", [])
                   if unit_id in battle.units]
        queued = QueuedAction(
            action_type="attack", actor_id=actor.unit_id,
            display_name="深渊双向普攻第二击", speed=1,
            payload={"queued_resolution": True, "attack_cells": positions_to_dict(cells),
                     "area_attack": True, "single_hit_per_recipient": True,
                     "attack_name": "深渊双向普攻第二击", "attack_cost": 0,
                     "declared_area_target_ids": [unit.unit_id for unit in targets],
                     "declaration_id": payload.get("declaration_id")},
            target_unit_ids=[unit.unit_id for unit in targets], target_cells=cells,
            source_player_id=actor.player_id, hostile=bool(targets),
            suppress_logs=actor.is_stealthed() or any(unit.is_stealthed() for unit in targets),
        )
        battle.queue_followup_action(queued)

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        ranked: list[tuple[float, Position, Position]] = []
        scores: dict[Position, float] = {}
        for anchor, area in self.patterns(battle, actor):
            scores[anchor] = sum(
                12.0 if unit.total_shields() else
                min(unit.current_hp, battle.damage_rule.calculate_damage(
                    actor.stat("attack"), unit.stat("defense"))) * 80.0
                for unit in battle.effect_units_at_cells(area)
                if unit.player_id != actor.player_id and _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and not unit.physical_immunity)
        for first_anchor, _, second_anchor, _ in self.paired_patterns(battle, actor):
            value = scores[first_anchor] + scores[second_anchor]
            if value > 0:
                ranked.append((value, first_anchor, second_anchor))
        if not ranked:
            return None
        _, first, second = max(ranked, key=lambda item: (
            item[0], -item[1].y, -item[1].x, -item[2].y, -item[2].x))
        return {"type": "attack", "unit_id": actor.unit_id,
                "cells": positions_to_dict([first, second])}


class AbyssDualAttackMarker(Trait):
    """Keep the second source trait visible while the square trait owns both hits."""

    def __init__(self) -> None:
        super().__init__("双向攻击", "每次普攻选两片互不重叠2×2区域，各结算一次。")


class AbyssBlackHoleSkill(Skill):
    """Spend N mana to attack a declared N×N area and destroy its terrain."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_candidate_plan = RANKED_CANDIDATES
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("abyss_black_hole", "黑洞",
                         "实际支付N魔（N≥2），在当前范内声明N×N范围攻击；半破魔并破坏地形。",
                         mana_cost=2, target_mode="cell")

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        raw = str((payload or {}).get("choice_code") or "")
        return float(int(raw)) if raw.isdigit() and 2 <= int(raw) <= 9 else 2.0

    def patterns(self, battle: Battle, actor: Unit, size: int) -> list[list[Position]]:
        return [cells for cells in remote_rectangle_patterns(battle, actor, size, size)
                if len(cells) == size * size]

    def choices(self, battle: Battle, actor: Unit) -> list[dict[str, Any]]:
        return [{"code": str(size), "label": f"{size}魔 · {size}×{size}",
                 "patterns": [positions_to_dict(cells) for cells in self.patterns(battle, actor, size)]}
                for size in range(2, 10) if self.mana_payer(battle, actor).can_pay_mana(
                    self.mana_cost_for_payload(battle, actor, {"choice_code": str(size)}))]

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_black_hole_cells")
        if declared:
            return declared
        raw = str(payload.get("choice_code") or "")
        if not raw.isdigit() or not 2 <= int(raw) <= 9:
            raise ActionError("黑洞须声明本次支付2至9魔。")
        return match_payload_pattern(payload, self.patterns(battle, actor, int(raw)))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.choices(battle, actor):
            return False, "当前魔不足以使用黑洞。"
        if payload and ("choice_code" in payload or "cells" in payload):
            try:
                self.selected_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self.choices(battle, actor)
        cells = {Position(int(raw["x"]), int(raw["y"]))
                 for choice in choices for pattern in choice["patterns"] for raw in pattern}
        return {"cells": positions_to_dict(cells), "target_unit_ids": [
                    unit.unit_id for unit in battle.all_units()
                    if _present(unit) and set(battle.unit_cells(unit)).intersection(cells)
                    and (unit.player_id == actor.player_id
                         or battle.unit_can_be_selected(unit, actor=actor)[0])],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "choice_pattern", "ordered": False,
                              "choice_prompt": "选择实际付魔N及N×N攻击区域。",
                              "choices": choices}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        try:
            return self.selected_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return []

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        return battle.effect_units_at_cells(cells) if cells else []

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.selected_cells(battle, actor, payload)
        return {"declared_black_hole_cells": positions_to_dict(cells),
                "declared_black_hole_target_ids": [unit.unit_id for unit in
                                                   battle.effect_units_at_cells(cells)]}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.selected_cells(battle, actor, payload)
        declared_ids = payload.get("declared_black_hole_target_ids")
        targets = ([battle.units.get(str(unit_id)) for unit_id in declared_ids]
                   if declared_ids is not None else self.get_target_units_for_payload(battle, actor, payload))
        for target in targets:
            if not _present(target) or not set(cells).intersection(battle.unit_cells(target)):
                continue
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("attack"),
                is_skill=True, action_name=self.name,
                half_ignore_shield=True,
                area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", "attack", self.code}))
        _destroy_terrain_in_cells(battle, actor, cells, self.name)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for size in range(2, 10):
            if not self.mana_payer(battle, actor).can_pay_mana(
                    self.mana_cost_for_payload(battle, actor, {"choice_code": str(size)})):
                continue
            scored = []
            for cells in self.patterns(battle, actor, size):
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": self.code, "choice_code": str(size),
                           "cells": positions_to_dict(cells)}
                score = self._area_value(battle, actor, cells, size)
                if score > 0:
                    scored.append((score, payload))
            scored.sort(key=lambda item: item[0], reverse=True)
            result.extend(payload for _, payload in scored[:3])
        return result

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_empty_payload_filter_reason(self, context: Any,
                                       preview_patterns: list[Any]) -> str | None:
        del preview_patterns
        return ("no_profitable_black_hole_area"
                if not self.ai_payload_candidates(context.battle, context.actor, context.action)
                else None)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        return self._area_value(battle, actor, cells,
                                self.mana_cost_for_payload(battle, actor, payload))

    def _area_value(self, battle: Battle, actor: Unit,
                    area: list[Position], cost: float) -> float:
        cells = set(area)
        value = 0.0
        for unit in battle.all_units():
            if (not _present(unit) or not cells.intersection(battle.unit_cells(unit))
                    or (unit.player_id != actor.player_id
                        and not battle.unit_can_be_selected(unit, actor=actor)[0])):
                continue
            damage = min(unit.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), unit.stat("defense")))
            worth = damage * (85.0 if unit.player_id != actor.player_id else -115.0)
            value += worth
        terrain = sum(bool(getattr(unit, "is_terrain", False))
                      for unit in battle.all_units()
                      if _present(unit) and cells.intersection(battle.unit_cells(unit)))
        return value + terrain * 8.0 - cost * 17.0

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class AbyssArcaneVoidSkill(Skill):
    """Drain one mana from each affected enemy with piercing non-damage rules."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("abyss_arcane_void", "奥数虚空",
                         "每本人轮一次；周围5×5内敌人各受无伤破魔吸魔。",
                         max_uses_per_turn=1, target_mode="self")

    def area(self, battle: Battle, actor: Unit,
             payload: dict[str, Any] | None = None) -> list[Position]:
        declared = battle.payload_positions(payload or {}, "declared_arcane_void_cells")
        return declared or square_around_cells(battle, battle.unit_cells(actor), 2)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.area(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells)
                                    if unit.player_id != actor.player_id
                                    and battle.unit_can_be_selected(unit, actor=actor)[0]],
                "secondary_cells": [], "requires_target": False}

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "declared_arcane_void_cells": positions_to_dict(self.area(battle, actor)),
            "declared_arcane_void_target_ids": [unit.unit_id for unit in
                                                 self.get_target_units_for_payload(battle, actor, payload)],
        }

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.area(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(self.area(battle, actor, payload))
                if unit.player_id != actor.player_id]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = set(self.area(battle, actor, payload))
        declared_ids = payload.get("declared_arcane_void_target_ids")
        targets = ([battle.units.get(str(unit_id)) for unit_id in declared_ids]
                   if declared_ids is not None else self.get_target_units_for_payload(battle, actor, payload))
        for target in targets:
            if (not _present(target) or target.player_id == actor.player_id
                    or not cells.intersection(battle.unit_cells(target))):
                continue
            recipient = battle.effect_recipient(target)
            ctx = battle.validate_target(actor, recipient, action_name=self.name,
                                         is_skill=True, is_hostile=True,
                                         ignore_shield=True, resolve_defenses=False,
                                         record_effect_on_validation=False,
                                         tags={"skill", self.code})
            if ctx.cancelled:
                if ctx.reason:
                    battle.log_public_event(ctx.reason, source=actor, target=recipient)
                continue
            recipient = ctx.target
            if recipient.total_shields() > 0:
                recipient.consume_one_shield()
                battle.emit_defense_visual_event(source=actor, target=recipient,
                                                 action_name=self.name,
                                                 defense_reason="shield_break")
                battle.log_public_event(f"{recipient.name} 的 1 层护盾被【{self.name}】贯穿并打碎。",
                                        source=actor, target=recipient)
            if recipient.dodge_charges > 0:
                recipient.dodge_charges -= 1
                battle.log_public_event(f"{recipient.name} 闪避了【{self.name}】。",
                                        source=actor, target=recipient)
                continue
            if is_mana_drain_immune(recipient):
                battle.log_public_event(f"{recipient.name} 无法被【{self.name}】吸魔。",
                                        source=actor, target=recipient)
                continue
            amount = recipient.drain_mana(1.0)
            actor.gain_mana(amount)
            if amount > 0:
                battle.record_skill_effect(recipient)
            battle.log_public_event(f"{actor.name} 从 {recipient.name} 吸取 {amount:g} 魔。",
                                    source=actor, target=recipient)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        score = 0.0
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if (not _present(target) or not battle.unit_can_be_selected(target, actor=actor)[0]
                    or target.magic_immunity or target.skill_non_damage_effects_blocked()):
                continue
            if not is_mana_drain_immune(target):
                score += min(1.0, target.current_mana) * 45.0
            if target.total_shields() > 0:
                score += 12.0
        return score - 5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class AbyssShadowShiftSkill(Skill):
    """Trade the rest of this turn for a legal five-step reposition and 5 mana."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_candidate_plan = RANKED_CANDIDATES
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("abyss_shadow_shift", "暗影移形",
                         "移动至5格内的合法落格，随后当前魔变为5并结束本人回合。",
                         target_mode="cell")

    def landings(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor) or actor.cannot_move:
            return []
        candidates = []
        for y in range(battle.height):
            for x in range(battle.width):
                cell = Position(x, y)
                if cell == actor.position or not battle.can_place_unit(actor, cell, mover=actor):
                    continue
                try:
                    path = battle.find_path(actor, cell, max_distance=5)
                except ActionError:
                    continue
                if 1 <= len(path) - 1 <= 5:
                    candidates.append(cell)
        return candidates

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> Position | None:
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError):
            return None
        if (not _present(actor) or actor.cannot_move or cell == actor.position
                or not battle.in_bounds(cell)
                or not battle.can_place_unit(actor, cell, mover=actor)):
            return None
        try:
            path = battle.find_path(actor, cell, max_distance=5)
        except ActionError:
            return None
        return cell if 1 <= len(path) - 1 <= 5 else None

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.cannot_move:
            return False, "当前不能位移。"
        if not self.landings(battle, actor):
            return False, "五步内没有合法落格。"
        if payload and ("x" in payload or "y" in payload) and self.selected(battle, actor, payload) is None:
            return False, "请选择五步内合法落格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.landings(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        selected = self.selected(battle, actor, payload)
        return [selected] if selected is not None else []

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        landing = self.selected(battle, actor, payload)
        if landing is None:
            battle.log_public_event(f"{actor.name} 的暗影移形落格已失效。", source=actor)
            return
        battle.move_unit(actor, landing, via_skill=True, max_distance=5,
                         tags={"abyss_shadow_shift"})
        if actor.position == landing:
            actor.current_mana = 5.0
            battle.log_public_event(f"{actor.name} 暗影移形后魔变为5，并结束当前回合。",
                                    source=actor)
            battle.request_turn_end_after_resolution()

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = sorted(self.landings(battle, actor),
                        key=lambda cell: self._landing_value(battle, actor, cell), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in ranked[:24]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def _landing_value(self, battle: Battle, actor: Unit, selected: Position) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        before = min((battle.unit_distance_to_cell(unit, actor.position) for unit in enemies), default=5)
        after = min((battle.unit_distance_to_cell(unit, selected) for unit in enemies), default=5)
        mana_value = (5.0 - actor.current_mana) * 18.0
        approach = (before - after) * 7.0
        return mana_value + approach - 10.0

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        selected = self.selected(battle, actor, payload)
        return (self._landing_value(battle, actor, selected)
                if selected is not None else -1000.0)

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0
