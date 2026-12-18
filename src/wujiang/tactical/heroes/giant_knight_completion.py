"""R236 giant knight's source-specific area attacks, horse and retribution."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, Skill, Stats, StatusEffect,
    direct_scoring,
    Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, pattern_signature,
    positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.foundation import LargePierceSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS
from wujiang.tactical.heroes.mechanics.terrain_helpers import _destroy_terrain_in_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit and unit.alive and not unit.banished and unit.position is not None)


def _line_patterns(battle: Battle, actor: Unit, length: int) -> list[list[Position]]:
    if actor.position is None:
        return []
    body = set(battle.unit_cells(actor))
    starts = battle.cells_within_distance(actor, actor.targeting_range())
    seen: set[tuple[tuple[int, int], ...]] = set()
    patterns = []
    for start in starts:
        if start in body:
            continue
        for dx, dy in ALL_DIRECTIONS:
            cells = [cell for step in range(length)
                     if battle.in_bounds(cell := start.offset(dx * step, dy * step))
                     and cell not in body]
            if not cells or cells[0] != start:
                continue
            key = pattern_signature(cells)
            if key not in seen:
                seen.add(key)
                patterns.append(cells)
    return patterns


def _slash_patterns(battle: Battle, actor: Unit) -> list[list[Position]]:
    if actor.position is None:
        return []
    body = set(battle.unit_cells(actor))
    patterns = []
    seen: set[tuple[tuple[int, int], ...]] = set()
    for start in battle.cells_within_distance(actor, actor.targeting_range()):
        if start in body:
            continue
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for side in (-1, 1):
                cross_x, cross_y = -dy * side, dx * side
                cells = [cell for step in range(5) for lane in range(2)
                         if battle.in_bounds(cell := start.offset(
                             dx * step + cross_x * lane, dy * step + cross_y * lane))
                         and cell not in body]
                if start not in cells:
                    continue
                key = pattern_signature(cells)
                if key not in seen:
                    seen.add(key)
                    patterns.append(cells)
    return patterns


def _damage_score(battle: Battle, actor: Unit, cells: list[Position],
                  *, terrain: bool = False) -> float:
    score = -12.0
    enemy_impact = 0.0
    for target in battle.effect_units_at_cells(cells, ignore=actor):
        if target.player_id != actor.player_id and not battle.unit_can_be_selected(target, actor=actor)[0]:
            continue
        if target.magic_immunity and not terrain:
            continue
        impact = (18.0 if target.total_shields() else
                  85.0 * min(target.current_hp, max(0.0, battle.damage_rule.calculate_damage(
                      actor.stat("attack"), target.stat("defense")))))
        if target.player_id == actor.player_id:
            score -= impact * 1.4
        else:
            enemy_impact += impact
            score += impact
    if terrain:
        selected = set(cells)
        terrain_units = sum(1 for unit in battle.units_at_cells(cells)
                            if getattr(unit, "is_terrain", False))
        terrain_fields = sum(1 for field in battle.field_effects
                             if getattr(field, "is_terrain", False)
                             and not selected.isdisjoint(field.affected_cells(battle)))
        score += 30.0 * (terrain_units + terrain_fields)
    return score if enemy_impact > 0 or (terrain and score > 0) else -1000.0


class GiantFourCellAttack(Trait):
    def __init__(self) -> None:
        super().__init__("四格攻击", "在本人范内选起格，再向一方向直线延伸最多四格普通攻击敌方单位。")

    def _area(self, battle: Battle, actor: Unit,
              payload: dict[str, Any] | None) -> list[Position]:
        data = payload or {}
        if data.get("queued_resolution"):
            declared = battle.payload_positions(data, "attack_cells")
            if declared:
                return declared
        if data.get("reaction_attack") and not data.get("cells"):
            target = battle.units.get(str(data.get("target_unit_id") or ""))
            if target is not None:
                for cells in _line_patterns(battle, actor, 4):
                    if set(cells).intersection(battle.unit_cells(target)):
                        return cells
        return match_payload_pattern(data, _line_patterns(battle, actor, 4))

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return self._area(battle, actor, payload)

    def validate_declaration(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> None:
        self._area(battle, actor, payload)

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not payload or not (payload.get("cells") or payload.get("queued_resolution")
                               or payload.get("reaction_attack")):
            return {}
        return {"attack_cells": positions_to_dict(self._area(battle, actor, payload)),
                "area_attack": True, "single_hit_per_recipient": True}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any]:
        patterns = _line_patterns(battle, actor, 4)
        result = pattern_selection_preview(patterns)
        result.update({"target_unit_ids": sorted({unit.unit_id for cells in patterns
                     for unit in battle.effect_units_at_cells(cells)
                     if unit.player_id != actor.player_id
                     and battle.unit_can_be_selected(unit, actor=actor)[0]}),
                     "secondary_cells": [], "requires_target": True})
        return result

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        best = max(_line_patterns(battle, actor, 4),
                   key=lambda cells: _damage_score(battle, actor, cells), default=None)
        if best is None or _damage_score(battle, actor, best) <= 0:
            return None
        return {"type": "attack", "unit_id": actor.unit_id,
                "cells": positions_to_dict(best)}


class SuperLargePierceSkill(LargePierceSkill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__(line_length=5, code="super_large_pierce", name="穿刺（超大）")

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "cells": positions_to_dict(cells)}
                for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            return _damage_score(battle, actor, self.chosen_cells(battle, actor, payload))
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class GiantAreaSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self, code: str, name: str, description: str, *,
                 cooldown_turns: int | None = None,
                 max_uses_per_turn: int | None = None) -> None:
        super().__init__(code, name, description, cooldown_turns=cooldown_turns,
                         max_uses_per_turn=max_uses_per_turn, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return (_slash_patterns(battle, actor) if self.code == "mountain_collapse_slash"
                else _line_patterns(battle, actor, 4))

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return (battle.payload_positions(payload, "declared_giant_area_cells")
                or match_payload_pattern(payload, self.patterns(battle, actor)))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "当前没有合法选区。"
        if payload and "cells" in payload:
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError, KeyError):
                return False, "请选择合法的技能区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.chosen_cells(battle, actor, payload)
        return {"declared_giant_area_cells": positions_to_dict(cells),
                "declared_giant_area_targets": [unit.unit_id for unit in
                    battle.effect_units_at_cells(cells, ignore=actor)]}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        ids = payload.get("declared_giant_area_targets")
        if isinstance(ids, list):
            return [unit for unit_id in ids if _present(unit := battle.units.get(str(unit_id)))]
        return list(battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError, KeyError):
            return -1000.0
        return _damage_score(battle, actor, cells, terrain=self.code == "mountain_axe")

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        selected = set(cells)
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if not _present(target) or not selected.intersection(battle.unit_cells(target)):
                continue
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("attack"),
                is_skill=True, action_name=self.name,
                ignore_magic_immunity=self.code == "mountain_axe",
                area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))
        if self.code == "mountain_axe":
            _destroy_terrain_in_cells(battle, actor, cells, self.name)


class MountainCollapseSlash(GiantAreaSkill):
    def __init__(self) -> None:
        super().__init__("mountain_collapse_slash", "山崩地裂斩",
                         "每2本人轮一次；在本人范内选起格，向一方向延伸可裁边的2×5区域，以当前攻伤害区域内单位。",
                         cooldown_turns=2)


class MountainAxe(GiantAreaSkill):
    def __init__(self) -> None:
        super().__init__("mountain_axe", "劈山斧",
                         "每本人轮一次；范内起格直线延伸最多四格，以当前攻伤单位、破坏地形且无视魔免。",
                         max_uses_per_turn=1)


class GiantHorseCooldown(StatusEffect):
    def __init__(self, duration: int) -> None:
        super().__init__("岩石巨马召回冷却", "坐骑被毁后隔一本人回合才能再次召唤。",
                         duration=duration, tick_scope="owner_turn_end")


class GiantHorseRideTrait(Trait):
    def __init__(self) -> None:
        super().__init__("岩石巨马可乘骑", "骑士可后续移动至巨马身上骑乘。")

    def can_be_mounted_by(self, battle: Battle, mount: Unit, rider: Unit) -> bool:
        return (mount is self.owner and _present(mount) and _present(rider)
                and rider.unit_id == mount.mount_owner_id)

    def on_owner_removed(self, battle: Battle) -> None:
        horse = self.owner
        if horse is None:
            return
        rider = battle.units.get(str(horse.mount_owner_id or ""))
        if not _present(rider):
            return
        duration = 2 if battle.unit_belongs_to_current_turn(rider) else 1
        rider.add_status(GiantHorseCooldown(duration))


class GiantRockHorse(AbstractHero):
    hero_code = "giant_rock_horse_summon"
    hero_name = "岩石巨马"
    role = "坐骑"
    attribute = "土"
    race = "石人"
    level = 1
    base_stats = Stats(attack=0, defense=7, speed=4, attack_range=1, mana=0)
    stat_minimums = {"attack": 0.0}
    footprint_width = 2
    footprint_height = 3
    raw_skill_text = ""
    raw_trait_text = "占2×3；飞行；1血；可乘骑；受伤后可能返伤"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.has_flying = True
        self.is_mount = True
        self.max_health = self.current_hp = 1

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [GiantHorseRideTrait(), GiantRetributionTrait()]


class GiantRockHorseSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("giant_rock_horse", "岩石巨马",
                         "骑士开场已召唤并乘骑2×3巨马；马被毁后隔一本人轮可再次在身体周围召唤可行动1血飞行坐骑。",
                         max_uses_per_turn=1, target_mode="cell")

    def on_enter_battle(self, battle: Battle) -> None:
        actor = self.owner
        if not _present(actor) or actor.role != "骑士":
            return
        if any(unit.hero_code == GiantRockHorse.hero_code and unit.summoner_id == actor.unit_id
               for unit in battle.all_units() if _present(unit)):
            return
        horse = GiantRockHorse(actor.player_id)
        horse.summoner_id = actor.unit_id
        horse.mount_owner_id = actor.unit_id
        horse.can_act_on_entry_turn = True
        horse.turn_ready = True
        battle.add_unit(horse, actor.position)
        battle.set_mounted_state(actor, horse)

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        horse = GiantRockHorse(actor.player_id)
        result = []
        body = battle.unit_cells(actor)
        for y in range(battle.height - 2):
            for x in range(battle.width - 1):
                anchor = Position(x, y)
                cells = battle.unit_cells_at(horse, anchor)
                if (any(cell.distance_to(own) == 1 for cell in cells for own in body)
                        and battle.can_place_unit(horse, anchor)):
                    result.append(anchor)
        return result

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.has_status("岩石巨马召回冷却"):
            return False, "巨马仍在召回冷却中。"
        if any(unit.hero_code == GiantRockHorse.hero_code and unit.summoner_id == actor.unit_id
               for unit in battle.all_units() if _present(unit)):
            return False, "自己的岩石巨马仍在场。"
        choices = self.destinations(battle, actor)
        if not choices:
            return False, "骑士周围没有可容纳2×3巨马的落格。"
        if payload and "x" in payload:
            try:
                if Position(int(payload["x"]), int(payload["y"])) not in choices:
                    return False, "请选择合法的巨马落格。"
            except (KeyError, TypeError, ValueError):
                return False, "请选择合法的巨马落格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.destinations(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        distance = min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=7)
        return 58.0 - min(7, distance) * 4.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destination = Position(int(payload["x"]), int(payload["y"]))
        if destination not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的巨马落格已失效。", source=actor)
            return
        horse = GiantRockHorse(actor.player_id)
        horse.mount_owner_id = actor.unit_id
        battle.summon_unit(horse, destination, summoner=actor)


class GiantRetributionTrait(Trait):
    def __init__(self) -> None:
        super().__init__("巨骑士返伤", "本人或所乘巨马实际受普攻/技能伤后公开掷硬币；正面以原威力返伤来源并重置本将已用大招。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        target = self.owner
        source = ctx.source
        if (target is None or ctx.target is not target or ctx.cancelled or ctx.actual_damage <= 0
                or source is None or not _present(source) or source is target
                or "giant_retribution" in ctx.tags or not (ctx.is_skill or "attack" in ctx.tags)):
            return
        knight = (battle.units.get(str(target.mount_owner_id or ""))
                  if target.is_summon else target)
        if knight is None or not knight.alive:
            return
        power = ctx.attack_power if ctx.attack_power > 0 else float(ctx.raw_damage or 0)
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            if power > 0:
                reflected = DamageContext(
                    source=target, target=source, attack_power=power,
                    is_skill=True, action_name="巨骑士返伤",
                    tags={"skill", "giant_retribution"},
                )
                if direct_scoring():
                    from wujiang.tactical.direct_expectation import damage_chance

                    damage_chance(reflected, 0.5)
                else:
                    reflected.raw_damage = max(0.0, battle.damage_rule.calculate_damage(
                        power, source.stat("defense"))) / 2
                battle.resolve_damage(reflected)
            return
        success = battle.roll_chance(0.5, action_name="巨骑士返伤硬币",
                                     beneficiary_player_id=target.player_id)
        battle.log_public_event(f"{target.name} 的返伤硬币：{'正面' if success else '反面'}。",
                                source=target, target=source)
        if not success:
            return
        for skill in knight.skills:
            if skill.is_ultimate and (skill.uses_this_battle or skill.cooldown_remaining):
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0
        if power > 0:
            battle.resolve_damage(DamageContext(
                source=target, target=source, attack_power=power,
                is_skill=True, action_name="巨骑士返伤",
                tags={"skill", "giant_retribution"},
            ))
