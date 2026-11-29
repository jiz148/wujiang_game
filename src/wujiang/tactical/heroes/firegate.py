"""R182 六武冢。火门: planted blast points and two ways to detonate them."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, Position, QueuedAction, Skill,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.clan_guard import (
    ClanGuardTraitBase, clan_neighbors,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


class FiregateBlastPoint(BattleFieldEffect):
    """One visible point; multiple sources and points on one cell remain distinct."""

    def __init__(self, source_id: str, cell: Position, point_id: int) -> None:
        super().__init__("爆炸点", "可由六武冢的连锁爆破或集中爆破引爆。")
        self.source_id = source_id
        self.cell = cell
        self.point_id = point_id

    def affected_cells(self, battle: Battle) -> list[Position]:
        return [self.cell]

    def board_marker(self, battle: Battle) -> str:
        return "爆"


def blast_points(battle: Battle) -> list[FiregateBlastPoint]:
    return [field for field in battle.field_effects
            if isinstance(field, FiregateBlastPoint)]


def _observable_units(battle: Battle, actor: Unit, cells: list[Position]) -> list[Unit]:
    return [unit for unit in battle.effect_units_at_cells(cells)
            if unit.player_id == actor.player_id
            or battle.unit_can_be_selected(unit, actor=actor)[0]]


def _place_blast_points(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    next_id = max((point.point_id for point in blast_points(battle)), default=0) + 1
    for cell in battle.payload_positions(queued.payload, "cells"):
        battle.add_field_effect(FiregateBlastPoint(actor.unit_id, cell, next_id), source=actor)
        next_id += 1


def _remove_blast_points(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    selected = set(queued.payload.get("point_ids") or [])
    for point in list(blast_points(battle)):
        if point.point_id in selected:
            battle.remove_field_effect(point)


class FiregateDamageSkill(Skill):
    """A source-shaped fixed-four damage declaration that leaves blast points."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        raise NotImplementedError

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_firegate_cells")
        return declared or match_payload_pattern(payload, self.patterns(battle, actor))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_firegate_cells": positions_to_dict(
            match_payload_pattern(payload, self.patterns(battle, actor)))}

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有合法攻击区域。"
        if payload and ("cells" in payload or "declared_firegate_cells" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择合法的攻击区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        preview = pattern_selection_preview(patterns)
        preview.update(target_unit_ids=[unit.unit_id for unit in _observable_units(
            battle, actor,
            [cell for group in patterns for cell in group])], secondary_cells=[],
            requires_target=True)
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        points = {(point.cell.x, point.cell.y) for point in blast_points(battle)}
        value = sum(1.5 for cell in cells if (cell.x, cell.y) not in points)
        for target in _observable_units(battle, actor, cells):
            if target.magic_immunity:
                continue
            magnitude = min(4.0, target.current_hp) * 28.0
            value += magnitude if target.player_id != actor.player_id else -magnitude * 1.5
        return value - (36.0 if self.mana_cost else 20.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = sorted(self.patterns(battle, actor),
                        key=lambda cells: self.ai_payload_value(
                            battle, actor, {"cells": positions_to_dict(cells)}), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in ranked[:4]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def execute(self, battle: Battle, actor: Unit,
                payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        battle.queue_area_damage_effect(
            actor=actor, display_name=self.name, cells=cells, attack_power=0,
            raw_damage=4, tags={"skill", self.code})
        battle.queue_skill_effect_action(
            actor=actor, display_name=f"{self.name}·爆炸点", effect_code="firegate_place_points",
            payload={"cells": positions_to_dict(cells)}, target_cells=[],
            effect_resolver=_place_blast_points)


class FiregateHeavyBomb(FiregateDamageSkill):
    def __init__(self) -> None:
        super().__init__("firegate_heavy_bomb", "重磅炸弹",
                         "费1.5魔；范内选4×4，固定4伤，并在区域每格放置爆炸点。",
                         mana_cost=1.5, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 4, 4)


class FiregatePassiveLock(StatusEffect):
    def __init__(self, skill_code: str) -> None:
        super().__init__("炸弹鞭封护", "本全局轮内不能再使用刚才保护炸弹鞭的同一被动技能。",
                         duration=1, tick_scope="any_turn_end")
        self.skill_code = skill_code

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.code == self.skill_code:
            return True, "本轮已用该被动保护炸弹鞭。"
        return False, ""


class FiregateBombWhip(FiregateDamageSkill):
    def __init__(self) -> None:
        super().__init__("firegate_bomb_whip", "炸弹鞭",
                         "每本人轮一次；沿所选方向3格固定4伤并放点；保护此技的同一被动本轮不能再用。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        return [cells for dx, dy in ALL_DIRECTIONS
                if (cells := battle.line_positions(actor.position, (dx, dy), 3))]

    def on_action_chained(self, battle: Battle, declared_action: QueuedAction,
                          reaction: QueuedAction) -> None:
        if (declared_action.payload.get("origin_skill_code") != self.code
                and declared_action.payload.get("skill_code") != self.code):
            return
        if reaction.action_type != "reaction_skill":
            return
        reactor = battle.units.get(reaction.actor_id)
        if reactor is None:
            return
        code = str(reaction.payload.get("action_code") or reaction.payload.get("skill_code") or "")
        used = reactor.skill_map().get(code)
        if used is None or used.timing not in {"passive", "reaction"}:
            return
        if not any(isinstance(status, FiregatePassiveLock) and status.skill_code == code
                   for status in reactor.statuses):
            reactor.add_status(FiregatePassiveLock(code))


class FiregateDivineFire(FiregateDamageSkill):
    def __init__(self) -> None:
        super().__init__("firegate_divine_fire", "六武冢的神火",
                         "每本人轮一次；范内选2×6或6×2，固定4伤并在区域每格放点。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return list({tuple(cells): cells
                     for width, height in ((2, 6), (6, 2))
                     for cells in remote_rectangle_patterns(battle, actor, width, height)}.values())


class FiregateChainBlast(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("firegate_chain_blast", "六武冢的连锁爆破",
                         "每本人轮一次；全部爆炸点各自固定4伤，然后移除全部点。",
                         max_uses_per_turn=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = [point.cell for point in blast_points(battle)]
        return {"cells": positions_to_dict(cells), "target_unit_ids": [
            unit.unit_id for unit in _observable_units(battle, actor, cells)],
            "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [point.cell for point in blast_points(battle)]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.get_target_cells_for_payload(battle, actor, payload))

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        value = 0.0
        for point in blast_points(battle):
            for unit in _observable_units(battle, actor, [point.cell]):
                if unit.magic_immunity:
                    continue
                magnitude = min(4.0, unit.current_hp) * 25.0
                value += magnitude if unit.player_id != actor.player_id else -magnitude * 1.5
        return value - 20.0 if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        points = blast_points(battle)
        for index, point in enumerate(points):
            battle.queue_area_damage_effect(
                actor=actor, display_name=self.name, cells=[point.cell],
                attack_power=0, raw_damage=4, tags={"skill", self.code},
                segment_index=index + 1, segment_count=len(points))
        battle.queue_skill_effect_action(
            actor=actor, display_name=f"{self.name}·移除爆炸点", effect_code="firegate_remove_points",
            payload={"point_ids": [point.point_id for point in points]},
            target_cells=[], effect_resolver=_remove_blast_points)


class FiregateFocusBlast(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("firegate_focus_blast", "六武冢的集中爆破",
                         "范4选一格，以其周围3×3爆炸点数量造成固定伤害，然后移除相关点。",
                         target_mode="cell")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return battle.cells_within_distance(actor, 4) if actor.position else []

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> Position:
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("请选择范4内的集中爆破落格。") from exc
        if cell not in self.cells(battle, actor):
            raise ActionError("集中爆破落格超出范4。")
        return cell

    @staticmethod
    def nearby_points(battle: Battle, cell: Position) -> list[FiregateBlastPoint]:
        return [point for point in blast_points(battle)
                if cell.distance_to(point.cell) <= 1]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("x") is not None:
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.cells(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in _observable_units(battle, actor, cells)],
                "secondary_cells": positions_to_dict([point.cell for point in blast_points(battle)]),
                "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [self.selected(battle, actor, payload)]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.get_target_cells_for_payload(battle, actor, payload))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = sorted(self.cells(battle, actor), key=lambda cell: self.ai_payload_value(
            battle, actor, {"x": cell.x, "y": cell.y}), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "x": cell.x, "y": cell.y}
                for cell in ranked[:4]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        count = len(self.nearby_points(battle, cell))
        if not count:
            return -1000.0
        value = -12.0
        for unit in _observable_units(battle, actor, [cell]):
            if unit.magic_immunity:
                continue
            magnitude = min(float(count), unit.current_hp) * 28.0
            value += magnitude if unit.player_id != actor.player_id else -magnitude * 1.5
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = self.selected(battle, actor, payload)
        points = self.nearby_points(battle, cell)
        if points:
            battle.queue_area_damage_effect(actor=actor, display_name=self.name,
                                            cells=[cell], attack_power=0,
                                            raw_damage=float(len(points)),
                                            tags={"skill", self.code})
        battle.queue_skill_effect_action(
            actor=actor, display_name=f"{self.name}·移除爆炸点", effect_code="firegate_remove_points",
            payload={"point_ids": [point.point_id for point in points]},
            target_cells=[], effect_resolver=_remove_blast_points)


class FiregateClanTrait(ClanGuardTraitBase):
    def __init__(self) -> None:
        super().__init__("火门六武冢", "紫炎的霞城中自然回魔且守+1；周围同族使魔上限+1并可代受致命伤。")

    def _battle(self) -> Battle | None:
        ref = getattr(self.owner, "_battle_ref", None)
        return ref() if callable(ref) else None

    def modify_stat(self, stat_name: str, value: float) -> float:
        battle = self._battle()
        owner = self.owner
        if battle is None or owner is None or not owner.alive:
            return value
        if stat_name == "defense" and battle.unit_in_weather("紫炎的霞城", owner):
            return value + 1
        if stat_name == "mana" and clan_neighbors(battle, owner):
            return value + 1
        return value

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and owner.alive and battle.unit_in_weather("紫炎的霞城", owner):
            gained = owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{owner.name} 在紫炎的霞城中自然回魔+{gained:g}。",
                                        source=owner, target=owner)
