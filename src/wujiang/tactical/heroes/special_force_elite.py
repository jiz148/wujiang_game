"""R316 Elite Zero owns magnetic movement, electromagnetic dust, and quantization."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS, square_around_cells
from wujiang.tactical.heroes.special_force_energy import energy_of, spend_energy


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _nearby_fifteen(battle: Battle, actor: Unit) -> list[Unit]:
    if actor.position is None:
        return []
    cells = set(square_around_cells(battle, set(battle.unit_cells(actor)), 7))
    cells.update(battle.unit_cells(actor))
    return [unit for unit in battle.all_units() if _present(unit) and unit is not actor
            and any(cell in cells for cell in battle.unit_cells(unit))]


class MagneticMoveSkill(Skill):
    """Select a straight approach to the first allied unit or terrain anchor."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_pure_movement = True
    is_displacement_skill = True
    moves_owner_on_use = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("magnetic_move", "磁力移动",
                         "耗1新能源；选一条直线，向首个友军或地形锚移动到其周围；遇其他单位或地形即停。",
                         target_mode="cell")

    @staticmethod
    def _terrain_at(battle: Battle, cell: Position) -> bool:
        return ((cell.x, cell.y) in battle.blocked_cells
                or any(getattr(effect, "is_terrain", False)
                       and cell in effect.affected_cells(battle) for effect in battle.field_effects))

    def routes(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        routes: list[list[Position]] = []
        for dx, dy in ALL_DIRECTIONS:
            path: list[Position] = []
            for step in range(1, max(battle.width, battle.height) + 1):
                cell = actor.position.offset(dx * step, dy * step)
                if not battle.in_bounds(cell):
                    break
                occupying = [unit for unit in battle.units_at(cell) if unit is not actor and _present(unit)]
                terrain = self._terrain_at(battle, cell)
                if occupying or terrain:
                    if path and (terrain or any(unit.player_id == actor.player_id
                                                or getattr(unit, "is_terrain", False)
                                                for unit in occupying)):
                        routes.append(path)
                    break
                if not battle.can_place_unit(actor, cell, ignore=actor, mover=actor):
                    break
                path.append(cell)
        return routes

    def chosen_route(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.routes(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if energy_of(actor) < 1:
            return False, "磁力移动需要1个新能源计数点。"
        if not self.routes(battle, actor):
            return False, "没有可直线到达的友军或地形锚。"
        if payload and "cells" in payload:
            try:
                self.chosen_route(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.routes(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_route(battle, actor, payload)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(route)} for route in self.routes(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            route = self.chosen_route(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        destination = route[-1]
        enemies = [unit for unit in battle.all_units()
                   if _present(unit) and unit.player_id != actor.player_id]
        if not enemies:
            return -30.0
        old = min(battle.distance_between_units(actor, unit) for unit in enemies)
        new = min(battle.unit_distance_to_cell(unit, destination) for unit in enemies)
        old_threat = sum(battle.distance_between_units(actor, unit) <= unit.targeting_range()
                         for unit in enemies)
        new_threat = sum(battle.unit_distance_to_cell(unit, destination) <= unit.targeting_range()
                         for unit in enemies)
        old_shot = any(battle.distance_between_units(actor, unit) <= actor.targeting_range()
                       for unit in enemies)
        new_shot = any(battle.unit_distance_to_cell(unit, destination) <= actor.targeting_range()
                       for unit in enemies)
        return (-12.0 + (new - old) * 8.0 + (old_threat - new_threat) * 18.0
                + (25.0 if new_shot and not old_shot else -25.0 if old_shot and not new_shot else 0.0)
                - (25.0 if new <= 1 else 0.0))

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        route = self.chosen_route(battle, actor, payload)
        if not spend_energy(actor, 1):
            raise ActionError("磁力移动缺少1个新能源计数点。")
        battle.move_unit(actor, route[-1], via_skill=True, straight_only=True,
                         max_distance=len(route), tags={self.code})


class EliteDisplacementLock(StatusEffect):
    def __init__(self) -> None:
        super().__init__("电磁尘埃禁位移", "3个本人轮内不能使用使本人位移的技能。",
                         duration=3, tick_scope="owner_turn_end")

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return ((True, "受电磁尘埃影响，不能使用位移技能。")
                if actor is self.owner and skill.moves_owner_on_use else (False, ""))


class ElectromagneticDustSkill(Skill):
    ai_payload_value_owned = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("electromagnetic_dust", "电磁尘埃",
                         "消耗1新能源；选周围15×15内一个单位，破魔令其3本人轮不能使用位移技能；其他带新能源的近域敌人也受影响。",
                         target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in _nearby_fifteen(battle, actor)
                if battle.unit_can_be_selected(unit, actor=actor)[0]]

    def affected(self, battle: Battle, actor: Unit, target: Unit) -> list[Unit]:
        marked = [unit for unit in _nearby_fifteen(battle, actor)
                  if unit.player_id != actor.player_id and energy_of(unit) > 0
                  and battle.unit_can_be_selected(unit, actor=actor)[0]]
        return [target] + [unit for unit in marked if unit is not target]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if energy_of(actor) < 1:
            return False, "电磁尘埃需要1个新能源计数点。"
        targets = self.targets(battle, actor)
        if not targets:
            return False, "周围15×15内没有合法目标。"
        if payload and payload.get("target_unit_id") and payload["target_unit_id"] not in {u.unit_id for u in targets}:
            return False, "电磁尘埃目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": positions_to_dict([
                    cell for unit in _nearby_fifteen(battle, actor)
                    if unit.player_id != actor.player_id and energy_of(unit) > 0
                    for cell in battle.unit_cells(unit)]),
                "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        primary = next((unit for unit in self.targets(battle, actor)
                        if unit.unit_id == payload.get("target_unit_id")), None)
        return self.affected(battle, actor, primary) if primary is not None else []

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
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        value = -25.0
        for unit in targets:
            if unit.has_status("电磁尘埃禁位移") or unit.magic_immunity:
                continue
            eligible = any(skill.moves_owner_on_use for skill in unit.skills)
            benefit = 34.0 if eligible else 9.0
            value += benefit if unit.player_id != actor.player_id else -benefit
        return value

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets or not spend_energy(actor, 1):
            raise ActionError("电磁尘埃目标或新能源已失效。")
        for unit in targets:
            apply_piercing_status_effect(
                battle, actor, unit, action_name=self.name,
                status=EliteDisplacementLock(), is_skill=True,
                tags={"skill", self.code},
            )
        battle.log_public_event(f"{actor.name} 的电磁尘埃影响{len(targets)}个单位。", source=actor)


class EliteQuantizedBody(StatusEffect):
    """One owner-turn timer for the whole quantized state."""

    provided_flags = frozenset({"cannot_attack", "cannot_use_skills", "magic_immunity", "physical_immunity"})

    def __init__(self) -> None:
        super().__init__("新能源量子化", "三本人轮内魔免、物免、速+3，不能普攻或使用技能。",
                         duration=3, tick_scope="owner_turn_end")

    def bind(self, owner: Unit) -> EliteQuantizedBody:
        super().bind(owner)
        owner.cannot_attack = True
        owner.cannot_use_skills = True
        owner.magic_immunity = True
        return self

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 3 if stat_name == "speed" else value

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        for flag in ("cannot_attack", "cannot_use_skills", "magic_immunity"):
            active = any(flag in getattr(status, "provided_flags", ())
                         or getattr(status, "flag_name", None) == flag
                         for status in owner.statuses if status is not self)
            setattr(owner, flag, bool(active or (flag == "cannot_attack" and owner.is_clone)))


class EnergyQuantizationSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("energy_quantization", "新能源量子化",
                         "消耗2新能源；三本人轮无敌、速+3，但不能普攻或施技。", target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if energy_of(actor) < 2:
            return False, "新能源量子化需要2个新能源计数点。"
        if actor.has_status("新能源量子化"):
            return False, "量子化仍在持续。"
        return True, ""

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if energy_of(actor) < 2 or actor.has_status("新能源量子化"):
            return -1000.0
        nearby = [unit for unit in _nearby_fifteen(battle, actor)
                  if unit.player_id != actor.player_id and
                  battle.distance_between_units(actor, unit) <= 3]
        threat = len(nearby) * 24.0 + (45.0 if actor.current_hp <= actor.max_health / 3 else 0.0)
        return threat - 42.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not spend_energy(actor, 2):
            raise ActionError("新能源量子化缺少2个新能源计数点。")
        actor.add_status(EliteQuantizedBody())
        battle.log_public_event(f"{actor.name} 进入新能源量子化。", source=actor)


class EliteEnergyEchoTrait(Trait):
    """Other marked enemies in the 15×15 region receive a separate attack window."""

    def __init__(self) -> None:
        super().__init__("新能源连带打击", "普攻或电磁尘埃同时影响近域其他带新能源的敌人。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or not _present(actor):
            return
        original = {ctx.target.unit_id for ctx in contexts}
        targets = [unit for unit in _nearby_fifteen(battle, actor)
                   if unit.player_id != actor.player_id and energy_of(unit) > 0
                   and unit.unit_id not in original]
        if not targets:
            return
        battle.queue_skill_effect_action(
            actor=actor, display_name="新能源连带攻击", effect_code="elite_energy_echo",
            target_units=targets, target_cells=[cell for unit in targets for cell in battle.unit_cells(unit)],
            include_cell_units=False, payload={"attack_power": actor.stat("attack")},
            effect_resolver=self._resolve_attack,
        )

    @staticmethod
    def _resolve_attack(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        for target_id in queued.target_unit_ids:
            target = battle.units.get(target_id)
            if _present(target) and target.player_id != actor.player_id:
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=float(queued.payload["attack_power"]),
                    is_skill=False, action_name="新能源连带攻击", tags={"attack", "elite_energy_echo"},
                ))
