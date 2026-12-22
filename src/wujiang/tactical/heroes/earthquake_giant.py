"""R105 地震巨人: four-way pressure, Ragnarok, and a persistent fissure."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, HealContext,
    Position, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.asura import AsuraFourWayAttackTrait
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.mana_point_cost import ManaPointCostSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


_CARDINAL = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _ultimates(actor: Unit) -> list[Skill]:
    return [skill for skill in actor.skills if skill.is_ultimate]


def _restore_ultimates(actor: Unit) -> int:
    used = [skill for skill in _ultimates(actor)
            if skill.uses_this_battle or skill.cooldown_remaining]
    for skill in used:
        skill.uses_this_battle = 0
        skill.cooldown_remaining = 0
    return len(used)


class QuakeEnergyBlade(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("quake_energy_blade", "能量刃",
                         "每2本人轮一次；上下左右各4格半破魔技能伤，命中者再受破魔拉向本体周围。",
                         cooldown_turns=2, target_mode="self")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        occupied = set(battle.unit_cells(actor))
        return sorted({cell for origin in occupied for dx, dy in _CARDINAL
                       for distance in range(1, 5)
                       if battle.in_bounds(cell := origin.offset(dx * distance, dy * distance))
                       and cell not in occupied}, key=lambda cell: (cell.y, cell.x))

    def targets(self, battle: Battle, actor: Unit, *, preview: bool = False) -> list[Unit]:
        cells = self.cells(battle, actor)
        return [unit for unit in battle.effect_units_at_cells(cells, ignore=actor)
                if _present(unit) and (not preview or battle.unit_can_be_selected(unit, actor=actor)[0])]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.cells(battle, actor)),
                "target_unit_ids": [unit.unit_id for unit in self.targets(battle, actor, preview=True)],
                "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.cells(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.targets(battle, actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        targets = self.targets(battle, actor, preview=True)
        return sum((1 if unit.player_id != actor.player_id else -1.5)
                   * (30 + max(0, actor.stat("attack") - unit.stat("defense")) * 15)
                   for unit in targets) - 12

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def _pull(self, battle: Battle, actor: Unit, target: Unit) -> None:
        if not _present(target) or actor.position is None:
            return
        distance = battle.distance_between_units(actor, target)
        if distance <= 1:
            return
        dx = (actor.position.x > target.position.x) - (actor.position.x < target.position.x)
        dy = (actor.position.y > target.position.y) - (actor.position.y < target.position.y)
        for steps in range(distance - 1, 0, -1):
            landing = target.position.offset(dx * steps, dy * steps)
            if not battle.in_bounds(landing) or not battle.can_place_unit(target, landing, mover=target):
                continue
            try:
                battle.move_unit(target, landing, via_skill=True, forced=True,
                                 straight_only=True, max_distance=steps, tags={self.code})
            except ActionError:
                continue
            return

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.targets(battle, actor):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("attack"),
                is_skill=True, half_ignore_shield=True, action_name=self.name,
                tags={"skill", self.code}))
            # Pull is a separate piercing rider, even if damage was blocked.
            self._pull(battle, actor, target)


class RagnarokStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("诸神的黄昏", "5本人轮内攻守速+1，自然回复。",
                         duration=5, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in {"attack", "defense", "speed"} else value

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner is None or not self.owner.alive:
            return
        self.owner.gain_mana(1)
        battle.heal(HealContext(source=self.owner, target=self.owner,
                                amount=0.25, action_name="诸神的黄昏·自然回复"))


class QuakeRagnarok(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("quake_ragnarok", "诸神的黄昏",
                         "本场一次；魔+1，5本人轮攻守速+1并自然回复。",
                         max_uses_per_battle=1, target_mode="self")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies or actor.has_status("诸神的黄昏"):
            return -1000.0
        nearest = min(battle.distance_between_units(actor, unit) for unit in enemies)
        return 36.0 + max(0, 7 - nearest) * 6 + (actor.max_health - actor.current_hp) * 15

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        previous = actor.get_status("诸神的黄昏")
        if previous is not None:
            actor.remove_status(previous, battle)
        actor.gain_mana(1)
        actor.add_status(RagnarokStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 开启诸神的黄昏，魔+1。", source=actor)


class QuakeFissureField(BattleFieldEffect):
    def __init__(self, source: Unit, created_turn: int, cells: list[Position]) -> None:
        super().__init__("大地的裂变", "裂变地块内除施放者外的单位速−2、禁主动技能，所有实际血损翻倍。离开即解除。",
                         duration=5)
        self.source_unit_id = source.unit_id
        self.source_player_id = source.player_id
        self.created_turn = created_turn
        self.cells = frozenset(cells)

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        if "remaining_owner_turns" in state:
            self.duration = self.__dict__.pop("remaining_owner_turns")

    def _area(self, battle: Battle) -> frozenset[Position]:
        if not hasattr(self, "cells"):
            # Older saved battles only recorded the moving field's owner and timer.
            source = battle.units.get(self.source_unit_id)
            body = battle.unit_cells(source) if _present(source) else []
            self.cells = frozenset(square_around_cells(battle, body, 4))
        return self.cells

    def affected_cells(self, battle: Battle) -> list[Position]:
        return sorted(self._area(battle), key=lambda cell: (cell.y, cell.x))

    def board_marker(self, battle: Battle) -> str:
        return "裂"

    @staticmethod
    def susceptible(unit: Unit) -> bool:
        return (not unit.magic_immunity and not unit.direct_effects_blocked()
                and not unit.skill_non_damage_effects_blocked())

    def affects(self, battle: Battle, unit: Unit) -> bool:
        if unit.unit_id == self.source_unit_id or not battle.unit_has_board_presence(unit):
            return False
        # A queued action may temporarily restore its actor's declaration position.
        position = getattr(unit, "_resolution_actual_position", None) or unit.position
        area = self._area(battle)
        return (any(cell in area for cell in battle.unit_cells_at(unit, position))
                and self.susceptible(unit))

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        return value - 2 if stat_name == "speed" and self.affects(battle, unit) else value

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (True, "大地的裂变区域内不能使用主动技能。") if (
            skill.timing == "active" and self.affects(battle, actor)) else (False, "")

    def on_final_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.raw_damage is not None and ctx.raw_damage > 0 and self.affects(battle, ctx.target):
            ctx.multiply_field_hp_loss(2)

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        source = battle.units.get(self.source_unit_id)
        if not _present(source):
            battle.remove_field_effect(self)
        elif battle.unit_belongs_to_current_turn(source) and battle.turn_number >= self.created_turn:
            super().on_any_turn_end(battle, ended_player_id)

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if destroyed_unit.unit_id == self.source_unit_id:
            battle.remove_field_effect(self)


class QuakeFissure(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("quake_fissure", "大地的裂变",
                         "本场一次。施放时周围9×9地块持续裂变5本人轮，施放无伤害。"
                         "除施放者外，区内单位速−2、不能使用主动技能，血量伤害×2。离开即解除。",
                         max_uses_per_battle=1, target_mode="self")

    def directly_damages_on_use(self) -> bool:
        return False

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), 4)

    def targets(self, battle: Battle, actor: Unit, *, preview: bool = False,
                cells: list[Position] | None = None) -> list[Unit]:
        # Current occupants can react to immediate restrictions. The field never stores them.
        if cells is None:
            cells = self.cells(battle, actor)
        return [unit for unit in battle.effect_units_at_cells(cells, ignore=actor)
                if _present(unit) and (not preview or battle.unit_can_be_selected(unit, actor=actor)[0])
                and QuakeFissureField.susceptible(unit)]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.cells(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in self.targets(battle, actor, preview=True, cells=cells)],
                "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.cells(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.targets(battle, actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        targets = self.targets(battle, actor, preview=True)
        return sum(65 if unit.player_id != actor.player_id else -90 for unit in targets) - 12

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        queued = battle.resolving_action
        cells = (queued.target_cells if queued is not None and queued.payload.get("skill_code") == self.code
                 and battle.is_declared_resolution(actor, payload, {"skill"}) else self.cells(battle, actor))
        for effect in list(battle.field_effects):
            if isinstance(effect, QuakeFissureField) and effect.source_unit_id == actor.unit_id:
                battle.remove_field_effect(effect)
        battle.add_field_effect(QuakeFissureField(actor, battle.turn_number, cells), source=actor)
        battle.log_public_event(f"{actor.name} 使标有「裂」的地块持续裂变5本人轮。", source=actor)


class QuakeGaiaRestore(ManaPointCostSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("quake_gaia_restore", "盖亚的疗愈",
                         "费5魔力点；重置此单位所有已使用过的大招。",
                         mana_point_cost=5, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if any(skill.uses_this_battle for skill in _ultimates(actor)) else (
            False, "当前没有需要重置的大招。")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        return 40.0 * sum(skill.uses_this_battle > 0 for skill in _ultimates(actor)) - 30.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        count = _restore_ultimates(actor)
        battle.log_public_event(f"{actor.name} 重置了{count}项大招。", source=actor)


class QuakeDamageHealTrait(Trait):
    def __init__(self) -> None:
        super().__init__("震地自愈", "对其他单位造成实际伤害后血+1/4。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self.owner is ctx.source and ctx.target is not self.owner and ctx.actual_damage > 0:
            battle.heal(HealContext(source=self.owner, target=self.owner,
                                    amount=0.25, action_name="震地自愈"))


class QuakeUltimateResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("强敌陨落", "每有一名敌方7级以上武将被破坏，重置所有大招。")

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        owner = self.owner
        if (_present(owner) and destroyed_unit.player_id != owner.player_id
                and destroyed_unit.level >= 7 and not destroyed_unit.is_summon
                and not destroyed_unit.is_clone):
            if _restore_ultimates(owner):
                battle.log_public_event(f"敌方7级以上武将被击破，{owner.name} 重置大招。", source=owner)


class QuakeUnhurtEnemyTurnTrait(Trait):
    def __init__(self) -> None:
        super().__init__("未伤蓄势", "未受敌方伤害的每个敌方英雄回合结束时魔力点+1。")
        self.last_enemy_damage_turn = -1

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.target is self.owner and ctx.source is not None
                and ctx.source.player_id != self.owner.player_id and ctx.actual_damage > 0):
            self.last_enemy_damage_turn = battle.turn_number

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if (_present(owner) and ended_player_id != owner.player_id
                and self.last_enemy_damage_turn != battle.turn_number):
            owner.gain_mana_points(1)
            battle.log_public_event(f"{owner.name} 未受敌方伤害，魔力点+1。", source=owner)
