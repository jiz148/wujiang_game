"""R213 船鬼。夜叉 and its independent four-legged ship."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, Skill, Stats, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.red_dragon import RedDragonAreaAttack, RedDragonSummonSkill


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _at_sea(battle: Battle, unit: Unit) -> bool:
    return _present(unit) and battle.unit_in_weather("大海", unit)


class YashaShipAreaAttack(RedDragonAreaAttack):
    """One clicked corner maps to the ship's live 2x2 or sea 3x3 attack."""

    def __init__(self) -> None:
        super().__init__()
        self.name = "四脚巨船炮击"
        self.description = "选2×2区域普攻；在大海中改选3×3区域，半破魔。"

    def patterns(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position]]]:
        if actor.position is None:
            return []
        size = 3 if _at_sea(battle, actor) else 2
        body = set(battle.unit_cells(actor))
        patterns: list[tuple[Position, list[Position]]] = []
        for y in range(battle.height - size + 1):
            for x in range(battle.width - size + 1):
                square = [Position(x + dx, y + dy)
                          for dy in range(size) for dx in range(size)]
                if body.intersection(square) or not any(
                        battle.unit_distance_to_cell(actor, cell) <= actor.targeting_range()
                        for cell in square):
                    continue
                patterns.append((Position(x, y), square))
        return patterns

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        result = super().basic_attack_payload_metadata(battle, actor, payload)
        if result and _at_sea(battle, actor):
            result["half_ignore_shield"] = True
        return result

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        best: tuple[float, Position] | None = None
        for anchor, cells in self.patterns(battle, actor):
            score = 0.0
            for enemy in battle.effect_units_at_cells(cells):
                if enemy.player_id == actor.player_id or enemy.physical_immunity:
                    continue
                damage = battle.damage_rule.calculate_damage(actor.stat("attack"), enemy.stat("defense"))
                impact = min(enemy.current_hp, damage) * 90.0
                if enemy.total_shields():
                    impact = max(impact * (0.5 if _at_sea(battle, actor) else 0.1), 8.0)
                score += impact
            if score > 0 and (best is None or score > best[0]):
                best = score, anchor
        return ({"type": "attack", "unit_id": actor.unit_id,
                 "cells": [best[1].to_dict()]} if best is not None else None)


class YashaShipSeaTrait(Trait):
    def __init__(self) -> None:
        super().__init__("大海四脚巨船", "在大海中速+3，普攻改3×3并半破魔。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = ref() if ref is not None else None
        return value + 3 if stat_name == "speed" and battle is not None and _at_sea(battle, owner) else value


class YashaShipRecovery(Trait):
    def __init__(self) -> None:
        super().__init__("船体叠修", "每次实际受到敌方伤害，下次本人轮初回血1/4，可叠加。")
        self.pending = 0

    def on_battle_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is not None and ctx.target is owner and ctx.actual_damage > 0
                and ctx.source is not None and ctx.source.player_id != owner.player_id):
            self.pending += 1
            battle.log_public_event(f"{owner.name} 累积一层下轮修复（共{self.pending}层）。",
                                    source=owner, target=owner)

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if not _present(owner) or self.pending <= 0:
            return
        layers = self.pending
        self.pending = 0
        for _ in range(layers):
            battle.heal(HealContext(source=owner, target=owner, amount=0.25,
                                    action_name="四脚巨船下轮修复"))
        battle.log_public_event(f"{owner.name} 结算{layers}层下轮修复。",
                                source=owner, target=owner)


class YashaShipRushSkill(Skill):
    """Select a unit or terrain on an eight-direction six-cell ray, then sail toward it."""

    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    _directions = ((-1, -1), (-1, 0), (-1, 1), (0, -1),
                   (0, 1), (1, -1), (1, 0), (1, 1))

    def __init__(self) -> None:
        super().__init__("yasha_ship_rush", "四脚巨船突进",
                         "每本人轮一次；选身前直线六格内单位或地形，尽量直线驶至其周围。",
                         max_uses_per_turn=1, target_mode="cell")

    @staticmethod
    def _direction_to(battle: Battle, actor: Unit,
                      targets: list[Position]) -> list[tuple[int, int]]:
        found = []
        for origin in battle.unit_cells(actor):
            for target in targets:
                dx, dy = target.x - origin.x, target.y - origin.y
                length = max(abs(dx), abs(dy))
                if 1 <= length <= 6 and (dx == 0 or dy == 0 or abs(dx) == abs(dy)):
                    direction = (0 if dx == 0 else dx // abs(dx),
                                 0 if dy == 0 else dy // abs(dy))
                    if direction not in found:
                        found.append(direction)
        return found

    @staticmethod
    def _target_cells(battle: Battle, actor: Unit, cell: Position) -> list[Position]:
        if (cell.x, cell.y) in battle.blocked_cells:
            return [cell]
        unit = next((candidate for candidate in battle.units_at(cell, ignore=actor)
                     if _present(candidate) and battle.unit_can_be_selected(
                         candidate, actor=actor)[0]), None)
        return battle.unit_cells(unit) if unit is not None else []

    def route(self, battle: Battle, actor: Unit, cell: Position) -> list[Position]:
        if actor.position is None:
            return []
        target_cells = self._target_cells(battle, actor, cell)
        if not target_cells:
            return []
        best: list[Position] = []
        best_distance = min(origin.distance_to(target)
                            for origin in battle.unit_cells(actor) for target in target_cells)
        for direction in self._direction_to(battle, actor, target_cells):
            route: list[Position] = []
            for step in range(1, 7):
                anchor = actor.position.offset(direction[0] * step, direction[1] * step)
                if not battle.can_traverse_position(
                        actor, anchor, ignore_units=battle.unit_passes_through_units(actor)):
                    break
                route.append(anchor)
                distance = min(body.distance_to(target)
                               for body in battle.unit_cells_at(actor, anchor) for target in target_cells)
                if distance <= 1 and battle.can_place_unit(actor, anchor, ignore=actor, mover=actor):
                    break
            for index in range(len(route), 0, -1):
                anchor = route[index - 1]
                if not battle.can_place_unit(actor, anchor, ignore=actor, mover=actor):
                    continue
                distance = min(body.distance_to(target)
                               for body in battle.unit_cells_at(actor, anchor) for target in target_cells)
                if distance < best_distance:
                    best, best_distance = route[:index], distance
                break
        return best

    def target_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None or actor.cannot_move:
            return []
        candidates = {cell for unit in battle.all_units() if unit is not actor and _present(unit)
                      and battle.unit_can_be_selected(unit, actor=actor)[0]
                      for cell in battle.unit_cells(unit)}
        candidates.update(Position(x, y) for x, y in battle.blocked_cells)
        return sorted((cell for cell in candidates if self.route(battle, actor, cell)),
                      key=lambda cell: (cell.y, cell.x))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.target_cells(battle, actor):
            return False, "身前六格内没有可驶向的单位或地形。"
        if payload and payload.get("x") is not None:
            cell = Position(int(payload["x"]), int(payload["y"]))
            if cell not in self.target_cells(battle, actor):
                return False, "所选突进目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.target_cells(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in battle.all_units()
                                    if unit is not actor and _present(unit)
                                    and any(cell in battle.unit_cells(unit) for cell in cells)],
                "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [{"pattern": [cell.to_dict()],
                                          "destination_cells": positions_to_dict(self.route(battle, actor, cell)[-1:])}
                                         for cell in cells]}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        if payload.get("x") is None or payload.get("y") is None:
            return []
        return [Position(int(payload["x"]), int(payload["y"]))]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "x": cell.x, "y": cell.y} for cell in self.target_cells(battle, actor)]
        return sorted(payloads, key=lambda item: self.ai_payload_value(battle, actor, item),
                      reverse=True)[:12]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        if not cells:
            return -1000.0
        route = self.route(battle, actor, cells[0])
        if not route:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies:
            return -1000.0
        before = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        after = min(min(body.distance_to(target)
                        for body in battle.unit_cells_at(actor, route[-1])
                        for target in battle.unit_cells(enemy)) for enemy in enemies)
        return (24.0 if after <= actor.targeting_range() < before else 0.0) + (before - after) * 5.0 - 5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        route = self.route(battle, actor, cells[0]) if cells else []
        if not route:
            battle.log_public_event(f"{actor.name} 的突进路线已被堵住。", source=actor)
            return
        battle.move_unit(actor, route[-1], via_skill=True, straight_only=True,
                         max_distance=6, path=route, tags={self.code})
        battle.log_public_event(f"{actor.name} 驶向所选单位或地形周围。", source=actor)


class YashaFourLegShip(AbstractHero):
    hero_code = "yasha_four_leg_ship"
    hero_name = "四脚巨船"
    role = "召唤物"
    attribute = ""
    race = ""
    level = 1
    base_stats = Stats(attack=5, defense=6, speed=3, attack_range=4, mana=0)
    stat_minimums = {"mana": 0.0}
    footprint_width = 2
    footprint_height = 2
    raw_skill_text = "四脚巨船突进"
    raw_trait_text = "2×2；2×2区域普攻；敌伤后下轮修复；大海中速+3、3×3半破魔。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return [YashaShipRushSkill()]

    def build_traits(self) -> list[Trait]:
        return [YashaShipAreaAttack(), YashaShipSeaTrait(), YashaShipRecovery()]


class YashaFourLegShipSkill(RedDragonSummonSkill):
    """Summon the exact four-cell vessel using the ordinary click-cell contract."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "yasha_four_leg_ship"
        self.name = "四脚巨船"
        self.description = "在本体当前范内选择完整合法2×2落格，召唤四脚巨船。"

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        probe = YashaFourLegShip(actor.player_id)
        return [Position(x, y) for y in range(battle.height) for x in range(battle.width)
                if battle.unit_distance_to_cell(actor, Position(x, y)) <= actor.targeting_range()
                and battle.can_place_unit(probe, Position(x, y))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (False, reason.replace("红龙", "四脚巨船")) if not ok else (True, "")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = Position(int(payload["x"]), int(payload["y"]))
        if cell not in self.cells(battle, actor):
            battle.log_public_event(f"{actor.name} 的四脚巨船落格已被占据。", source=actor)
            return
        ship = YashaFourLegShip(actor.player_id)
        battle.summon_unit(ship, cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 召唤四脚巨船。", source=actor, target=ship)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        if not cells or cells[0] not in self.cells(battle, actor):
            return -1000.0
        ships = [unit for unit in battle.player_units(actor.player_id)
                 if unit.hero_code == "yasha_four_leg_ship" and _present(unit)]
        if len(ships) >= 2:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies:
            return -1000.0
        near = min(battle.unit_distance_to_cell(enemy, cells[0]) for enemy in enemies)
        return 54.0 - 7.0 * near - 34.0 * len(ships)
