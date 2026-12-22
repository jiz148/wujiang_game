"""R387 Wind City Gate: mutable shield body and its nearby protection."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, MoveContext, Position,
    Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class CarapaceExpandSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("carapace_expand", "甲片膨胀",
                         "每本人轮一次，选一个a×b的完整身体，a、b为正整数且a+b≤6。",
                         max_uses_per_turn=1, target_mode="self")

    def shapes(self, battle: Battle, actor: Unit) -> dict[str, list[Position]]:
        if not _present(actor):
            return {}
        old = set(battle.unit_cells(actor))
        original = tuple(actor.footprint_offsets)
        anchor = actor.position
        assert anchor is not None
        choices: dict[str, list[Position]] = {}
        try:
            for width in range(1, 6):
                for height in range(1, 7 - width):
                    for left in range(anchor.x - width + 1, anchor.x + 1):
                        for top in range(anchor.y - height + 1, anchor.y + 1):
                            cells = [Position(x, y) for x in range(left, left + width)
                                     for y in range(top, top + height)]
                            if set(cells) == old:
                                continue
                            if not all(battle.in_bounds(cell) for cell in cells):
                                continue
                            actor.set_footprint_cells(cells)
                            if battle.can_place_unit(actor, actor.position, ignore=actor, mover=actor):
                                choices[f"{width}x{height}@{left},{top}"] = cells
        finally:
            actor.set_footprint_offsets(original)
        return choices

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        shapes = self.shapes(battle, actor)
        if not shapes:
            return False, "没有可放下完整甲片身体的合法位置。"
        if payload and "option_code" in payload and str(payload["option_code"]) not in shapes:
            return False, "请选择合法的甲片尺寸及位置。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self.shapes(battle, actor)
        old = set(battle.unit_cells(actor))
        return {"cells": [], "target_unit_ids": [], "requires_target": True,
                "secondary_cells": positions_to_dict({cell for cells in choices.values()
                                                      for cell in cells if cell not in old}),
                "selection": {"mode": "option", "requires_unit": False,
                              "prompt": "选择甲片尺寸及保留当前锚点的合法位置。",
                              "options": [{"code": code, "label": code} for code in choices],
                              "cells_by_option": {code: positions_to_dict(cells)
                                                  for code, cells in choices.items()}}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "option_code": code} for code in self.shapes(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = self.shapes(battle, actor).get(str(payload.get("option_code") or ""))
        if cells is None:
            return -1000.0
        old_size = len(battle.unit_cells(actor))
        nearby_allies = sum(1 for unit in battle.player_units(actor.player_id)
                             if unit is not actor and _present(unit)
                             and any(cell.distance_to(other) <= 4
                                     for cell in cells for other in battle.unit_cells(unit)))
        return 8.0 + 3.0 * (len(cells) - old_size) + 5.0 * nearby_allies

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        code = str(payload.get("option_code") or "")
        cells = self.shapes(battle, actor).get(code)
        if cells is None:
            raise ActionError("甲片尺寸或落位已经不合法。")
        actor.set_footprint_cells(cells)
        width = len({cell.x for cell in cells})
        height = len({cell.y for cell in cells})
        battle.log_public_event(f"{actor.name} 膨胀甲片，身体变为 {width}×{height} 格。", source=actor)


class WindGateTerrainTrait(Trait):
    def __init__(self) -> None:
        super().__init__("盾虫地形", "本人被视为可站立的地形单位，仍可被攻技及地形破坏选中。")


class WindGateShotTrait(Trait):
    def __init__(self) -> None:
        super().__init__("借盾远射", "己方飞行单位的远程普攻穿过本人身体后伤害+1。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner, shooter, target = self.owner, ctx.source, ctx.target
        if (not _present(owner) or not _present(shooter) or not _present(target)
                or shooter is owner or shooter.player_id != owner.player_id
                or not shooter.has_flying or ctx.is_skill or "attack" not in ctx.tags
                or ctx.is_melee_damage(battle)):
            return
        body = set(battle.unit_cells(owner))
        for start in battle.unit_cells(shooter):
            for end in battle.unit_cells(target):
                dx, dy = end.x - start.x, end.y - start.y
                distance = max(abs(dx), abs(dy))
                if distance <= 1 or not (dx == 0 or dy == 0 or abs(dx) == abs(dy)):
                    continue
                sx = 0 if dx == 0 else (1 if dx > 0 else -1)
                sy = 0 if dy == 0 else (1 if dy > 0 else -1)
                if any(start.offset(sx * step, sy * step) in body
                       for step in range(1, distance)):
                    ctx.attack_power += 1
                    ctx.modifier_receipts.add("wind_gate_shot")
                    return


class WindGateAssistedStatus(StatModifierStatus):
    def __init__(self, applied_turn: int) -> None:
        super().__init__("盾虫受助振翅", attack_delta=2, defense_delta=2,
                         description="因其他友军技能位移后攻守各+2，至下个友方回合结束。")
        self.applied_turn = applied_turn

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if (self.owner is not None and battle.current_turn_unit() is self.owner
                and battle.turn_number > self.applied_turn):
            self.owner.remove_status(self, battle)


class WindGateAssistedTrait(Trait):
    def __init__(self) -> None:
        super().__init__("受助甲片", "因其他友军的技能位移后，攻守各+2至下个己方回合结束。")

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner, queued = self.owner, battle.resolving_action
        if owner is None or ctx.unit is not owner or not ctx.via_skill or queued is None:
            return
        source = battle.units.get(queued.actor_id)
        if source is None or source is owner or source.player_id != owner.player_id:
            return
        old = owner.get_status("盾虫受助振翅")
        if old is not None:
            owner.remove_status(old, battle)
        owner.add_status(WindGateAssistedStatus(battle.turn_number), source=source)
        battle.log_public_event(f"{owner.name} 因友方技能位移，攻守各+2。", source=source, target=owner)


class WindGateGuardField(BattleFieldEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("虫之解放。守", "三本人轮内，本人身体周围一格其他单位每段伤害值−2，最低为0。")
        self.source_unit_id = source_unit_id
        self.owner_turns_left = 3

    def source(self, battle: Battle) -> Unit | None:
        owner = battle.units.get(self.source_unit_id)
        return owner if _present(owner) else None

    def affected_cells(self, battle: Battle) -> list[Position]:
        owner = self.source(battle)
        if owner is None:
            return []
        body = set(battle.unit_cells(owner))
        return [cell for cell in square_around_cells(battle, body, 1) if cell not in body]

    def on_after_damage_modifiers(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.source(battle)
        if owner is None or ctx.target is owner:
            return
        if not set(self.affected_cells(battle)).intersection(battle.unit_cells(ctx.target)):
            return
        ctx.adjust_damage_power(-2)
        ctx.modifier_receipts.add("insect_liberation_guard")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.source(battle)
        if owner is None:
            battle.remove_field_effect(self)
        elif battle.current_turn_unit() is owner:
            self.owner_turns_left -= 1
            if self.owner_turns_left <= 0:
                battle.remove_field_effect(self)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["duration"] = self.owner_turns_left
        return data


class InsectLiberationGuardSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("insect_liberation_guard", "虫之解放。守",
                         "本场一次，三本人轮内周围其他单位每段伤害值−2，最低为0。",
                         max_uses_per_battle=1, target_mode="self")

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        area = set(square_around_cells(battle, battle.unit_cells(actor), 1))
        allies = sum(1 for unit in battle.player_units(actor.player_id)
                     if unit is not actor and _present(unit)
                     and any(cell in area for cell in battle.unit_cells(unit)))
        enemies = sum(1 for unit in battle.enemy_units(actor.player_id)
                      if _present(unit) and any(cell in area for cell in battle.unit_cells(unit)))
        return 15.0 + 28.0 * allies - 34.0 * enemies if allies else -60.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        battle.add_field_effect(WindGateGuardField(actor.unit_id), source=actor)
        battle.log_public_event(f"{actor.name} 解放甲片，周围其他单位三轮受伤−2。", source=actor)

    def on_owner_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        for effect in list(battle.field_effects):
            if (isinstance(effect, WindGateGuardField)
                    and effect.source_unit_id == owner.unit_id):
                battle.remove_field_effect(effect)
