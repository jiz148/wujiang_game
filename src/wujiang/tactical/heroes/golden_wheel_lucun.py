"""R211 黄金之轮。吕村: a sun wheel, its local weather and chain walls."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext,
    HealContext, Position, QueuedAction, Skill, Stats, Trait, Unit,
)
from wujiang.tactical.heroes.black_flame_dragon import BlackFlameAreaSkill
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    MultiTargetChainShieldSkill, payload_position, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.sunny_weather import SunnyWeatherEffect


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _owned_wheels(battle: Battle, actor: Unit) -> list[Unit]:
    return [unit for unit in battle.player_units(actor.player_id)
            if _present(unit) and unit.hero_code == SunWheel.hero_code
            and unit.summoner_id == actor.unit_id]


def _square(battle: Battle, actor: Unit, radius: int) -> list[Position]:
    if not _present(actor):
        return []
    center = actor.position.offset(1, 1) if actor.hero_code == SunWheel.hero_code else actor.position
    return sorted({Position(x, y)
                   for x in range(max(0, center.x - radius), min(battle.width, center.x + radius + 1))
                   for y in range(max(0, center.y - radius), min(battle.height, center.y + radius + 1))},
                  key=lambda cell: (cell.y, cell.x))


class WheelSunlight(SunnyWeatherEffect):
    global_weather = False

    def __init__(self, wheel_id: str) -> None:
        super().__init__(duration=None)
        self.source_unit_id = wheel_id
        self.name = "日轮烈日"
        self.description = "日轮周围15×15的局部烈日；日轮离场时结束。"

    def affected_cells(self, battle: Battle) -> list[Position]:
        wheel = battle.units.get(self.source_unit_id)
        return _square(battle, wheel, 7) if wheel is not None else []


def _burn_resolver(battle: Battle, actor: Unit, action: QueuedAction) -> None:
    cells = battle.payload_positions(action.payload, "cells")
    for target in battle.effect_units_at_cells(cells, ignore=actor):
        if target.player_id != actor.player_id and _present(target):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=4, is_skill=True,
                action_name="日轮余焰", tags={"sun_wheel_burn", "fire"},
            ))


class WheelBurnArea(BattleFieldEffect):
    def __init__(self, wheel_id: str, cells: list[Position]) -> None:
        super().__init__("日轮余焰", "敌方武将每回合结束时，区域内敌方单位受到威力4技能伤。")
        self.source_unit_id = wheel_id
        self.cells = tuple(cells)

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.cells) if _present(battle.units.get(self.source_unit_id)) else []

    def board_marker(self, battle: Battle) -> str:
        return "灼"

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        wheel = battle.units.get(self.source_unit_id)
        if not _present(wheel):
            battle.remove_field_effect(self)
            return
        if ended_player_id == wheel.player_id:
            return
        targets = [unit for unit in battle.effect_units_at_cells(self.cells, ignore=wheel)
                   if _present(unit) and unit.player_id != wheel.player_id]
        if targets:
            battle.queue_skill_effect_action(
                actor=wheel, display_name="日轮余焰", effect_code="sun_wheel_burn",
                effect_resolver=_burn_resolver, payload={"cells": positions_to_dict(self.cells)},
                target_units=targets, target_cells=list(self.cells),
                include_cell_units=False, hostile=True,
            )


class WheelPresence(Trait):
    def __init__(self) -> None:
        super().__init__("日轮烈日", "自身周围15×15持续制造烈日；离场清除余焰区域。")
        self.weather: WheelSunlight | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is not None and self.weather not in battle.field_effects:
            self.weather = WheelSunlight(self.owner.unit_id)
            battle.add_field_effect(self.weather, source=self.owner)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.owner is None:
            return
        for field in list(battle.field_effects):
            if getattr(field, "source_unit_id", None) == self.owner.unit_id and isinstance(
                    field, (WheelSunlight, WheelBurnArea)):
                battle.remove_field_effect(field)
        self.weather = None


class SunWheel(AbstractHero):
    hero_code = "sun_wheel"
    hero_name = "日轮"
    role = "召唤物"
    attribute = "炎"
    race = ""
    level = 1
    base_stats = Stats(attack=0, defense=7, speed=0, attack_range=7, mana=0)
    stat_minimums = {"attack": 0.0, "speed": 0.0}
    footprint_width = 3
    footprint_height = 3

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.cannot_move = True
        self.cannot_attack = True

    def build_skills(self) -> list[Skill]:
        return [SunWheelBlast()]

    def build_traits(self) -> list[Trait]:
        return [WheelPresence()]


class SunWheelSummon(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("sun_wheel_summon", "日轮", "每场一次；在本人周围合法空位召唤3×3日轮。",
                         max_uses_per_battle=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor) or _owned_wheels(battle, actor):
            return []
        probe = SunWheel(actor.player_id)
        body = battle.unit_cells(actor)
        anchors = []
        for x in range(battle.width - 2):
            for y in range(battle.height - 2):
                anchor = Position(x, y)
                occupied = battle.unit_cells_at(probe, anchor)
                if (min(max(abs(a.x - b.x), abs(a.y - b.y)) for a in occupied for b in body) != 1
                        or not battle.can_place_unit(probe, anchor, mover=probe)):
                    continue
                anchors.append(anchor)
        return anchors

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "周围没有日轮的完整3×3落位。"
        if payload and "x" in payload and payload_position(payload) not in cells:
            return False, "日轮落位不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                "placement_size": 3}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        cells = self.destinations(battle, actor)
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        cells.sort(key=lambda cell: min((battle.unit_distance_to_cell(enemy, cell)
                                        for enemy in enemies), default=99))
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in cells[:20]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, ValueError, TypeError, KeyError):
            return -1000.0
        if cell not in self.destinations(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        near = sum(battle.unit_distance_to_cell(unit, cell) <= 6 for unit in enemies)
        return 55.0 + 17.0 * near

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError("日轮落位不合法。")
        battle.summon_unit(SunWheel(actor.player_id), cell, summoner=actor)


class SunWheelBlast(BlackFlameAreaSkill):
    size = 4

    def __init__(self) -> None:
        super().__init__("sun_wheel_blast", "日轮焚照",
                         "本人轮一次：周围15×15选4×4，威力4技能伤；区域在敌方轮末继续灼烧。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        region = set(_square(battle, actor, 7))
        return [cells for cells in super().patterns(battle, actor)
                if len(cells) == 16 and set(cells) <= region]

    def score_cells(self, battle: Battle, actor: Unit, cells: list[Position],
                    *, half_shield: bool = False, require_positive: bool = True) -> float:
        value = -10.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            sign = 1 if target.player_id != actor.player_id else -1.5
            raw = min(target.current_hp, battle.damage_rule.calculate_damage(4, target.stat("defense")))
            value += sign * (raw * 100 if not target.total_shields() else 20)
        return value

    def apply_damage(self, battle: Battle, actor: Unit, cells: list[Position],
                     *, half_shield: bool = False) -> None:
        battle.queue_area_damage_effect(actor=actor, display_name=self.name,
                                        cells=cells, attack_power=4,
                                        tags={"sun_wheel_blast", "fire"}, exclude_actor=True)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen(battle, actor, payload)
        battle.add_field_effect(WheelBurnArea(actor.unit_id, cells), source=actor)
        self.apply_damage(battle, actor, cells)


class SunFestival(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("sun_wheel_festival", "太阳祭祀", "每3本人轮一次；己方日轮及其周围7×7双方单位血+1/4。",
                         cooldown_turns=3, target_mode="self")

    def recipients(self, battle: Battle, actor: Unit) -> list[Unit]:
        wheels = _owned_wheels(battle, actor)
        cells = {cell for wheel in wheels for cell in _square(battle, wheel, 3)}
        return [unit for unit in battle.effect_units_at_cells(list(cells)) if _present(unit)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (ok, reason) if not ok or _owned_wheels(battle, actor) else (False, "场上没有己方日轮。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(sorted({cell for wheel in _owned_wheels(battle, actor)
                                                     for cell in _square(battle, wheel, 3)},
                                                    key=lambda cell: (cell.y, cell.x))),
                "target_unit_ids": [unit.unit_id for unit in self.recipients(battle, actor)],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not _owned_wheels(battle, actor):
            return -1000.0
        return sum((1 if unit.player_id == actor.player_id else -1.4)
                   * min(0.25, max(0.0, unit.max_health - unit.current_hp)) * 100
                   for unit in self.recipients(battle, actor)) - 4

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.recipients(battle, actor):
            battle.heal(HealContext(source=actor, target=target, amount=0.25,
                                    action_name=self.name, effect_source=self))


class WheelDamageTransfer(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("日轮代伤", "在己方日轮周围7×7时，可把最终生命伤转给日轮；原效果仍作用本人。")

    def on_final_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.target is not owner or ctx.raw_damage is None
                or ctx.raw_damage <= 0 or "wheel_transferred" in ctx.tags):
            return
        wheels = [wheel for wheel in _owned_wheels(battle, owner)
                  if set(battle.unit_cells(owner)) & set(_square(battle, wheel, 3))]
        if not wheels:
            return
        options = [wheel.unit_id for wheel in wheels]
        chosen = battle.optional_position_choice(
            owner, options, action_name="日轮代伤：选择承受生命伤的日轮", kind="optional_unit_selection",
            choice_context={"wheel_transfer": owner.unit_id, "damage": ctx.raw_damage,
                            "option_labels": {wheel.unit_id: wheel.name for wheel in wheels}},
        )
        wheel = next((unit for unit in wheels if unit.unit_id == chosen), None)
        if wheel is None:
            return
        amount = ctx.raw_damage
        ctx.raw_damage = 0.0
        ctx.modifier_receipts.add("wheel_transferred")
        battle.resolve_damage(DamageContext(source=ctx.source, target=wheel, attack_power=0,
            raw_damage=amount, is_skill=ctx.is_skill, action_name="日轮代伤",
            ignore_shield=True, tags={"wheel_transferred"}))
        battle.log_public_event(f"{owner.name} 把 {amount:g} 点生命伤转给日轮。", source=owner, target=wheel)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if context.get("wheel_transfer") != getattr(self.owner, "unit_id", None):
            return None
        wheel = battle.units.get(choice)
        if wheel is None or wheel not in _owned_wheels(battle, actor):
            return -1000.0
        damage = float(context.get("damage") or 0)
        return (100 if damage >= actor.current_hp else 15 + damage * 30) - (35 if damage >= wheel.current_hp else 0)


class SkySacrificeWall(MultiTargetChainShieldSkill):
    ai_optional_choice_owned = True
    ai_paid_reaction_shield = True
    ai_owned_reaction_only = True

    def __init__(self) -> None:
        super().__init__("sky_sacrifice_wall", "祭天之盾",
                         "被动连锁：一次费1.5魔，对当前受影响的可见单位逐次自由竖最多4层墙。",
                         mana_cost=1.5, target_mode="any", timing="passive")

    def ally_targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and unit.can_gain_new_shields() and not unit.skill_non_damage_effects_blocked()]

    def selectable_targets(self, battle: Battle, actor: Unit, queued_action: QueuedAction,
                           *, ignore_existing_shields: bool = False) -> list[Unit]:
        eligible = {unit.unit_id: unit for unit in self.ally_targets(battle, actor)}
        return [eligible[unit_id] for unit_id in queued_action.reaction_target_unit_ids
                if unit_id in eligible and battle.target_can_chain_against(eligible[unit_id], queued_action)]

    def affordable_target_limit(self, battle: Battle, actor: Unit,
                                queued_action: QueuedAction | None = None) -> int:
        return 4 if actor.can_pay_mana(1.5) else 0

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        return 1.5

    def mana_cost_text(self) -> str:
        return "一次费1.5魔；最多4层墙"

    def chosen_targets(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Unit]:
        return [battle.units[unit_id] for unit_id in battle.payload_target_unit_ids(payload)
                if unit_id in battle.units]

    def ai_reaction_payloads(self, battle: Battle, actor: Unit, queued_action: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        targets = self.selectable_targets(battle, actor, queued_action)
        allies = [unit for unit in targets if unit.player_id == actor.player_id]
        # Preserve one legal negative-score candidate when no useful recipient
        # exists; the audit can then distinguish "decline" from a missing payload.
        candidates = allies if allies and not queued_action.payload.get("ignore_shield") else targets[:1]
        return [{"type": "chain_react", "unit_id": actor.unit_id, "action_code": self.code,
                 "target_unit_id": unit.unit_id}
                for unit in candidates]

    def ai_lightweight_reaction_candidates(
            self, battle: Battle, actor: Unit, queued_action: QueuedAction
    ) -> list[tuple[float, dict[str, Any]]]:
        if queued_action.payload.get("ignore_shield"):
            return []
        return [(120.0 - 20.0 * battle.units[str(payload["target_unit_id"])].total_shields(), payload)
                for payload in self.ai_reaction_payloads(battle, actor, queued_action, {})
                if battle.units[str(payload["target_unit_id"])].player_id == actor.player_id]

    def ai_reaction_score(self, context: Any) -> float:
        if context.queued_action.payload.get("ignore_shield"):
            return -1000.0
        targets = [context.battle.units[unit_id]
                   for unit_id in context.battle.payload_target_unit_ids(context.payload)
                   if unit_id in context.battle.units]
        if not targets or any(unit.player_id != context.actor.player_id for unit in targets):
            return -1000.0
        return max(context.threat(unit) + 25.0 - 20.0 * unit.total_shields()
                   for unit in targets)

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        return (ok, reason) if not ok or self.selectable_targets(battle, actor, queued_action) else (
            False, "当前没有可放墙的受影响单位。")

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        selectable = {unit.unit_id: unit for unit in self.selectable_targets(
            battle, actor, queued_action, ignore_existing_shields=True)}
        initial = battle.payload_target_unit_ids(payload)
        if not initial and len(selectable) == 1:
            initial = list(selectable)
        used = 0
        for unit_id in initial[:4]:
            target = selectable.get(unit_id)
            if target is not None:
                self.apply_shields(battle, actor, [target])
                used += 1
        for _ in range(4 - used):
            options = [unit_id for unit_id, unit in selectable.items()
                       if _present(unit) and unit.can_gain_new_shields()]
            if not options:
                break
            chosen = battle.optional_position_choice(
                actor, options, action_name="祭天之盾：再选一名当前受影响单位（可结束）",
                kind="optional_unit_selection",
                choice_context={"sky_sacrifice_wall": actor.unit_id,
                                "current_shields": {unit_id: selectable[unit_id].total_shields()
                                                    for unit_id in options},
                                "option_labels": {unit_id: selectable[unit_id].name for unit_id in options}},
            )
            if chosen not in options:
                break
            self.apply_shields(battle, actor, [selectable[chosen]])

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("choice_context") or {}).get("sky_sacrifice_wall") != actor.unit_id:
            return None
        target = battle.units.get(choice)
        if not _present(target):
            return -1000.0
        shields = int((prompt.get("choice_context") or {}).get("current_shields", {}).get(
            choice, target.total_shields()))
        return (18.0 if target.player_id == actor.player_id else -30.0) - 25.0 * shields

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("祭天之盾只能连锁使用。")
