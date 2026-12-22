"""R141 Blue Bird: six decoys, a local thorn weather, and feather pull."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, QueuedAction,
    Skill, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.area_helpers import (
    area_patterns_preview, combined_remote_rectangle_patterns,
)
from wujiang.tactical.heroes.mechanics.clone_split import SplitSkill
from wujiang.tactical.heroes.mechanics.declared_area import DeclaredAreaSkillMixin


def _present(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


class BirdSixClonesSkill(SplitSkill):
    clone_count = 6
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "bird_six_clones"
        self.name = "分身*6"
        self.description = "按普通分身规则花1.5魔，每本人轮一次；选择六个合法落格制造六具分身并进行真假换位判定。"

    def ai_clone_placement_enemies(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        enemies = self.ai_clone_placement_enemies(battle, actor)
        if not enemies:
            return []
        probe = self._clone_probe(actor)
        ordered = sorted(self.legal_destinations(battle, actor),
                         key=lambda cell: min(battle.unit_distance_to_cell(enemy, cell)
                                              for enemy in enemies))
        selected: list[Position] = []
        occupied: set[tuple[int, int]] = set()
        for cell in ordered:
            footprint = {(part.x, part.y) for part in battle.unit_cells_at(probe, cell)}
            if occupied & footprint:
                continue
            selected.append(cell)
            occupied.update(footprint)
            if len(selected) == self.clone_count:
                break
        if len(selected) != self.clone_count:
            return []
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "cells": positions_to_dict(selected)}]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_destinations(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        enemies = self.ai_clone_placement_enemies(battle, actor)
        if not enemies:
            return -1000.0
        best = min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies for cell in cells)
        return 34.0 + max(0.0, 4.0 - best) * 5.0 - (15.0 if actor.current_mana <= 1.5 else 0.0)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_empty_payload_filter_reason(self, context: Any, patterns: list) -> str | None:
        return "fewer_than_six_nonoverlapping_clone_cells" if not self.ai_payload_candidates(
            context.battle, context.actor, context.action) else None


class ThornWeatherEffect(BattleFieldEffect):
    weather_name = "荆棘"

    def __init__(self, source_unit_id: str, cells: list[Position]) -> None:
        super().__init__("青鸟荆棘", "局部荆棘：青鸟速+3；其他单位速-2到1，自己进攻轮开始时受威力3的破魔天气伤。")
        self.source_unit_id = source_unit_id
        self.cells = tuple(cells)

    def source(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.source_unit_id)
        return unit if unit is not None and unit.alive else None

    def affected_cells(self, battle: Battle) -> list[Position]:
        source = self.source(battle)
        return list(self.cells) if source is not None and not source.banished else []

    def modify_unit_stat(self, battle: Battle, unit: Unit, stat_name: str, value: float) -> float:
        if (stat_name != "speed" or not _present(unit) or not self.affected_cells(battle)
                or not battle.weather_effect_applies(self, unit)):
            return value
        from wujiang.tactical.heroes.mechanics.weather_benefit import accepts_favorable_weather
        return (value + 3 if unit.name == "青鸟" or accepts_favorable_weather(battle, unit, self.weather_name)
                else max(1.0, value - 2.0))

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        from wujiang.tactical.heroes.mechanics.weather_benefit import ignores_adverse_weather

        source = self.source(battle)
        if source is None or source.banished or active_unit is None:
            return
        for target in battle.turn_bundle_units(active_unit, include_banished=False):
            if (not _present(target) or target.name == "青鸟"
                    or ignores_adverse_weather(battle, target, self.weather_name)
                    or not battle.weather_effect_applies(self, target)
                    or getattr(target, "_thorn_weather_turn", None) == battle.turn_number):
                continue
            target._thorn_weather_turn = battle.turn_number
            battle.queue_skill_effect_action(
                actor=source, display_name="荆棘天气", effect_code="blue_bird_thorn",
                effect_resolver=_resolve_thorn_weather, target_units=[target],
                include_cell_units=False, hostile=target.player_id != source.player_id,
                payload={"after_death_effect": True, "ignore_shield": True,
                         "from_field_effect": True, "source_weather_cells": positions_to_dict(self.cells)},
            )

    def board_marker(self, battle: Battle) -> str:
        return "荆"


def _resolve_thorn_weather(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    original_cells = {(cell["x"], cell["y"])
                      for cell in queued.payload.get("source_weather_cells", [])}
    active_weather = next((effect for effect in battle.field_effects
                           if isinstance(effect, ThornWeatherEffect)
                           and effect.source_unit_id == actor.unit_id
                           and {(cell.x, cell.y) for cell in effect.cells} == original_cells
                           and effect.affected_cells(battle)), None)
    if active_weather is None:
        return
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if (target is not None and _present(target) and target.name != "青鸟"
                and battle.weather_effect_applies(active_weather, target)):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=3, is_skill=False,
                ignore_shield=True, from_field_effect=True, action_name="荆棘天气",
                tags={"weather", "thorn"},
            ))


class ThornWeatherAnchorTrait(Trait):
    def __init__(self) -> None:
        super().__init__("青鸟荆棘锚", "本体真正离场后移除其荆棘天气区域。")

    def on_owner_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        for effect in list(battle.field_effects):
            if isinstance(effect, ThornWeatherEffect) and effect.source_unit_id == owner.unit_id:
                battle.remove_field_effect(effect)


class ThornCannonSkill(DeclaredAreaSkillMixin, Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("thorn_cannon", "荆棘炮",
                         "2本人轮一次；在范内选可旋转3×6区域，按当前攻造成技能伤，并建立局部荆棘天气。",
                         cooldown_turns=2, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return combined_remote_rectangle_patterns(battle, actor, [(3, 6), (6, 3)])

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)

    def directly_damages_on_use(self) -> bool:
        return True

    def _value(self, battle: Battle, actor: Unit, cells: list[Position]) -> float:
        score = -18.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if not _present(target):
                continue
            ally = target.player_id == actor.player_id
            if not target.magic_immunity:
                power = actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
                damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                    power, target.stat("defense"))) if not target.total_shields() else 0.0
                score += damage * (-145.0 if ally else 115.0)
            weather = (11.0 if target.name == "青鸟" else 28.0)
            score += weather if (target.name == "青鸟") == ally else -weather
        return score

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            return self._value(battle, actor, self.chosen_cells(battle, actor, payload))
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = []
        for cells in self.patterns(battle, actor):
            score = self._value(battle, actor, cells)
            if score > 0:
                ranked.append((score, {"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": self.code, "cells": positions_to_dict(cells)}))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [payload for _, payload in ranked[:20]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_empty_payload_filter_reason(self, context: Any, patterns: list) -> str | None:
        offered = self.patterns(context.battle, context.actor)
        if not offered:
            return "no_legal_thorn_area"
        return "all_legal_thorn_areas_nonpositive" if all(
            self._value(context.battle, context.actor, cells) <= 0 for cells in offered) else None

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        power = float(payload.get("declared_source_attack", actor.stat("attack")))
        for target in list(battle.effect_units_at_cells(cells, ignore=actor)):
            if _present(target):
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=power, is_skill=True,
                    action_name=self.name, area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                    tags={"skill", self.code},
                ))
        if actor.alive and not actor.banished:
            battle.add_field_effect(ThornWeatherEffect(actor.unit_id, cells), source=actor)
            battle.log_public_event(f"{actor.name} 的荆棘炮留下荆棘天气。", source=actor)


class FeatherChainSkill(Skill):
    pulls_mount = True
    target_cells_are_geometry_only = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("feather_chain", "羽毛锁链",
                         "2本人轮一次；范内无伤破魔，命中后使目标尽量直线移动到青鸟周围。",
                         cooldown_turns=2, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if unit is not actor and _present(unit)
                and battle.mounted_unit_for(unit) is None
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def target(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        unit_id = str(payload.get("target_unit_id") or "")
        target = battle.units.get(unit_id)
        if target is not None:
            target = battle.mount_or_self(target)
        if target not in self.targets(battle, actor):
            raise ActionError("羽毛锁链目标不合法。")
        return target

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload is not None:
            try:
                self.target(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        elif not self.targets(battle, actor):
            return False, "范内没有合法目标。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for target in targets for cell in battle.unit_cells(target)),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.target(battle, actor, payload)]

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return battle.unit_cells(self.target(battle, actor, payload))

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def _destination(self, battle: Battle, actor: Unit, target: Unit) -> Position | None:
        if actor.position is None or target.position is None:
            return None
        if battle.distance_between_units(actor, target) <= 1:
            return None
        dx = (actor.position.x > target.position.x) - (actor.position.x < target.position.x)
        dy = (actor.position.y > target.position.y) - (actor.position.y < target.position.y)
        last_reachable = None
        for steps in range(1, battle.distance_between_units(actor, target)):
            cell = target.position.offset(dx * steps, dy * steps)
            if not battle.in_bounds(cell) or not battle.can_place_unit(target, cell, mover=target):
                break
            last_reachable = cell
        return last_reachable

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)
                if self.ai_payload_value(battle, actor, {"target_unit_id": target.unit_id}) > 0]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target = self.target(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        cell = self._destination(battle, actor, target)
        if cell is None:
            return -1000.0
        in_thorns = any(battle.cell_has_weather("荆棘", part)
                        for part in battle.unit_cells_at(target, cell))
        before_thorns = battle.unit_in_weather("荆棘", target)
        change = 40.0 if in_thorns and not before_thorns else 0.0
        if target.player_id == actor.player_id:
            return -change - 15.0
        # Pulling an enemy next to a ranged archer grants the enemy a likely attack.
        # Thorn damage can justify that exposure; an otherwise empty pull cannot.
        exposure = 12.0 + min(12.0, target.stat("attack") * 2.0)
        return change + 10.0 - exposure

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target = self.target(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{actor.name} 的羽毛锁链未命中仍在原声明范围内的目标。", source=actor)
            return
        check = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                       is_hostile=target.player_id != actor.player_id,
                                       ignore_shield=True, tags={"skill", self.code})
        if check.cancelled:
            battle.log_public_event(check.reason, source=actor, target=target)
            return
        landing = self._destination(battle, actor, target)
        if landing is None:
            return
        try:
            battle.move_unit(target, landing, via_skill=True, forced=True,
                             straight_only=True, max_distance=battle.distance_between_units(target, actor),
                             tags={"feather_chain", f"source:{actor.unit_id}"})
        except ActionError:
            return
        battle.log_public_event(f"{target.name} 被 {actor.name} 的羽毛锁链拉到周围。",
                                source=actor, target=target)
