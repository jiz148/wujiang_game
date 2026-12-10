"""R210 Hot Blood Trident: line charge, public coin, and pursuit."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext, HeroAIPolicy
from wujiang.tactical.heroes.common import payload_direction, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS, square_around_cells
from wujiang.tactical.skill_damage_catalog import skill_declares_damage


def _wide_attack_cells(battle: Battle, actor: Unit, origin: Position) -> list[Position]:
    body = set(battle.unit_cells_at(actor, origin))
    return [cell for cell in square_around_cells(battle, body, radius=2) if cell not in body]


class TridentAIPolicy(HeroAIPolicy):
    def skill_score_bonus(self, battle: Battle, actor: Unit, action: dict,
                          payload: dict, score: float) -> float:
        if payload.get("skill_code") != "pierce":
            return 0.0
        free = actor.skill_map().get("chess_synergy_pierce")
        if free is None:
            return 0.0
        equivalent = {**payload, "skill_code": free.code}
        if (free.can_use(battle, actor, equivalent)[0]
                and free.mana_cost_for_payload(battle, actor, equivalent)
                < actor.get_skill("pierce").mana_cost_for_payload(battle, actor, payload)):
            return -1e-6
        return 0.0

    @staticmethod
    def _wide_targets(battle: Battle, actor: Unit, payload: dict) -> tuple[dict, list[Unit]]:
        resolved = battle.resolved_basic_attack_payload(actor, payload)
        if not resolved.get("trident_wide_attack"):
            return resolved, []
        cells = battle.payload_positions(resolved, "attack_cells")
        hits_allies = all(component.basic_attack_area_affects_allies(battle, actor, resolved)
                          for component in actor.iter_components())
        targets = [target for target in battle.effect_units_at_cells(cells, ignore=actor)
                   if hits_allies or target.player_id != actor.player_id]
        return resolved, targets

    @staticmethod
    def _wide_value(battle: Battle, actor: Unit, payload: dict, targets: list[Unit]) -> tuple[float, float, bool]:
        from wujiang.tactical.rooms.ai_attack_scoring import scored_kill_probability
        from wujiang.tactical.rooms.ai_damage_probes import (
            estimate_attack_damage, estimate_attack_non_hp_value, has_non_hp_damage_value,
        )
        from wujiang.tactical.rooms.ai_weather_scoring import friendly_fire_penalty, hostile_unit_value

        enemy_value = friendly_cost = 0.0
        lethal_collateral = False
        attack_power = battle.basic_attack_preview_power(actor, payload)
        for target in targets:
            damage = estimate_attack_damage(battle, actor, target, payload, attack_power=attack_power)
            kill = scored_kill_probability(damage, target.current_hp - 1e-9)
            impact = min(damage, target.current_hp) * 100.0
            if has_non_hp_damage_value(target):
                impact += estimate_attack_non_hp_value(battle, actor, target, payload, attack_power=attack_power)
            if target.player_id == actor.player_id:
                friendly_cost += impact * 1.2 + (friendly_fire_penalty(target) + 95.0) * kill
                lethal_collateral |= kill > 0
            elif impact > 0:
                enemy_value += impact + 95.0 * kill + hostile_unit_value(target) * 0.65
        return enemy_value, friendly_cost, lethal_collateral

    def late_attack_score(self, battle: Battle, actor: Unit, target: Unit | None,
                          payload: dict, profile: Any, shared: Any) -> float | None:
        resolved, targets = self._wide_targets(battle, actor, payload)
        if not resolved.get("trident_wide_attack"):
            return None
        value, collateral, _ = self._wide_value(battle, actor, resolved, targets)
        required = shared.required_attack_target(battle, actor)
        obligation = 500.0 if required in targets else 0.0
        return value - collateral + obligation + profile.aggressive_bonus

    def preparatory_move(self, battle: Battle, actor: Unit, candidates: list,
                         moves: list, profile: Any) -> tuple[object, float] | None:
        attack = next((candidate.payload for candidate in candidates
                       if candidate.payload.get("type") == "attack"), None)
        if attack is None:
            return None
        resolved, targets = self._wide_targets(battle, actor, attack)
        if not any(target.player_id == actor.player_id for target in targets):
            return None
        value, _, lethal_collateral = self._wide_value(battle, actor, resolved, targets)
        if not lethal_collateral or value <= 0:
            return None
        enemies = {target.unit_id for target in targets if target.player_id != actor.player_id}
        plan_value = value + profile.aggressive_bonus - 1.0
        for move in sorted(moves, key=lambda candidate: candidate.score, reverse=True):
            destination = Position(move.payload["x"], move.payload["y"])
            cells = _wide_attack_cells(battle, actor, destination)
            new_targets = battle.effect_units_at_cells(cells, ignore=actor)
            if {target.unit_id for target in new_targets} == enemies:
                return move, plan_value
        return None


class FlameChargeSkill(Skill):
    """Freeze the five-cell attack line before reactions, then attempt step six."""

    attack_length = 5
    landing_distance = 6
    is_displacement_skill = True
    target_cells_are_geometry_only = True
    ai_complete_direction_payloads = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("flame_charge", "火焰冲刺", "费1魔；朝选定方向伤害前5格，随后尝试移动到第6格。",
                         mana_cost=1, target_mode="cell")

    def route(self, battle: Battle, actor: Unit, direction: tuple[int, int]) -> tuple[list[Position], Position]:
        if actor.position is None or direction not in ALL_DIRECTIONS:
            raise ActionError("请选择合法的火焰冲刺方向。")
        dx, dy = direction
        path = [actor.position.offset(dx * step, dy * step)
                for step in range(1, self.landing_distance + 1)]
        if not all(battle.in_bounds(cell) for cell in path):
            raise ActionError(f"{self.name} 需要完整的攻击路线和落点。")
        battle.explicit_path(actor, path, max_distance=self.landing_distance,
                             exact_distance=self.landing_distance,
                             straight_only=True, ignore_units=True)
        return path[:self.attack_length], path[self.landing_distance - 1]

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> tuple[list[Position], Position]:
        if payload.get("queued_resolution") and payload.get("charge_cells"):
            return ([Position(**cell) for cell in payload["charge_cells"]],
                    Position(**payload["charge_destination"]))
        return self.route(battle, actor, payload_direction(payload))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("direction"):
            try:
                self.selected(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError) as exc:
                return False, str(exc)
        return ((True, "") if any(self._legal_direction(battle, actor, direction)
                                  for direction in ALL_DIRECTIONS)
                else (False, "没有完整合法的冲刺路线。"))

    def _legal_direction(self, battle: Battle, actor: Unit, direction: tuple[int, int]) -> bool:
        try:
            self.route(battle, actor, direction)
            return True
        except ActionError:
            return False

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        routes = [(direction, self.route(battle, actor, direction)) for direction in ALL_DIRECTIONS
                  if self._legal_direction(battle, actor, direction)]
        return {
            "cells": [], "target_unit_ids": [],
            "secondary_cells": positions_to_dict([cell for _, (cells, destination) in routes
                                                   for cell in [*cells, destination]]),
            "requires_target": True,
            "selection": {"mode": "direction_only", "prompt": f"选择{self.name}方向。",
                          "directions": [{"dx": dx, "dy": dy, "label": f"{dx:+d},{dy:+d}"}
                                         for (dx, dy), _ in routes]},
        }

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "direction": {"dx": dx, "dy": dy}}
                for dx, dy in ALL_DIRECTIONS if self._legal_direction(battle, actor, (dx, dy))]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def queued_payload_metadata(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> dict[str, Any]:
        cells, destination = self.selected(battle, actor, payload)
        return {"charge_cells": positions_to_dict(cells), "charge_destination": destination.to_dict(),
                "charge_origin": actor.position.to_dict() if actor.position is not None else None}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected(battle, actor, payload)[0]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.get_target_cells_for_payload(battle, actor, payload), ignore=actor)

    def directly_damages_on_use(self) -> bool:
        return True

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return any(target.player_id != actor.player_id and not target.magic_immunity
                   and (target.total_shields() > 0 or
                        battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense")) > 0)
                   for target in self.get_target_units_for_payload(battle, actor, payload))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells, destination = self.selected(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = -18.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            if target.total_shields() > 0:
                value += 20.0 if target.player_id != actor.player_id else -28.0
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            impact = damage * (125.0 if not target.is_summon else 65.0)
            value += impact if target.player_id != actor.player_id else -1.4 * impact
        if actor.position is not None:
            enemies = [unit for unit in battle.enemy_units(actor.player_id)
                       if unit.alive and unit.position is not None]
            if enemies and battle.can_place_unit(actor, destination, ignore=actor, mover=actor):
                before = min(battle.unit_distance_to_cell(unit, actor.position) for unit in enemies)
                after = min(battle.unit_distance_to_cell(unit, destination) for unit in enemies)
                value += 7.0 * (before - after)
                before_threat = sum(battle.unit_distance_to_cell(unit, actor.position) <= unit.targeting_range()
                                    for unit in enemies)
                after_threat = sum(battle.unit_distance_to_cell(unit, destination) <= unit.targeting_range()
                                   for unit in enemies)
                value -= 18.0 * max(0, after_threat - before_threat)
        return value

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells, destination = self.selected(battle, actor, payload)
        power = float(payload.get("declared_source_attack", actor.stat("attack")))
        targets = battle.effect_units_at_cells(cells, ignore=actor)
        if battle.is_declared_resolution(actor, payload, {"skill"}):
            declared = set(battle.resolving_action.target_unit_ids)
            targets = [target for target in targets if target.unit_id in declared]
        for target in targets:
            if target.alive and target.position is not None:
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=power, is_skill=True,
                    action_name=self.name, area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                    tags={"skill", self.code},
                ))
        if not actor.alive or actor.banished or actor.position is None:
            return
        origin = Position(**payload["charge_origin"]) if payload.get("charge_origin") else actor.position
        if getattr(actor, "_resolution_actual_position", actor.position) != origin:
            return
        dx, dy = ((destination.x - origin.x) // self.landing_distance,
                  (destination.y - origin.y) // self.landing_distance)
        try:
            battle.move_unit(actor, destination, via_skill=True, forced=True, ignore_units=True,
                             path=[origin.offset(dx * step, dy * step)
                                   for step in range(1, self.landing_distance + 1)],
                             max_distance=self.landing_distance,
                             exact_distance=self.landing_distance, straight_only=True,
                             tags={self.code, f"source:{actor.unit_id}"})
        except ActionError:
            battle.log_public_event(f"{actor.name} 的{self.name}落格已受阻，保留已结算的前段伤害。",
                                    source=actor)


class HeatedLaughSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("heated_laugh", "热血狂笑", "每本人2轮一次；公开掷硬币，正面魔回满。",
                         cooldown_turns=2, target_mode="self")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        expected_refill = 0.5 * max(0.0, actor.max_mana() - actor.current_mana)
        return 45.0 * expected_refill - 7.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        heads = battle.roll_chance(0.5, action_name=self.name,
                                   beneficiary_player_id=actor.player_id)
        battle.log_public_event(f"{actor.name} 热血狂笑掷硬币：{'正面' if heads else '反面'}。",
                                source=actor)
        if heads:
            gained = actor.gain_mana(max(0.0, actor.max_mana() - actor.current_mana))
            battle.log_public_event(f"{actor.name} 因热血狂笑回复 {gained:g} 魔。", source=actor)


class TridentWideAttackTrait(Trait):
    def __init__(self) -> None:
        super().__init__("攻击周围5×5", "普通攻击覆盖本体周围5×5内双方其他单位，每个受体只结算一次。")

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        if actor.position is None or (payload or {}).get("reaction_attack"):
            return None
        return _wide_attack_cells(battle, actor, actor.position)

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        cells = self.basic_attack_area_cells(battle, actor, payload)
        return {"attack_cells": positions_to_dict(cells), "area_attack": True,
                "single_hit_per_recipient": True, "trident_wide_attack": True} if cells else {}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        cells = self.basic_attack_area_cells(battle, actor, payload)
        if cells is None:
            return None
        return {"cells": positions_to_dict(cells), "secondary_cells": [],
                "target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells, ignore=actor)],
                "requires_target": True}


def _resolve_trident_pursuit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if target is not None and target.alive and not target.banished and target.position is not None and (
                not queued.target_cells or any(cell in queued.target_cells for cell in battle.unit_cells(target))):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=0,
                raw_damage=0.25, is_skill=False,
                action_name="热血三叉戟追伤", tags={"trait", "trident_pursuit"},
            ))


class TridentPursuitMark(StatusEffect):
    def __init__(self, source: Unit, created_turn: int) -> None:
        super().__init__("杏村追击记号", "被杏村两次选为攻击或伤害对象后，下个本人轮末受到0.25点伤害。")
        self.source_unit_id = source.unit_id
        self.count = 1
        self.armed_turn = -1
        self.created_turn = created_turn

    def on_owner_turn_end(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or self.count < 2 or battle.turn_number <= self.armed_turn:
            return
        source = battle.units.get(self.source_unit_id) or next(
            (unit for unit in battle.destroyed_units if unit.unit_id == self.source_unit_id), None)
        cells = battle.unit_cells(owner)
        if source is not None and cells:
            battle.queue_skill_effect_action(
                actor=source, display_name="热血三叉戟追伤", effect_code="trident_pursuit",
                effect_resolver=_resolve_trident_pursuit,
                payload={"after_death_effect": True}, target_units=[owner], target_cells=cells,
                include_cell_units=False, hostile=source.player_id != owner.player_id,
            )
        owner.remove_status(self, battle)


class TridentPursuitTrait(Trait):
    def __init__(self) -> None:
        super().__init__("杏村追击", "同一单位两次成为本体的普攻或伤害对象后，在该受体下一本人轮末造成0.25点追伤。")

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        owner = self.owner
        if owner is None:
            return
        skill = None
        if action_type == "skill":
            skill = owner.get_skill(str(payload.get("skill_code") or ""))
            if not skill_declares_damage(skill):
                return
        elif action_type != "attack":
            return
        declared = getattr(battle, "_currently_declaring_action", None)
        if declared is not None and declared.actor_id == owner.unit_id and declared.action_type == action_type:
            targets = [battle.units.get(target_id) for target_id in declared.target_unit_ids]
        elif skill is not None:
            targets = skill.get_target_units_for_payload(battle, owner, payload)
        else:
            cells = battle.payload_positions(payload, "attack_cells")
            targets = (battle.effect_units_at_cells(cells) if cells else
                       [battle.units.get(str(payload.get("target_unit_id") or ""))])
        for target in {unit.unit_id: unit for unit in targets if unit is not None}.values():
            if target is None or target is owner or not target.alive:
                continue
            mark = next((status for status in target.statuses
                         if isinstance(status, TridentPursuitMark)
                         and status.source_unit_id == owner.unit_id), None)
            if mark is None:
                target.add_status(TridentPursuitMark(owner, battle.turn_number), source=owner)
                battle.log_public_event(f"{target.name} 被 {owner.name} 第1次锁定。",
                                        source=owner, target=target)
            elif mark.count < 2:
                mark.count = 2
                mark.armed_turn = battle.turn_number
                battle.log_public_event(f"{target.name} 被 {owner.name} 第2次锁定，将在下个本人轮末受追伤。",
                                        source=owner, target=target)
