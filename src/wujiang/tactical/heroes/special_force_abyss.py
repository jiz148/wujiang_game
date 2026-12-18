"""R314 Abyss Zero's phase movement, energy burst, and pursued target."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, QueuedAction,
    Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import MagicImmunityStatus, payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.hell_dog_hunter import HellTeleportSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import (
    apply_piercing_status_effect, damage_followup_effect_applies,
)
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.special_force_energy import energy_of, spend_energy


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class AbyssPhaseImmunity(MagicImmunityStatus):
    def __init__(self) -> None:
        super().__init__(source_name="相位转移", duration=2)
        self.tick_scope = "owner_turn_end"
        self.description = "直到下个本人回合结束前免疫敌方主动技能伤害和效果。"


class AbyssPhaseShiftSkill(HellTeleportSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_pure_movement = True
    moves_owner_on_use = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "abyss_phase_shift"
        self.name = "相位转移"
        self.description = "消耗3新能源；瞬移至周围17×17合法空格，魔免至下个本人回合结束。"
        self.max_uses_per_battle = None

    def available_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        origin = actor.position
        return [cell for cell in super().available_cells(battle, actor)
                if abs(cell.x - origin.x) <= 8 and abs(cell.y - origin.y) <= 8]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return ((True, "") if energy_of(actor) >= 3
                else (False, "相位转移需要3个新能源计数点。"))

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            destination = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        origin = actor.position
        if (origin is None or actor.cannot_move or getattr(actor, "standable_terrain", False)
                or destination == origin or abs(destination.x - origin.x) > 8
                or abs(destination.y - origin.y) > 8
                or not battle.terrain_step_allowed(actor, origin, destination)
                or not battle.can_place_unit(actor, destination, ignore=actor, mover=actor)):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies or actor.position is None:
            return -50.0
        old_threat = sum(battle.distance_between_units(actor, enemy)
                         <= enemy.normal_move_distance() + enemy.targeting_range()
                         for enemy in enemies)
        new_threat = sum(battle.unit_distance_to_cell(enemy, destination)
                         <= enemy.normal_move_distance() + enemy.targeting_range()
                         for enemy in enemies)
        old_shot = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        new_shot = min(battle.unit_distance_to_cell(enemy, destination) for enemy in enemies)
        low_hp = actor.current_hp <= actor.max_health / 2
        return (-24.0 + (old_threat - new_threat) * (70.0 if low_hp else 22.0)
                + (22.0 if new_shot <= actor.targeting_range() < old_shot else 0.0)
                - (22.0 if old_shot <= actor.targeting_range() < new_shot else 0.0)
                - max(0, new_shot - actor.targeting_range()) * 3.0)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        options = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                    "x": cell.x, "y": cell.y} for cell in self.available_cells(battle, actor)]
        return sorted(options, key=lambda payload: self.ai_payload_value(battle, actor, payload),
                      reverse=True)[:24]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destination = payload_position(payload)
        if destination not in self.available_cells(battle, actor) or not spend_energy(actor, 3):
            raise ActionError("相位转移的新能源或落格已失效。")
        battle.move_unit(actor, destination, via_skill=True, allow_anywhere=True,
                         max_distance=8, tags={self.code})
        actor.add_status(AbyssPhaseImmunity(), source=actor)
        battle.log_public_event(f"{actor.name} 相位转移并获得短暂魔免。", source=actor, target=actor)


class AbyssTrojanSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = True

    def __init__(self) -> None:
        super().__init__("abyss_trojan", "特洛伊",
                         "清空当前新能源点数，以点数为攻，对紧邻一周的双方单位分别造成技能伤害。",
                         target_mode="self")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        if actor.position is None:
            return []
        cells = square_around_cells(battle, set(battle.unit_cells(actor)), 1)
        return battle.effect_units_at_cells(cells, ignore=actor)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return ((True, "") if energy_of(actor) > 0
                else (False, "特洛伊至少需要1个新能源计数点。"))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for target in targets for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.targets(battle, actor)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        points = energy_of(actor)
        if not points:
            return -1000.0
        value = -points * 13.0
        for target in self.targets(battle, actor):
            if target.magic_immunity:
                continue
            damage = battle.damage_rule.calculate_damage(points, target.stat("defense"))
            harm = 18.0 if target.total_shields() else min(target.current_hp, damage) * 100.0
            value += harm if target.player_id != actor.player_id else -harm * 1.6
        return value

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        points = energy_of(actor)
        if points <= 0 or not spend_energy(actor, points):
            raise ActionError("特洛伊没有新能源计数点。")
        for target in self.targets(battle, actor):
            battle.queue_skill_effect_action(
                actor=actor, display_name=self.name, effect_code=self.code,
                payload={"target_unit_id": target.unit_id, "attack_power": points},
                target_units=[target], target_cells=battle.unit_cells(target),
                include_cell_units=False, hostile=target.player_id != actor.player_id,
                effect_resolver=self._resolve_hit)
        battle.log_public_event(f"{actor.name} 的特洛伊消耗{points}个新能源计数点。", source=actor)

    @staticmethod
    def _resolve_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
        if not _present(target):
            return
        power = queued.payload.get("attack_power", queued.payload.get("damage"))
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=float(power),
            is_skill=True, action_name="特洛伊", tags={"skill", "abyss_trojan"}))


class AbyssPursuitSlow(StatusEffect):
    def __init__(self) -> None:
        super().__init__("深渊追猎降速", "每次受同一深渊零式普攻后速−1，最低1；离开其7×7后解除。")
        self.stacks_by_source: dict[str, int] = {}

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - sum(self.stacks_by_source.values())) if stat_name == "speed" else value


class AbyssPursuitTrait(Trait):
    def __init__(self) -> None:
        super().__init__("深渊追猎", "新能源每点攻+1；普攻命中敌人破魔夺速，离开7×7或换目标解除；击毁敌将回血3/4。")
        self.target_id: str | None = None
        self.stacks = 0

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        if stat_name == "attack" and owner is not None:
            return value + energy_of(owner)
        if stat_name == "speed" and owner is not None and self.target_id:
            return value + self.stacks
        return value

    def clear_pursuit(self, battle: Battle) -> None:
        owner = self.owner
        target = battle.units.get(self.target_id or "") if owner is not None else None
        status = target.get_status("深渊追猎降速") if target is not None else None
        if isinstance(status, AbyssPursuitSlow) and owner is not None:
            status.stacks_by_source.pop(owner.unit_id, None)
            if not status.stacks_by_source:
                target.remove_status(status, battle)
        self.target_id = None
        self.stacks = 0

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        if action_type == "attack" and self.target_id and payload.get("target_unit_id") != self.target_id:
            self.clear_pursuit(battle)

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        owner = self.owner
        target = battle.units.get(self.target_id or "")
        if (owner is not None and target is not None and ctx.unit in {owner, target}
                and (_present(owner) and _present(target))
                and battle.distance_between_units(owner, target) > 3):
            self.clear_pursuit(battle)

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if destroyed_unit is self.owner or destroyed_unit.unit_id == self.target_id:
            self.clear_pursuit(battle)

    def on_owner_removed(self, battle: Battle) -> None:
        self.clear_pursuit(battle)

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner:
            return
        for ctx in damage_contexts:
            target = ctx.target
            if (target.player_id == actor.player_id or not _present(target)
                    or not damage_followup_effect_applies(ctx, allow_on_shield_break=True)):
                continue
            battle.queue_skill_effect_action(
                actor=actor, display_name="深渊追猎", effect_code="abyss_pursuit",
                payload={"target_unit_id": target.unit_id, "origin_action_type": "attack"},
                target_units=[target], target_cells=battle.unit_cells(target),
                include_cell_units=False, hostile=True, effect_resolver=self._resolve_pursuit)

    @staticmethod
    def _resolve_pursuit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
        if not _present(target) or not _present(actor):
            return
        trait = next((component for component in actor.traits
                      if isinstance(component, AbyssPursuitTrait)), None)
        if trait is None:
            return
        if trait.target_id and trait.target_id != target.unit_id:
            trait.clear_pursuit(battle)
        status = target.get_status("深渊追猎降速")
        if not isinstance(status, AbyssPursuitSlow):
            status = AbyssPursuitSlow()
        if apply_piercing_status_effect(
                battle, actor, target, action_name="深渊追猎", status=status,
                is_skill=False, tags={"attack", "abyss_pursuit"},
                ignore_targeting_restrictions=True):
            trait.target_id = target.unit_id
            trait.stacks += 1
            status.stacks_by_source[actor.unit_id] = trait.stacks
            battle.log_public_event(f"{actor.name} 追猎 {target.name}：自身速+{trait.stacks}，目标速−{trait.stacks}。",
                                    source=actor, target=target)

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.source is not owner or ctx.target.alive
                or ctx.actual_damage <= 0 or ctx.target.player_id == owner.player_id
                or ctx.target.is_summon or ctx.target.is_clone):
            return
        battle.heal(HealContext(source=owner, target=owner, amount=0.75,
                                action_name="深渊零式击毁敌将回血"))
        if ctx.target.unit_id == self.target_id:
            self.clear_pursuit(battle)


__all__ = ["AbyssPhaseShiftSkill", "AbyssTrojanSkill", "AbyssPursuitTrait"]
