"""R213 船鬼。夜叉 and its independent four-legged ship."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, Skill, Stats, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AISkillCandidateContext, AISkillScoreContext, HeroAIPolicy
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.knight_mount import owned_mount, start_mount_cooldown, start_mounted
from wujiang.tactical.heroes.red_dragon import RedDragonAreaAttack


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _at_sea(battle: Battle, unit: Unit) -> bool:
    return _present(unit) and battle.unit_in_weather("大海", unit)


def _cannon_targets(battle: Battle, actor: Unit) -> list[Unit]:
    receivers = {unit.unit_id: unit for enemy in battle.enemy_units(actor.player_id)
                 if _present(enemy) and _present(unit := battle.effect_recipient(enemy))
                 and not unit.physical_immunity}
    return list(receivers.values())


class YashaAIPolicy(HeroAIPolicy):
    @staticmethod
    def _terminal_leap(battle: Battle, actor: Unit, payload: dict[str, Any]) -> bool:
        from wujiang.tactical.rooms.ai_probe import ai_probe_rollback

        if actor.cannot_attack or actor.attacks_used >= actor.attack_actions_per_turn():
            return False
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id) if _present(enemy)]
        if len(enemies) != 1:
            return False
        target = enemies[0]
        destination = Position(int(payload['x']), int(payload['y']))
        if battle.unit_distance_to_cell(target, destination) > actor.targeting_range():
            return False
        with ai_probe_rollback(battle):
            try:
                battle.perform_action(payload)
                if (actor.position != destination or battle.mounted_unit_for(actor) is not None
                        or battle.pending_chain is not None or battle.pending_damage_choice is not None):
                    return False
                battle.perform_action(dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id))
            except ActionError:
                return False
            return battle.winner == actor.player_id

    def mounted_movement_skill_payloads(self, context: AISkillCandidateContext) -> list[dict]:
        if context.code != 'fly_leap':
            return []
        return [payload for cell in context.positions(context.action.get('preview', {}).get('cells', []))
                if self._terminal_leap(context.battle, context.actor, payload := {**context.base_payload, **cell.to_dict()})]

    def priority_skill_score(self, battle: Battle, actor: Unit, code: str,
                             payload: dict) -> float | None:
        if code == 'fly_leap' and battle.mounted_unit_for(actor) is not None:
            return 1000.0 if self._terminal_leap(battle, actor, payload) else -1000.0
        return None

    @staticmethod
    def _best_ordinary_attack(context: AISkillScoreContext) -> float:
        from wujiang.tactical.rooms import ai

        battle, actor = context.battle, context.actor
        return max((candidate.score for action in battle.basic_attack_action_entries(actor) if action['available']
                    for candidate in ai.build_attack_candidates(battle, actor, action, context.profile)), default=0.0)

    def move_skill_score_bonus(self, context: AISkillScoreContext, destination: Position) -> float:
        actor = context.actor
        if (context.payload.get('skill_code') != 'fly_leap' or actor.cannot_attack
                or actor.attacks_used >= actor.attack_actions_per_turn()):
            return 0.0
        before = max(0.0, self._best_ordinary_attack(context))
        with context.probe_rollback():
            try:
                context.battle.perform_action(context.payload)
            except ActionError:
                return 0.0
            if actor.position != destination or context.battle.pending_chain is not None:
                return 0.0
            return max(0.0, self._best_ordinary_attack(context) - before) * 0.8

    def skill_score_bonus(self, battle: Battle, actor: Unit, action: dict,
                          payload: dict, score: float) -> float:
        if payload.get('skill_code') != 'pierce':
            return 0.0
        free = actor.skill_map().get('chess_synergy_pierce')
        if free is None:
            return 0.0
        equivalent = {**payload, 'skill_code': free.code}
        paid = actor.get_skill('pierce')
        if (free.can_use(battle, actor, equivalent)[0]
                and free.mana_cost_for_payload(battle, actor, equivalent)
                < paid.mana_cost_for_payload(battle, actor, payload)):
            return -1e-6
        return 0.0


class YashaShipAreaAttack(RedDragonAreaAttack):
    """One clicked corner maps to the ship's live 2x2 or sea 3x3 attack."""

    def __init__(self) -> None:
        super().__init__()
        self.name = "四脚巨船炮击"
        self.description = "选2×2区域普攻；在大海中改选3×3区域，半破魔。"

    @staticmethod
    def _square(battle: Battle, anchor: Position, size: int, origins: list[Position],
                attack_range: float, *, exclude_body: bool) -> list[Position]:
        left, top = anchor.x, anchor.y
        right, bottom = left + size - 1, top + size - 1
        if not (0 <= left <= right < battle.width and 0 <= top <= bottom < battle.height):
            return []
        if exclude_body and any(left <= cell.x <= right and top <= cell.y <= bottom for cell in origins):
            return []
        if not any(max(left - cell.x, cell.x - right, top - cell.y, cell.y - bottom, 0) <= attack_range
                   for cell in origins):
            return []
        return [Position(x, y) for y in range(top, bottom + 1) for x in range(left, right + 1)]

    def patterns(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position]]]:
        if actor.position is None:
            return []
        size = 3 if _at_sea(battle, actor) else 2
        origins = battle.unit_cells_at(actor, actor.position)
        excludes_own_body = battle.unit_has_board_presence(actor)
        attack_range = actor.targeting_range()
        patterns: list[tuple[Position, list[Position]]] = []
        for y in range(battle.height - size + 1):
            for x in range(battle.width - size + 1):
                anchor = Position(x, y)
                square = self._square(battle, anchor, size, origins, attack_range, exclude_body=excludes_own_body)
                if square:
                    patterns.append((anchor, square))
        return patterns

    def area(self, battle: Battle, actor: Unit, payload: dict[str, Any] | None) -> list[Position]:
        data = payload or {}
        if data.get("queued_resolution") or actor.position is None:
            return super().area(battle, actor, data)
        anchors = battle.payload_positions(data, "cells")
        if len(anchors) != 1:
            return super().area(battle, actor, data)
        size = 3 if _at_sea(battle, actor) else 2
        square = self._square(battle, anchors[0], size, battle.unit_cells_at(actor, actor.position),
                              actor.targeting_range(), exclude_body=battle.unit_has_board_presence(actor))
        if not square:
            raise ActionError("所选2×2普攻区域不在范内。")
        return square

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        result = super().basic_attack_payload_metadata(battle, actor, payload)
        result.pop("single_hit_per_recipient", None)
        if result and _at_sea(battle, actor):
            result["half_ignore_shield"] = True
        return result

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        covered = {cell for _, square in patterns for cell in square}
        anchors = positions_to_dict([anchor for anchor, _ in patterns])
        return {
            'cells': anchors,
            'target_unit_ids': [enemy.unit_id for enemy in battle.enemy_units(actor.player_id)
                                if _present(enemy) and not covered.isdisjoint(battle.unit_cells(enemy))],
            'secondary_cells': [], 'requires_target': True,
            'pattern_destinations': [{'pattern': [dict(anchor)], 'destination_cells': positions_to_dict(square)}
                                     for anchor, (_, square) in zip(anchors, patterns, strict=True)],
            'selection': {'mode': 'pattern_cells', 'ordered': False, 'required_cells': 1,
                          'patterns': [[dict(anchor)] for anchor in anchors]},
        }

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        if actor.position is None:
            return None
        best = self.best_cannon(battle, actor, actor.position, _cannon_targets(battle, actor))
        return ({"type": "attack", "unit_id": actor.unit_id,
                 "cells": [best[1].to_dict()]} if best is not None else None)

    @classmethod
    def best_cannon(cls, battle: Battle, actor: Unit, position: Position,
                    enemies: list[Unit]) -> tuple[float, Position] | None:
        """Estimate an actual hostile area from this ship footprint."""
        origins = battle.unit_cells_at(actor, position)
        at_sea = any(battle.cell_has_weather("大海", cell) for cell in origins)
        size = 3 if at_sea else 2
        attack_range = actor.targeting_range()
        power = actor.stat("attack") + int(at_sea)
        scores: dict[Position, float] = defaultdict(float)
        for enemy in enemies:
            covered: dict[Position, int] = defaultdict(int)
            for cell in battle.unit_cells(enemy):
                for y in range(cell.y - size + 1, cell.y + 1):
                    for x in range(cell.x - size + 1, cell.x + 1):
                        covered[Position(x, y)] += 1
            defense = enemy.stat("defense")
            shielded = enemy.total_shields() > 0
            for anchor, hits in covered.items():
                if not cls._square(battle, anchor, size, origins, attack_range, exclude_body=True):
                    continue
                if shielded and not at_sea or enemy.dodge_charges > 0:
                    scores[anchor] += 8.0
                    continue
                damage = battle.damage_rule.calculate_damage(power + hits - 1 - int(shielded), defense)
                scores[anchor] += (min(enemy.current_hp, damage) * 90.0
                                   + (70.0 if damage >= enemy.current_hp else 0.0)
                                   + (8.0 if shielded else 0.0))
        return max(((value, anchor) for anchor, value in scores.items() if value > 0),
                   default=None, key=lambda pair: (pair[0], -pair[1].y, -pair[1].x))


class YashaShipAIPolicy(HeroAIPolicy):
    def normal_move_shortlist(self, battle: Battle, actor: Unit, cells: list[Position]):
        from wujiang.tactical.rooms.ai_move_candidates import normal_move_details

        targets = [battle.unit_cells(enemy) for enemy in _cannon_targets(battle, actor)
                   if not enemy.is_stealthed()]
        by_size = {}
        for size in (2, 3):
            coverage: dict[Position, int] = defaultdict(int)
            for body in targets:
                anchors = {Position(x, y) for cell in body
                           for x in range(max(0, cell.x - size + 1), min(cell.x + 1, battle.width - size + 1))
                           for y in range(max(0, cell.y - size + 1), min(cell.y + 1, battle.height - size + 1))}
                for anchor in anchors:
                    coverage[anchor] += 1
            by_size[size] = sorted(coverage.items(), key=lambda row: (-row[1], row[0].y, row[0].x))

        reach = actor.targeting_range()
        attack_values = {}
        for cell in cells:
            body = battle.unit_cells_at(actor, cell)
            size = 3 if any(battle.cell_has_weather("大海", part) for part in body) else 2
            attack_values[cell] = next((coverage for anchor, coverage in by_size[size]
                                        if YashaShipAreaAttack._square(
                                            battle, anchor, size, body, reach, exclude_body=True)), 0)
        return normal_move_details(battle, actor, cells, attack_values)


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
        if (cell.x, cell.y) in battle.blocked_cells or (cell.x, cell.y) in battle.special_terrain_cells:
            return [cell]
        unit = next((candidate for candidate in battle.effect_units_at_cells([cell], ignore=actor)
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
        candidates.update(Position(x, y) for x, y in battle.blocked_cells | battle.special_terrain_cells)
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
                                    and battle.unit_can_be_selected(unit, actor=actor)[0]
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
        enemies = _cannon_targets(battle, actor)
        if not enemies:
            return -5.0
        before = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        after = min(min(body.distance_to(target)
                        for body in battle.unit_cells_at(actor, route[-1])
                        for target in battle.unit_cells(enemy)) for enemy in enemies)
        initial_shot = YashaShipAreaAttack.best_cannon(battle, actor, actor.position, enemies)
        destination_shot = YashaShipAreaAttack.best_cannon(battle, actor, route[-1], enemies)
        approach = (before - after) * 5.0
        if initial_shot is not None:
            improvement = (destination_shot[0] if destination_shot is not None else 0.0) - initial_shot[0]
            return min(approach, 0.0) + improvement * 0.55 - 5.0
        return approach - 5.0 + (24.0 + destination_shot[0] * 0.55 if destination_shot is not None else 0.0)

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


class YashaShipMountTrait(Trait):
    def __init__(self) -> None:
        super().__init__("可乘骑", "乘骑时由四脚巨船承受伤害和技能效果，夜叉仍可替船连锁。")

    def on_owner_removed(self, battle: Battle) -> None:
        start_mount_cooldown(battle, self.owner, "四脚巨船重召冷却")


class YashaFourLegShip(AbstractHero):
    ai_policy = YashaShipAIPolicy()
    hero_code = "yasha_four_leg_ship"
    hero_name = "四脚巨船"
    role = "坐骑"
    attribute = ""
    race = ""
    level = 1
    base_stats = Stats(attack=4, defense=5, speed=3, attack_range=4, mana=0)
    stat_minimums = {"mana": 0.0}
    footprint_width = 2
    footprint_height = 2
    raw_skill_text = "四脚巨船突进"
    raw_trait_text = "2×2；可乘骑；2×2区域普攻；敌伤后下轮修复；大海中速+3、3×3半破魔。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.is_mount = True

    def build_skills(self) -> list[Skill]:
        return [YashaShipRushSkill()]

    def build_traits(self) -> list[Trait]:
        return [YashaShipAreaAttack(), YashaShipSeaTrait(), YashaShipRecovery(), YashaShipMountTrait()]


def _new_yasha_ship(rider: Unit) -> YashaFourLegShip:
    ship = YashaFourLegShip(rider.player_id)
    ship.summoner_id = rider.unit_id
    ship.mount_owner_id = rider.unit_id
    return ship


class YashaMountedStartTrait(Trait):
    def __init__(self) -> None:
        super().__init__("骑士开场坐骑", "出场时已召唤出自己的四脚巨船，并已乘骑。船体占2×2格。")

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is not None:
            start_mounted(battle, self.owner, YashaFourLegShip(self.owner.player_id))


class YashaFourLegShipSkill(Skill):
    """Rebuild the rider's mount on a legal footprint that includes the rider."""
    public_summon_type = YashaFourLegShip

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("yasha_four_leg_ship", "四脚巨船",
                         "开场已召唤并乘骑四脚巨船。船被破坏后隔一本人回合，"
                         "可选覆盖自己脚下的合法2×2区域重召并乘骑。", target_mode="cell")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if self.resummon_block_reason(battle, actor):
            return []
        with isolated_ids():
            probe = _new_yasha_ship(actor)
        if not battle.unit_entry_allowed(probe)[0]:
            return []
        anchors = [actor.position.offset(-dx, -dy) for dx, dy in probe.footprint_offsets]
        return [anchor for anchor in anchors if battle.can_place_unit(probe, anchor, summoning=True)]

    def resummon_block_reason(self, battle: Battle, actor: Unit) -> str:
        if owned_mount(battle, actor, YashaFourLegShip.hero_code) is not None:
            return "自己的四脚巨船仍在场。"
        if actor.has_status("四脚巨船重召冷却"):
            return "四脚巨船仍在重召冷却中。"
        if not battle.unit_has_board_presence(actor) or battle.mounted_unit_for(actor) is not None:
            return "夜叉须在场且未乘骑才能重召四脚巨船。"
        return ""

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        if reason := self.resummon_block_reason(battle, actor):
            return False, reason
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        available = self.cells(battle, actor)
        if not available:
            return False, "当前没有四脚巨船合法落格。"
        if payload and ("x" in payload or "y" in payload):
            selected = self.get_target_cells_for_payload(battle, actor, payload)
            if not selected or selected[0] not in available:
                return False, "四脚巨船落格不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.cells(battle, actor)), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        try:
            return [Position(int(payload["x"]), int(payload["y"]))]
        except (KeyError, TypeError, ValueError):
            return []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "x": cell.x, "y": cell.y} for cell in self.cells(battle, actor)]
        return sorted(payloads, key=lambda payload: self.ai_payload_value(battle, actor, payload),
                      reverse=True)[:12]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        selected = self.get_target_cells_for_payload(battle, actor, payload)
        if not selected or selected[0] not in self.cells(battle, actor):
            battle.log_public_event(f"{actor.name} 的四脚巨船重召条件已失效。", source=actor)
            return
        ship = _new_yasha_ship(actor)
        battle.summon_unit(ship, selected[0], summoner=actor)
        battle.set_mounted_state(actor, ship)
        battle.log_public_event(f"{actor.name} 重召并乘骑四脚巨船。", source=actor, target=ship)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        if not cells or self.resummon_block_reason(battle, actor):
            return -1000.0
        with isolated_ids():
            ship = _new_yasha_ship(actor)
        landing = cells[0]
        body = battle.unit_cells_at(ship, landing)
        if actor.position not in body or not battle.can_place_unit(ship, landing):
            return -1000.0
        targets = _cannon_targets(battle, ship)
        enemies = targets or [enemy for enemy in battle.enemy_units(actor.player_id) if _present(enemy)]
        if not enemies:
            return -1000.0
        near = min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies for cell in body)
        opportunity = YashaShipAreaAttack.best_cannon(battle, ship, landing, targets)
        return 54.0 - 7.0 * near + (0.6 * opportunity[0] if opportunity is not None else 0.0)
