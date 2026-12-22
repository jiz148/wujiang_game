"""The silver and gold Hell horns own their revival payoffs."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.foundation import LargePierceSkill
from wujiang.tactical.heroes.mechanics.hell_core import HellSpearSkill
from wujiang.tactical.heroes.mechanics.hell_rebirth import HellRebirthTrait
from wujiang.tactical.heroes.mechanics.kaiser import CannotActNextTurnStatus
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient


def _square(battle: Battle, actor: Unit, radius: int) -> list[Position]:
    if actor.position is None:
        return []
    body = battle.unit_cells(actor)
    return sorted({Position(x, y) for cell in body
                   for x in range(cell.x - radius, cell.x + radius + 1)
                   for y in range(cell.y - radius, cell.y + radius + 1)
                   if 0 <= x < battle.width and 0 <= y < battle.height},
                  key=lambda cell: (cell.y, cell.x))


def _near(battle: Battle, source: Unit, target: Unit, radius: int) -> bool:
    return (source.alive and source.position is not None and target.alive
            and target.position is not None
            and any(abs(a.x - b.x) <= radius and abs(a.y - b.y) <= radius
                    for a in battle.unit_cells(source) for b in battle.unit_cells(target)))


class HellSilverSpearSkill(HellSpearSkill):
    ai_area_bonus_codes = HellSpearSkill.ai_area_bonus_codes | {"hell_silver_spear", "hell_silver_spear_free"}
    ai_payload_value_owned = True

    def __init__(self, *, free: bool = False) -> None:
        super().__init__(free=free)
        self.code = "hell_silver_spear_free" if free else "hell_silver_spear"
        self.name = "魔枪（超大·0魔免费）" if free else "魔枪（超大）"
        self.line_length = 4
        self.description = ("当前魔恰为0时，每2本人轮额外免费使用一次四格穿刺。" if free
                            else "1.5魔，每本人轮最多2次；直线四格穿刺。")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return LargePierceSkill.patterns(self, battle, actor)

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
        except (ActionError, TypeError, ValueError):
            return -1000.0
        score = -12.0 if self.free else -27.0
        meaningful_enemy = False
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            power = actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
            damage = min(target.current_hp, max(0.0, battle.damage_rule.calculate_damage(
                power, target.stat("defense"))))
            impact = damage * 105.0 if not target.total_shields() else 15.0
            if target.player_id == actor.player_id:
                score -= impact * 1.5
            else:
                score += impact
                meaningful_enemy |= impact > 0
        return score if meaningful_enemy and score > 0 else -1000.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class HellHornRebirthTrait(HellRebirthTrait):
    ultimate_code = ""

    def on_hell_rebirth(self, battle: Battle) -> None:
        super().on_hell_rebirth(battle)
        owner = self.owner
        if owner is None:
            return
        owner._hell_horn_rebirths = getattr(owner, "_hell_horn_rebirths", 0) + 1
        ultimate = owner.get_skill(self.ultimate_code)
        if ultimate is not None:
            ultimate.uses_this_battle = 0
        battle.log_public_event(f"{owner.name} 复活后解锁并重置大招。", source=owner, target=owner)


class HellSilverRebirthTrait(HellHornRebirthTrait):
    ultimate_code = "hell_silver_rock"

    def __init__(self) -> None:
        super().__init__("excel_r108")


class HellGoldRebirthTrait(HellHornRebirthTrait):
    ultimate_code = "hell_gold_hole"

    def __init__(self) -> None:
        super().__init__("excel_r148")


class HellSilverRockSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("hell_silver_rock", "Hell's Rock",
                         "仅复活后可用且每次复活重置；自身9×9敌方单位受到按攻4结算的半破魔伤害，实伤者下一本人进攻回合不能行动。",
                         max_uses_per_battle=1, target_mode="none")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if ok and not getattr(actor, "_hell_horn_rebirths", 0):
            return False, "Hell's Rock 仅在复活后解锁。"
        return ok, reason

    def targets(self, battle: Battle, actor: Unit, cells: list[Position] | None = None) -> list[Unit]:
        if cells is None:
            cells = _square(battle, actor, 4)
        return [unit for unit in battle.effect_units_at_cells(cells, ignore=actor)
                if unit.player_id != actor.player_id]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(_square(battle, actor, 4)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = _square(battle, actor, 4)
        return {"attack_power": 4, "declared_area_cells": positions_to_dict(cells),
                "declared_silver_rock_ids": [unit.unit_id for unit in self.targets(battle, actor, cells)]}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return (battle.payload_positions(payload, "declared_area_cells") if "declared_area_cells" in payload
                else _square(battle, actor, 4))

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        targets = self.targets(battle, actor, self.get_target_cells_for_payload(battle, actor, payload))
        if "declared_silver_rock_ids" not in payload:
            return targets
        present = {unit.unit_id: unit for unit in targets}
        return [present[unit_id] for unit_id in payload["declared_silver_rock_ids"] if unit_id in present]

    def half_ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                        payload: dict[str, Any]) -> bool:
        return True

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return bool(self.targets(battle, actor))

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        targets = self.targets(battle, actor)
        if not targets:
            return -1000.0
        value = -65.0
        for unit in targets:
            if unit.magic_immunity:
                continue
            power = 3 if unit.total_shields() > 0 else 4
            amount = battle.damage_rule.calculate_damage(power, unit.stat("defense"))
            damage = min(unit.current_hp, unit.damage_fraction_after_limits(amount))
            if damage > 0:
                value += 100.0 * damage
                if damage < unit.current_hp and not unit.skill_non_damage_effects_blocked():
                    value += 55.0
        return value

    def directly_damages_on_use(self) -> bool:
        return True

    def ai_attack_power(self, battle, actor, payload, target, cells) -> float:
        return 4.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            ctx = battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=4,
                is_skill=True, action_name=self.name, half_ignore_shield=True,
                tags={"skill", self.code},
            ))
            if ctx.actual_damage > 0 and target.alive:
                target.add_status(CannotActNextTurnStatus("Hell's Rock", battle.turn_number), source=actor)
                battle.log_public_event(f"{target.name} 下一进攻回合不能行动。", source=actor, target=target)


def _resolve_gold_aura(battle: Battle, actor: Unit, queued_action: Any) -> None:
    if not actor.alive or actor.position is None:
        return
    declared_cells = set(battle.payload_positions(queued_action.payload, "cells"))
    for unit_id in queued_action.target_unit_ids:
        target = battle.units.get(unit_id)
        if (target is not None and target.alive and target is not actor
                and any(cell in declared_cells for cell in battle.unit_cells(target))):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=3,
                is_skill=True, action_name="金角炽热", tags={"skill", "hell_gold_aura"},
            ))


class HellGoldAuraTrait(Trait):
    def __init__(self) -> None:
        super().__init__("金角炽热", "每个金角自己的回合开始时，按攻3对本人周围的所有单位造成伤害，包括友军。")

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        owner = self.owner
        if (owner is None or not owner.alive or owner.position is None
                or active_unit is not owner or battle.is_army_turn()):
            return
        body = set(battle.unit_cells(owner))
        cells = sorted({cell for origin in body for cell in battle.neighbors(origin) if cell not in body},
                       key=lambda cell: (cell.y, cell.x))
        targets = battle.effect_units_at_cells(cells, ignore=owner)
        for target in targets:
            battle.queue_skill_effect_action(
                actor=owner, display_name="金角炽热", effect_code="hell_gold_aura",
                effect_resolver=_resolve_gold_aura, payload={"attack_power": 3, "cells": positions_to_dict(cells)},
                target_units=[target], target_cells=cells, include_cell_units=False,
                hostile=target.player_id != owner.player_id,
            )


class HellGoldHoleStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("地狱黑洞", "自身周围11×11压制敌方主动移动和技能，并牵引；本人守+2，持续4本人轮。",
                         duration=4, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 2 if stat_name == "defense" else value

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None:
            for effect in list(battle.field_effects):
                if isinstance(effect, HellGoldHoleField) and effect.source_unit_id == owner.unit_id:
                    battle.remove_field_effect(effect)


class HellGoldHoleField(BattleFieldEffect):
    def __init__(self, actor: Unit, *, deferred_recipients: set[str]) -> None:
        super().__init__("地狱黑洞", "随金角移动；11×11敌方禁主动移动及技能，回合开始时拉近最多2格。")
        self.source_unit_id = actor.unit_id
        self.deferred_recipients = deferred_recipients

    def _source(self, battle: Battle) -> Unit | None:
        owner = battle.units.get(self.source_unit_id)
        return owner if owner is not None and owner.alive and owner.has_status("地狱黑洞") else None

    def _affected(self, battle: Battle, unit: Unit) -> bool:
        source = self._source(battle)
        return (source is not None and source.player_id != unit.player_id
                and unit.unit_id not in getattr(self, "deferred_recipients", ())
                and not unit.magic_immunity and not unit.skill_non_damage_effects_blocked()
                and _near(battle, source, unit, 5) and not unit.direct_effects_blocked())

    def affected_cells(self, battle: Battle) -> list[Position]:
        source = self._source(battle)
        return _square(battle, source, 5) if source is not None else []

    def blocks_unit_movement(self, battle: Battle, unit: Unit) -> bool:
        return self._affected(battle, unit)

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if self._affected(battle, actor) and skill.timing == "active":
            return True, "地狱黑洞内不能使用主动技能。"
        return False, ""

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        source = self._source(battle)
        if source is None or active_unit is None:
            return
        deferred = getattr(self, "deferred_recipients", None)
        active_unit = battle.mount_or_self(active_unit)
        if deferred:
            deferred.discard(active_unit.unit_id)
        if not self._affected(battle, active_unit):
            return
        for _ in range(2):
            if not self._affected(battle, active_unit) or source.position is None or active_unit.position is None:
                break
            before = battle.distance_between_units(source, active_unit)
            candidates = [active_unit.position.offset(dx, dy) for dx in (-1, 0, 1)
                          for dy in (-1, 0, 1) if dx or dy]
            candidates = [cell for cell in candidates if battle.in_bounds(cell)
                          and battle.can_place_unit(active_unit, cell, mover=active_unit)
                          and min(abs(cell.x - origin.x) + abs(cell.y - origin.y)
                                  for origin in battle.unit_cells(source)) < before]
            if not candidates:
                break
            destination = min(candidates, key=lambda cell: (
                min(abs(cell.x - origin.x) + abs(cell.y - origin.y)
                    for origin in battle.unit_cells(source)), cell.y, cell.x))
            try:
                battle.move_unit(active_unit, destination, via_skill=True, forced=True,
                                 max_distance=1, tags={"hell_gold_hole"})
            except ActionError:
                break
        battle.log_public_event(f"{active_unit.name} 被地狱黑洞牵向 {source.name}。",
                                source=source, target=active_unit)


class HellGoldHoleSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("hell_gold_hole", "地狱黑洞",
                         "仅复活后可用且每次复活重置；自身11×11内敌方不能主动移动或用主动技能，回合开始被牵引最多2格；守+2，持续4本人轮。",
                         max_uses_per_battle=1, target_mode="none")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if ok and not getattr(actor, "_hell_horn_rebirths", 0):
            return False, "地狱黑洞仅在复活后解锁。"
        return ok, reason

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(_square(battle, actor, 5), ignore=actor)
                if unit.player_id != actor.player_id]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(_square(battle, actor, 5)),
                "target_unit_ids": [unit.unit_id for unit in self.targets(battle, actor)],
                "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return _square(battle, actor, 5)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.targets(battle, actor)

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return bool(self.targets(battle, actor))

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        targets = [unit for unit in self.targets(battle, actor) if not unit.magic_immunity]
        return (sum(75.0 + min(4.0, unit.stat("speed")) * 11.0 for unit in targets)
                + 22.0 - 48.0 if targets else -1000.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.targets(battle, actor)
        declared = (set(battle.resolving_action.target_unit_ids)
                    if battle.is_declared_resolution(actor, payload, {"skill"})
                    else {target.unit_id for target in targets})
        deferred_recipients = set()
        for target in targets:
            if target.unit_id not in declared or piercing_nondamage_recipient(
                    battle, actor, target, action_name=self.name, code=self.code) is None:
                deferred_recipients.add(target.unit_id)
        actor.add_status(HellGoldHoleStatus(), source=actor)
        battle.add_field_effect(HellGoldHoleField(actor, deferred_recipients=deferred_recipients), source=actor)
        battle.log_public_event(f"{actor.name} 张开地狱黑洞，守+2并牵引周围敌军。", source=actor)
