"""R204 spear dragon: chosen dice route, one hit per recipient, ancient rage."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Unit
from wujiang.tactical.heroes.common import StatModifierStatus, payload_position, positions_to_dict
from wujiang.tactical.heroes.ancient_dragon_family import StationaryDragonDiscount, ancient_dragon_targets as _roar_targets
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


class StationaryRushTrait(StationaryDragonDiscount):
    def __init__(self) -> None:
        super().__init__("原地冲锋", "本人轮未移动时，DRDUSH可免费使用一次。使用此免费资格后，本轮不能普通移动。")


def _stationary(actor: Unit) -> StationaryRushTrait | None:
    return next((trait for trait in actor.traits if isinstance(trait, StationaryRushTrait)), None)


def _rush_step_cells(battle: Battle, actor: Unit, position: Position) -> list[Position]:
    body = set(battle.unit_cells_at(actor, position))
    return [cell for cell in square_around_cells(battle, body, 1) if cell not in body]


def _rush_damage(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    recipients = battle.effect_units_at_cells(queued.target_cells, ignore=actor)
    if not recipients:
        battle.log_public_event(f"{actor.name} 的DRDUSH结算时，沿途范围内已无其他单位。", source=actor)
        return
    step_areas = [set(battle.payload_positions({"cells": area}, "cells"))
                  for area in queued.payload.get("rush_step_areas", [])] or [set(queued.target_cells)]
    for target in recipients:
        occupied = set(battle.unit_cells(target))
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
            action_name="DRDUSH", tags={"skill", "drdush", "movement_followup"},
            area_cell_hits=max(len(occupied.intersection(area)) for area in step_areas),
        ))


class DragonRushSkill(Skill):
    is_displacement_skill = True
    requires_choice_replay_when_used = True
    ai_payload_value_owned = True
    ai_optional_choice_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("drdush", "DRDUSH",
                         "费1.5魔；每3本人轮及未移动的本人轮分别可免费一次。公开掷六面骰后按点数逐格移动，走完后对沿途周围的双方单位各结算一次伤害。",
                         mana_cost=1.5, target_mode="self")
        self.owner_turns_started = 0
        self.last_periodic_free_turn = -3

    def on_owner_turn_start(self, battle: Battle) -> None:
        super().on_owner_turn_start(battle)
        self.owner_turns_started += 1

    def _free_kind(self, battle: Battle, actor: Unit) -> str:
        stationary = _stationary(actor)
        if stationary is not None and stationary.free_available(battle, actor):
            return "stationary"
        if self.owner_turns_started - self.last_periodic_free_turn >= 3:
            return "periodic"
        return ""

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self._free_kind(battle, actor) else super().mana_cost_for_payload(battle, actor, payload)

    def prepay_resources(self, battle: Battle, actor: Unit, payload: dict[str, Any] | None = None) -> None:
        kind = self._free_kind(battle, actor)
        super().prepay_resources(battle, actor, payload)
        if kind == "stationary":
            stationary = _stationary(actor)
            assert stationary is not None
            stationary.consume_free_use(battle)
        elif kind == "periodic":
            self.last_periodic_free_turn = self.owner_turns_started
        if kind:
            battle.log_public_event(f"{actor.name} 免费使用DRDUSH（{kind}）。", source=actor)

    def _steps(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None or actor.cannot_move:
            return []
        return battle.reachable_positions(actor, max_distance=1, exact_distance=1)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if self._steps(battle, actor) else (False, "DRDUSH没有可走的第一格。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self._steps(battle, actor)), "secondary_cells": [],
                "target_unit_ids": [], "requires_target": False, "dice": "1d6",
                "choice_after_roll": True, "free_use_available": bool(self._free_kind(battle, actor)),
                "mana_cost": self.mana_cost_for_payload(battle, actor, {})}

    def directly_damages_on_use(self) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_step_contacts(self, battle: Battle, actor: Unit, step: Position,
                         hit_ids: set[str]) -> float:
        cells = _rush_step_cells(battle, actor, step)
        return sum(1.0 if unit.player_id != actor.player_id else -1.5
                   for unit in battle.effect_units_at_cells(cells, ignore=actor)
                   if unit.unit_id not in hit_ids and not unit.magic_immunity)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        steps = self._steps(battle, actor)
        if not steps:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies:
            return -1000.0
        before = min(battle.distance_between_units(actor, unit) for unit in enemies)
        best = max((85.0 * self.ai_step_contacts(battle, actor, step, set())
                    + 15.0 * (before - min(battle.unit_distance_to_cell(unit, step) for unit in enemies))
                    for step in steps), default=-1000.0)
        return best - self.mana_cost_for_payload(battle, actor, payload) * 15.0 - 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if not str(prompt.get("action_name") or "").startswith("DRDUSH第"):
            return None
        # The live board rolls back while a decision is pending. The prompt
        # captures legal steps and the actual origin after all earlier moves.
        if choice not in (prompt.get("options") or ()):
            return -1000.0
        context = prompt.get("choice_context") or {}
        try:
            x, y = (int(part) for part in choice.split(",", 1))
            origin = payload_position(context["step_origin"]) if context.get("step_origin") else actor.position
        except (ActionError, ValueError, TypeError, AttributeError):
            return -1000.0
        step = Position(x, y)
        hit_ids = set(context.get("drdush_hit_ids", []))
        newly_hit = self.ai_step_contacts(battle, actor, step, hit_ids)
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        approach = (min(battle.unit_distance_to_cell(unit, origin) for unit in enemies)
                    - min(battle.unit_distance_to_cell(unit, step) for unit in enemies)) if enemies and origin else 0
        return newly_hit * 90.0 + approach * 12.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        rolled = 3 if getattr(battle, "_ai_probe_active", False) else battle.roll_die(
            6, action_name="DRDUSH六面骰", beneficiary_player_id=actor.player_id)
        battle.log_public_event(f"{actor.name} 的DRDUSH掷出 {rolled}。", source=actor)
        hit_ids: set[str] = set()
        traversed_cells: set[Position] = set()
        step_areas = []
        route: list[Position] = []
        for index in range(rolled):
            choices = self._steps(battle, actor)
            if not choices:
                break
            options = [f"{cell.x},{cell.y}" for cell in choices]
            action_name = f"DRDUSH第{index + 1}/{rolled}步"
            context = {"source_unit_id": actor.unit_id, "skill_code": self.code,
                       "drdush_hit_ids": sorted(hit_ids), "step_origin": actor.position.to_dict(),
                       "route_cells": positions_to_dict(route)}
            selected = battle.optional_position_choice(
                actor, options, action_name=action_name, kind="required_placement", choice_context=context)
            if selected not in options:
                if getattr(battle, "_ai_probe_active", False):
                    prompt = {"action_name": action_name, "options": options, "choice_context": context}
                    selected = max(options, key=lambda choice: self.ai_optional_choice_score(
                        battle, actor, prompt, choice) or 0.0)
                else:
                    break
            x, y = (int(part) for part in selected.split(",", 1))
            try:
                movement = battle.move_unit(actor, Position(x, y), via_skill=True, max_distance=1,
                                            exact_distance=1, tags={self.code})
            except ActionError:
                break
            if not _present(actor):
                break
            if movement.cancelled:
                continue
            route.append(actor.position)
            adjacent = _rush_step_cells(battle, actor, actor.position)
            traversed_cells.update(adjacent)
            step_areas.append(positions_to_dict(adjacent))
            hit_ids.update(unit.unit_id for unit in battle.effect_units_at_cells(adjacent, ignore=actor))
        if not _present(actor):
            return
        if not traversed_cells:
            battle.log_public_event(f"{actor.name} 的DRDUSH未走出有效步数，没有沿途伤害。", source=actor)
            return
        cells = sorted(traversed_cells, key=lambda cell: (cell.y, cell.x))
        recipients = battle.effect_units_at_cells(cells, ignore=actor)
        if not recipients:
            battle.log_public_event(f"{actor.name} 的DRDUSH移动结束，沿途未波及其他单位。", source=actor)
            return
        battle.queue_skill_effect_action(
            actor=actor, display_name="DRDUSH掠过伤害", effect_code="drdush_damage",
            effect_resolver=_rush_damage, target_units=recipients,
            target_cells=cells, include_cell_units=False,
            payload={"refresh_cell_targets": "others", "rush_step_areas": step_areas})


class SpearRageStatus(StatModifierStatus):
    def __init__(self, *, self_cast: bool) -> None:
        super().__init__("矛星龙怒", attack_delta=2, speed_delta=2,
                         duration=5 if self_cast else 4, tick_scope="owner_turn_end",
                         description="攻、速各+2并魔免，持续4本人轮。")

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner


class SpearDragonRageSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("spear_dragon_rage", "龙怒",
                         "本场一次；周围5×5双方古龙武将及其召唤物攻速各+2并魔免，持续4本人轮。",
                         max_uses_per_battle=1, target_mode="self")

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), 2)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        cells = battle.payload_positions(payload, "rage_cells") or self.get_target_cells_for_payload(battle, actor, payload)
        return _roar_targets(battle, actor, cells=cells, include_caster=True,
                             declared_ids=payload.get("rage_targets"))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        targets = _roar_targets(battle, actor, cells=cells, include_caster=True)
        return {"rage_cells": positions_to_dict(cells), "rage_targets": [unit.unit_id for unit in targets]}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.get_target_cells_for_payload(battle, actor, {})),
                "target_unit_ids": [unit.unit_id for unit in self.get_target_units_for_payload(battle, actor, {})],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = [unit for unit in self.get_target_units_for_payload(battle, actor, payload)
                   if not unit.has_status("矛星龙怒")]
        friends = [unit for unit in targets if unit.player_id == actor.player_id]
        enemies = [unit for unit in targets if unit.player_id != actor.player_id]
        return 60.0 * len(friends) - 65.0 * len(enemies) - 20.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        for target in targets:
            if target is not actor:
                outcome = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                                 is_hostile=target.player_id != actor.player_id,
                                                 record_effect_on_validation=False)
                if outcome.cancelled:
                    continue
                target = outcome.target
                if target is None or target not in targets:
                    continue
            old = target.get_status("矛星龙怒")
            if old is not None:
                target.remove_status(old, battle)
            target.add_status(SpearRageStatus(self_cast=target is actor), source=actor)
            battle.record_skill_effect(target)
            battle.log_public_event(f"{target.name} 受到矛星龙怒，攻速各+2并魔免。",
                                    source=actor, target=target)
