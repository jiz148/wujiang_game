"""R168 月下的灵使: evasion pursuit, chain-fed arcana and moon flight."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    Battle, DamageContext, QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import FlyingTrait, positions_to_dict


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class MoonSpiritAttackTrait(Trait):
    def __init__(self) -> None:
        super().__init__("月下射术", "9×9内任意方向普攻，追踪实际回避，可直接攻击骑手；每次普攻被敌方连锁则加1奥义点。")
        self.arcana_points = 0

    def ignores_basic_attack_target_line(self, battle: Battle, actor: Unit) -> bool:
        return actor is self.owner

    def can_attack_mounted_rider_directly(self, battle: Battle, actor: Unit) -> bool:
        return actor is self.owner

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any]) -> dict[str, Any]:
        return {"attack_mounted_rider_directly": True, "moon_arcana_point_awarded": False,
                "attack_tags": [*payload.get("attack_tags", []), "attack_mounted_rider_directly"]}

    def on_action_chained(self, battle: Battle, declared_action: QueuedAction,
                          reaction: QueuedAction) -> None:
        owner = self.owner
        if (owner is None or declared_action.actor_id != owner.unit_id
                or declared_action.action_type != "attack" or reaction.source_player_id == owner.player_id
                or declared_action.payload.get("moon_arcana_point_awarded")):
            return
        declared_action.payload["moon_arcana_point_awarded"] = True
        self.arcana_points += 1
        battle.log_public_event(f"{owner.name} 的攻击被敌方连锁，奥义计数点变为 {self.arcana_points}。", source=owner)

    def redirect_queued_action(self, battle: Battle, queued: QueuedAction) -> None:
        owner = self.owner
        if owner is None or queued.actor_id != owner.unit_id or queued.action_type != "attack":
            return
        payload = queued.payload
        target_id = payload.get("target_unit_id")
        if target_id not in payload.get("completed_evasion_unit_ids", ()):
            return
        target = battle.units.get(target_id)
        if not _present(target):
            return
        cell = battle.declared_cell_for_target(owner, target, {})
        if cell is None:
            return
        # Redirect the single original attack before ordinary hit resolution.
        # A late arrival on the vacated square is not an additional recipient.
        payload.update(declared_target_x=cell.x, declared_target_y=cell.y, x=cell.x, y=cell.y)
        queued.target_cells = battle.unit_cells(target)
        battle.log_public_event(f"{owner.name} 的普攻追踪 {target.name} 的回避落点。", source=owner, target=target)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["arcana_points"] = self.arcana_points
        return data


def _arcana_trait(actor: Unit) -> MoonSpiritAttackTrait | None:
    return next((item for item in actor.traits if isinstance(item, MoonSpiritAttackTrait)), None)


def _arcana_points(actor: Unit) -> int:
    trait = _arcana_trait(actor)
    return trait.arcana_points if trait is not None else 0


def _queue_arcana_strike(battle: Battle, actor: Unit, target: Unit, cells: list[Position],
                         power: float, index: int, hits: int) -> None:
    battle.queue_skill_effect_action(
        actor=actor, display_name=f"奥义第{index}击", effect_code="moon_arcana_segment",
        effect_resolver=_arcana_strike, target_units=[target], target_cells=cells,
        include_cell_units=False, payload={"power": power, "serial_arcana": True},
        segment_index=index, segment_count=hits,
    )


def _arcana_strike(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    for target_id in queued.target_unit_ids:
        target = battle.units.get(target_id)
        if not _present(target) or not battle.unit_hit_count_for_cells(target, queued.target_cells):
            continue
        power = float(queued.payload.get("power", actor.stat("attack")))
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=power,
            is_skill=True, action_name="奥义", tags={"skill", "moon_arcana"},
        ))
        if queued.payload.get("serial_arcana") and _present(target) and _present(actor):
            index = int(queued.payload["segment_index"])
            hits = int(queued.payload["segment_count"])
            if index < hits:
                _queue_arcana_strike(battle, actor, target, queued.target_cells, power, index + 1, hits)


class MoonArcanaSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("moon_arcana", "奥义", "每3本人轮一次；范5内单体，按奥义计数点逐次造成技能伤害并清零。",
                         cooldown_turns=3, target_mode="unit")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 5

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if _present(unit) and battle.unit_target_in_range_and_line(actor, unit, 5)
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if _arcana_points(actor) <= 0:
            return False, "没有奥义计数点。"
        target_ids = {unit.unit_id for unit in self.targets(battle, actor)}
        if not target_ids:
            return False, "范5内没有合法目标。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in target_ids:
            return False, "奥义目标不合法。"
        return True, ""

    def prepay_resources(self, battle: Battle, actor: Unit, payload: dict[str, Any] | None = None) -> None:
        super().prepay_resources(battle, actor, payload)
        if payload is not None:
            payload["declared_arcana_points"] = _arcana_points(actor)
            trait = _arcana_trait(actor)
            if trait is not None:
                trait.arcana_points = 0

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [],
                "requires_target": True, "hit_count": _arcana_points(actor)}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)
                if unit.player_id != actor.player_id]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if (target is None or target.player_id == actor.player_id or target.magic_immunity
                or target not in self.targets(battle, actor)):
            return -1000.0
        hits = max(0, _arcana_points(actor) - target.total_shields())
        damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
        return min(target.current_hp, damage * hits) * 100.0 - 30.0 if hits and damage > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or ""))
        if not _present(target):
            return
        hits = payload.get("declared_arcana_points")
        if hits is None:
            # Direct effect probes and already saved pre-payments may use
            # the pre-declaration form of the request.
            hits = _arcana_points(actor)
            trait = _arcana_trait(actor)
            if trait is not None:
                trait.arcana_points = 0
        if hits > 0:
            _queue_arcana_strike(battle, actor, target, battle.unit_cells(target), actor.stat("attack"), 1, hits)


class SilverMoonWingsStatus(StatusEffect):
    provides_temporary_flight = True

    def __init__(self) -> None:
        super().__init__("银月飞翼", "三个本人轮内飞行、速和范各+1、普攻破魔。",
                         duration=3, tick_scope="owner_turn_end")

    def bind(self, owner: Unit) -> "SilverMoonWingsStatus":
        super().bind(owner)
        owner.has_flying = True
        owner.ignore_units_while_moving = True
        return self

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        if any(isinstance(trait, FlyingTrait) for trait in owner.traits):
            FlyingTrait.refresh_flight_state(owner)
        else:
            owner.has_flying = any(getattr(status, "provides_temporary_flight", False)
                                   for status in owner.statuses)
            owner.ignore_units_while_moving = owner.has_flying or any(
                getattr(trait, "grants_pass_through", False) for trait in owner.traits)

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in {"speed", "attack_range"} else value

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any]) -> dict[str, Any]:
        return {"ignore_shield": True}


class SilverMoonWingsSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("silver_moon_wings", "银月飞翼", "本战一次；3本人轮飞行、速+1、范+1、普攻破魔。",
                         max_uses_per_battle=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies:
            return -1000.0
        in_reach = any(battle.distance_between_units(actor, unit) <= actor.targeting_range() + 1
                       for unit in enemies)
        if not in_reach and actor.cannot_move:
            return -1000.0
        return 45.0 if in_reach else 15.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(SilverMoonWingsStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 展开银月飞翼。", source=actor)
