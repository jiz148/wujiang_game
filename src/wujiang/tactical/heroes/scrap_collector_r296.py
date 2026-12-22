"""Confirmed R296 magnetic wall movement and end-turn damage."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import payload_position, positions_to_dict


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class MagneticWall(AbstractHero):
    hero_code = "scrap_collector_magnetic_wall"
    hero_name = "磁铁墙"
    role = "地形单位"
    attribute = "雷"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=0, defense=5, speed=0, attack_range=1, mana=0)
    stat_minimums = {"attack": 0.0, "speed": 0.0, "mana": 0.0}
    raw_skill_text = ""
    raw_trait_text = "被视为可站立地形单位；不能独立行动。"

    def __init__(self, player_id: int) -> None:
        self.is_terrain = True
        self.standable_terrain = True
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []

    def can_take_turn_actions(self, battle: Battle) -> bool:
        return False


def own_magnetic_walls(battle: Battle, owner: Unit) -> list[MagneticWall]:
    return [unit for unit in battle.all_units()
            if isinstance(unit, MagneticWall) and _present(unit)
            and unit.summoner_id == owner.unit_id]


class MagneticWallSkill(Skill):
    public_summon_type = MagneticWall
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("scrap_magnetic_wall", "磁铁墙",
                         "每本人回合免费一次；在本人周围一格合法空位召唤一座攻0守5速0范1的磁铁墙。",
                         max_uses_per_turn=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor):
            return []
        footprint = set(battle.unit_cells(actor))
        probe = MagneticWall(actor.player_id)
        cells = {cell for origin in footprint for cell in battle.neighbors(origin)
                 if cell not in footprint}
        return [cell for cell in sorted(cells, key=lambda position: (position.y, position.x))
                if battle.can_place_unit(probe, cell)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "周围没有可召唤磁铁墙的合法空位。"
        if payload and payload.get("x") is not None and payload_position(payload) not in cells:
            return False, "磁铁墙落格不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.destinations(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        if not enemies:
            return -1000.0
        nearest = min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies)
        cover = 18.0 if battle.unit_distance_to_cell(actor, cell) == 1 else 0.0
        crowd = sum(1 for wall in own_magnetic_walls(battle, actor)
                    if battle.unit_distance_to_cell(wall, cell) <= 1)
        return 20.0 + cover + max(0.0, 5.0 - nearest) * 7.0 - crowd * 9.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError("磁铁墙落格已失效。")
        wall = MagneticWall(actor.player_id)
        battle.summon_unit(wall, cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 用【{self.name}】在 ({cell.x},{cell.y}) 召唤磁铁墙。",
                                source=actor, target=wall)


class ScrapForceSkill(MagneticWallSkill):
    """A cell is legal when it belongs to any selected cardinal front 8×8."""

    def __init__(self) -> None:
        Skill.__init__(self, "scrap_force", "废品原力",
                       "每2本人轮一次；在任一正交朝向的身前8×8区域合法空格召唤磁铁墙。",
                       cooldown_turns=2, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        from wujiang.tactical.heroes.frost_dragon import _front_cells

        if not _present(actor):
            return []
        probe = MagneticWall(actor.player_id)
        candidates = {cell for direction in ((1, 0), (-1, 0), (0, 1), (0, -1))
                      for cell in _front_cells(battle, actor, direction, depth=8, width=8)}
        return [cell for cell in sorted(candidates, key=lambda position: (position.y, position.x))
                if battle.can_place_unit(probe, cell)]


class MagneticShieldGuard(StatusEffect):
    def __init__(self, active_turn_number: int) -> None:
        super().__init__("磁力护罩", "下一个通用英雄回合内的下一次伤害无效。")
        self.active_turn_number = active_turn_number

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is not self.owner or battle.turn_number != self.active_turn_number:
            return
        ctx.cancelled = True
        ctx.reason = f"{ctx.target.name} 的磁力护罩抵消了本次伤害。"
        if self.owner is not None:
            self.owner.remove_status(self, battle)

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if battle.turn_number >= self.active_turn_number and self.owner is not None:
            self.owner.remove_status(self, battle)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["active_turn_number"] = self.active_turn_number
        return data


class MagneticShieldSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("scrap_magnetic_shield", "磁力护罩",
                         "每本人回合免费一次；破坏周围一座同源磁铁墙，"
                         "使本人在下一个通用英雄回合内的下一次伤害无效。",
                         max_uses_per_turn=1, target_mode="ally")

    def walls(self, battle: Battle, actor: Unit) -> list[MagneticWall]:
        return [wall for wall in own_magnetic_walls(battle, actor)
                if battle.distance_between_units(actor, wall) == 1]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        walls = self.walls(battle, actor)
        if not walls:
            return False, "周围没有可用于护罩的同源磁铁墙。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
            wall.unit_id for wall in walls}:
            return False, "只能破坏周围的同源磁铁墙。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        walls = self.walls(battle, actor)
        return {"cells": positions_to_dict(cell for wall in walls
                                            for cell in battle.unit_cells(wall)),
                "target_unit_ids": [wall.unit_id for wall in walls],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [wall for wall in self.walls(battle, actor)
                if wall.unit_id == payload.get("target_unit_id")]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": wall.unit_id} for wall in self.walls(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.get_target_units_for_payload(battle, actor, payload):
            return -1000.0
        threats = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if _present(enemy) and battle.distance_between_units(enemy, actor)
                   <= enemy.targeting_range() + enemy.normal_move_distance()]
        return (55.0 + 100.0 / max(0.25, actor.current_hp)) if threats else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        wall = next(iter(self.get_target_units_for_payload(battle, actor, payload)), None)
        if wall is None:
            raise ActionError("护罩所需的同源磁铁墙已不在周围。")
        wall.current_hp = 0
        wall.alive = False
        battle.log_public_event(f"{actor.name} 破坏磁铁墙并蓄起下回合磁力护罩。",
                                source=actor, target=wall)
        battle.remove_unit(wall)
        actor.add_status(MagneticShieldGuard(battle.turn_number + 1), source=actor)


class MagneticChainSkill(Skill):
    requires_direct_unit_target_line = False
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_pure_movement = True

    def __init__(self) -> None:
        super().__init__("scrap_magnetic_chain", "磁力铁链",
                         "每本人回合免费两次；选择五格内并列最近的可见非地形单位，"
                         "沿无阻直线移动到其周围合法格。",
                         max_uses_per_turn=2, target_mode="unit")

    def nearest_targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        if not _present(actor) or actor.cannot_move:
            return []
        candidates = [unit for unit in battle.all_units()
                      if unit is not actor and _present(unit) and not getattr(unit, "is_terrain", False)
                      and battle.unit_can_be_selected(unit, actor=actor)[0]
                      and battle.distance_between_units(actor, unit) <= 5]
        if not candidates:
            return []
        nearest = min(battle.distance_between_units(actor, unit) for unit in candidates)
        return [unit for unit in candidates
                if battle.distance_between_units(actor, unit) == nearest]

    def landings(self, battle: Battle, actor: Unit, target: Unit) -> list[Position]:
        if target not in self.nearest_targets(battle, actor) or actor.position is None:
            return []
        cells = {cell for origin in battle.unit_cells(target)
                 for cell in battle.neighbors(origin)}
        legal = []
        for cell in sorted(cells, key=lambda position: (position.y, position.x)):
            dx, dy = cell.x - actor.position.x, cell.y - actor.position.y
            if (cell == actor.position or not (dx == 0 or dy == 0 or abs(dx) == abs(dy))
                    or not battle.can_place_unit(actor, cell, ignore=actor, mover=actor)):
                continue
            try:
                battle.find_path(actor, cell, max_distance=5, straight_only=True)
            except ActionError:
                continue
            legal.append(cell)
        return legal

    def choices(self, battle: Battle, actor: Unit) -> list[tuple[Unit, Position]]:
        return [(target, cell) for target in self.nearest_targets(battle, actor)
                for cell in self.landings(battle, actor, target)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        options = self.choices(battle, actor)
        if not options:
            return False, "最近的可见非地形单位周围没有五格内无阻直线落格。"
        if payload and payload.get("target_unit_id"):
            try:
                cell = payload_position(payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择磁力铁链的合法落格。"
            if not any(target.unit_id == payload["target_unit_id"] and cell == landing
                       for target, landing in options):
                return False, "目标不是最近单位，或直线路径被阻挡。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        options = self.choices(battle, actor)
        return {"cells": positions_to_dict(cell for _, cell in options),
                "target_unit_ids": list(dict.fromkeys(target.unit_id for target, _ in options)),
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_cell", "target_key": "target_unit_id",
                              "candidates": [{"id": target.unit_id, "name": target.name,
                                              "cells": positions_to_dict(
                                                  self.landings(battle, actor, target))}
                                             for target in self.nearest_targets(battle, actor)
                                             if self.landings(battle, actor, target)]}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "x": cell.x, "y": cell.y}
                for target, cell in self.choices(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if (target, cell) not in self.choices(battle, actor):
            return -1000.0
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if _present(enemy) and battle.unit_can_be_selected(enemy, actor=actor)[0]]
        if not enemies:
            return -1000.0
        before = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        after = min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies)
        gain = (after - before) if actor.current_hp <= actor.max_health / 2 else (before - after)
        return 12.0 + 20.0 * gain if gain > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        cell = payload_position(payload)
        if (target, cell) not in self.choices(battle, actor):
            raise ActionError("磁力铁链的目标或直线落格已失效。")
        battle.move_unit(actor, cell, via_skill=True, straight_only=True,
                         max_distance=5, tags={self.code, "displacement"})


def _resolve_wall_knock_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("scrap_collision_target_id") or ""))
    wall = battle.units.get(str(queued.payload.get("scrap_collision_wall_id") or ""))
    raw = queued.payload.get("scrap_collision_cell") or {}
    try:
        cell = Position(int(raw["x"]), int(raw["y"]))
    except (KeyError, TypeError, ValueError):
        return
    if (not _present(actor) or not _present(wall) or not _present(target)
            or cell not in battle.unit_cells(target)
            or battle.distance_between_units(wall, target) != 1):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"),
        is_skill=True, action_name="磁力敲打", tags={"skill", "scrap_magnetic_knock", "lightning"},
    ))


class MagneticKnockSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("scrap_magnetic_knock", "磁力敲打",
                         "每2本人轮一次；使范内磁铁墙背离本人前进最多五格，"
                         "碰到单位前停下并以本人当前攻造成可连锁技能伤。",
                         cooldown_turns=2, target_mode="unit")

    def walls(self, battle: Battle, actor: Unit) -> list[MagneticWall]:
        return [unit for unit in battle.all_units()
                if isinstance(unit, MagneticWall) and _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    @staticmethod
    def direction(actor: Unit, wall: MagneticWall) -> tuple[int, int]:
        dx = wall.position.x - actor.position.x
        dy = wall.position.y - actor.position.y
        return (0 if dx == 0 else dx // abs(dx),
                0 if dy == 0 else dy // abs(dy))

    def trajectory(self, battle: Battle, actor: Unit,
                   wall: MagneticWall) -> tuple[list[Position], list[Unit]]:
        if wall not in self.walls(battle, actor):
            return [], []
        dx, dy = self.direction(actor, wall)
        path: list[Position] = []
        current = wall.position
        for _ in range(5):
            cell = current.offset(dx, dy)
            if not battle.in_bounds(cell):
                break
            occupants = [unit for unit in battle.units_at(cell, ignore=wall)
                         if _present(unit)]
            if occupants:
                return path, occupants
            if not battle.can_place_unit(wall, cell, ignore=wall, mover=wall):
                break
            path.append(cell)
            current = cell
        return path, []

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        walls = self.walls(battle, actor)
        if not walls:
            return False, "当前范内没有可敲打的磁铁墙。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
            wall.unit_id for wall in walls}:
            return False, "磁力敲打只能选择当前范内的磁铁墙。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        walls = self.walls(battle, actor)
        paths = [cell for wall in walls for cell in self.trajectory(battle, actor, wall)[0]]
        return {"cells": positions_to_dict(cell for wall in walls
                                            for cell in battle.unit_cells(wall)),
                "target_unit_ids": [wall.unit_id for wall in walls],
                "secondary_cells": positions_to_dict(paths), "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [wall for wall in self.walls(battle, actor)
                if wall.unit_id == payload.get("target_unit_id")]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": wall.unit_id} for wall in self.walls(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        wall = next(iter(self.get_target_units_for_payload(battle, actor, payload)), None)
        if wall is None:
            return -1000.0
        path, collisions = self.trajectory(battle, actor, wall)
        if not collisions:
            return -1000.0
        value = sum((1 if target.player_id != actor.player_id else -1.5)
                    * min(target.current_hp, battle.damage_rule.calculate_damage(
                        actor.stat("attack"), target.stat("defense"))) * 100
                    for target in collisions)
        return value + 10 if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        wall = next(iter(self.get_target_units_for_payload(battle, actor, payload)), None)
        if wall is None:
            return
        dx, dy = self.direction(actor, wall)
        for _ in range(5):
            cell = wall.position.offset(dx, dy)
            if not battle.in_bounds(cell):
                break
            occupants = [unit for unit in battle.units_at(cell, ignore=wall)
                         if _present(unit)]
            if occupants:
                for target in occupants:
                    battle.queue_skill_effect_action(
                        actor=actor, display_name=self.name, effect_code=self.code,
                        payload={"scrap_collision_target_id": target.unit_id,
                                 "scrap_collision_wall_id": wall.unit_id,
                                 "scrap_collision_cell": cell.to_dict()},
                        target_units=[target], include_cell_units=False,
                        hostile=target.player_id != actor.player_id,
                        effect_resolver=_resolve_wall_knock_hit,
                    )
                break
            try:
                battle.move_unit(wall, cell, forced=True, max_distance=1,
                                 tags={self.code, "displacement", "skill"})
            except ActionError:
                break


class MagneticWallAttackBreak(Trait):
    def __init__(self) -> None:
        super().__init__("磁铁墙受击破坏", "本人召唤的磁铁墙受到一次普通攻击后直接破坏。")

    def on_any_basic_attack_finished(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any],
                                     damage_contexts: list[DamageContext], missed: bool) -> None:
        owner = self.owner
        if not _present(owner):
            return
        affected = {ctx.target.unit_id: ctx.target for ctx in damage_contexts
                    if isinstance(ctx.target, MagneticWall) and _present(ctx.target)
                    and ctx.target.summoner_id == owner.unit_id}
        for wall in affected.values():
            wall.current_hp = 0
            wall.alive = False
            battle.log_public_event(f"{wall.name} 在普通攻击后直接破坏。", source=actor, target=wall)
            battle.remove_unit(wall)


class MagneticWallDamageGuard(Trait):
    def __init__(self) -> None:
        super().__init__("磁铁墙庇护", "处于磁铁墙周围时，不受普攻和技能以外的伤害。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.target is not owner or not _present(owner)
                or ctx.is_skill or "attack" in ctx.tags):
            return
        if any(battle.distance_between_units(owner, wall) == 1
               for wall in battle.all_units() if isinstance(wall, MagneticWall)
               and _present(wall)):
            ctx.cancelled = True


class MagneticMoveSkill(Skill):
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_pure_movement = True

    def __init__(self) -> None:
        super().__init__("scrap_magnetic_move", "磁力移动",
                         "每实际回合免费一次；可在双方回合或连锁中瞬移到己方磁铁墙周围合法格。",
                         max_uses_per_turn=1, timing="instant", target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor) or actor.cannot_move:
            return []
        cells = {cell for wall in own_magnetic_walls(battle, actor)
                 for origin in battle.unit_cells(wall) for cell in battle.neighbors(origin)}
        return [cell for cell in sorted(cells, key=lambda position: (position.y, position.x))
                if cell != actor.position
                and battle.can_place_unit(actor, cell, ignore=actor, mover=actor)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "没有同源磁铁墙旁的合法落格。"
        if payload and payload.get("x") is not None and payload_position(payload) not in cells:
            return False, "磁力移动落格不合法。"
        return True, ""

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        return (True, "") if ok and self.destinations(battle, actor) else (
            False, reason or "没有同源磁铁墙旁的合法落格。")

    def can_react_with_payload(self, battle: Battle, actor: Unit,
                               queued_action: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        try:
            cell = payload_position(payload or {})
        except (ActionError, KeyError, TypeError, ValueError):
            return False, "磁力移动需要选择合法落格。"
        return (True, "") if cell in self.destinations(battle, actor) else (
            False, "磁力移动落格不合法。")

    def declared_reaction_landing_valid(self, battle: Battle, actor: Unit,
                                        payload: dict[str, Any]) -> bool:
        try:
            return payload_position(payload) in self.destinations(battle, actor)
        except (ActionError, KeyError, TypeError, ValueError):
            return False

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: QueuedAction) -> dict[str, Any]:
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

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id,
                 "action_code": self.code, "x": cell.x, "y": cell.y}
                for cell in self.destinations(battle, actor)]

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.destinations(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        old_distance = min((battle.distance_between_units(actor, enemy) for enemy in enemies), default=6)
        new_distance = min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=6)
        if actor.current_hp <= actor.max_health / 2:
            return (new_distance - old_distance) * 25.0 - 15.0
        return (old_distance - new_distance) * 9.0 - 15.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_reaction_score(self, context: Any) -> float:
        cell = context.destination()
        if cell is None or cell not in self.destinations(context.battle, context.actor):
            return -1000.0
        threat = context.threat(context.proxy_target())
        return (threat + self.ai_payload_value(context.battle, context.actor, context.payload)
                - (threat + 65.0 if context.destination_still_targeted(cell) else 0.0))

    def _move(self, battle: Battle, actor: Unit, payload: dict[str, Any], *, reaction: bool) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError("磁力移动落格已失效。")
        battle.move_unit(actor, cell, via_skill=True, allow_anywhere=True,
                         triggered_by_reaction=reaction,
                         tags={"scrap_magnetic_move", "teleport"})

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        self._move(battle, actor, payload, reaction=False)

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        self._move(battle, actor, payload, reaction=True)


def _resolve_scrap_aura(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("scrap_aura_target_id") or ""))
    if (not _present(actor) or not _present(target) or target.player_id == actor.player_id
            or battle.distance_between_units(actor, target) > 1):
        return
    battle.log_public_event(f"{actor.name} 的磁力余波影响 {target.name}。",
                            source=actor, target=target)
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=1,
        is_skill=True, action_name="废品收集者轮末磁力余波",
        tags={"skill", "scrap_collector_aura", "lightning"},
    ))


class ScrapCollectorEndTurnAura(Trait):
    def __init__(self) -> None:
        super().__init__("废品收集者轮末磁力余波",
                         "每个英雄回合结束时，周围敌方单位各受到一次可连锁的技能伤害，按攻1结算。")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if not _present(owner):
            return
        for target in list(battle.enemy_units(owner.player_id)):
            if not _present(target) or battle.distance_between_units(owner, target) > 1:
                continue
            battle.queue_skill_effect_action(
                actor=owner, display_name="废品收集者轮末磁力余波",
                effect_code="scrap_collector_aura",
                payload={"scrap_aura_target_id": target.unit_id},
                target_units=[target], include_cell_units=False, hostile=True,
                effect_resolver=_resolve_scrap_aura,
            )
