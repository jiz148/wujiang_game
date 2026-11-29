"""R099 Black Prince: point-fed dark arm and one surrounding ritual."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import FlagStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.half_pierce import HalfPierceAttackTrait
from wujiang.tactical.heroes.mechanics.li import AttackLifeStealTrait
from wujiang.tactical.heroes.mechanics.soul_wraith import AttackManaDrainTrait


def _ring(battle: Battle, actor: Unit) -> list[Position]:
    body = set(battle.unit_cells(actor))
    return sorted({cell for origin in body for cell in battle.neighbors(origin)
                   if cell not in body}, key=lambda cell: (cell.y, cell.x))


class BlackPrinceManaPointTrait(Trait):
    def __init__(self) -> None:
        super().__init__("用魔积点", "每次实际支付正数魔量后获得1魔力点。")

    def on_skill_mana_paid(self, battle: Battle, actor: Unit, skill: Skill, mana_paid: float) -> None:
        if actor is self.owner and mana_paid > 0:
            gained = actor.gain_mana_points(1)
            if gained:
                battle.log_public_event(f"{actor.name} 支付魔力后魔力点+{gained:g}。", source=actor)


class BlackArmStatus(StatusEffect):
    overrides_basic_attack_shape = True

    def __init__(self) -> None:
        super().__init__("黑暗之臂", "攻+1；2×2半破魔普攻只打敌方，伤后吸血吸魔；每轮末魔力点-1。")
        self._half_pierce = HalfPierceAttackTrait()
        self._life_steal = AttackLifeStealTrait()
        self._mana_drain = AttackManaDrainTrait()

    def bind(self, owner: Unit) -> "BlackArmStatus":
        super().bind(owner)
        for helper in (self._half_pierce, self._life_steal, self._mana_drain):
            helper.bind(owner)
        return self

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name == "attack" else value

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if owner is not None and owner.alive and not owner.banished:
            lost = owner.spend_mana_points(1)
            if lost:
                battle.log_public_event(f"{owner.name} 的黑暗之臂维持消耗{lost:g}魔力点。", source=owner)

    def _patterns(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position]]]:
        if actor.position is None:
            return []
        body = set(battle.unit_cells(actor))
        result: list[tuple[Position, list[Position]]] = []
        for y in range(battle.height - 1):
            for x in range(battle.width - 1):
                anchor = Position(x, y)
                square = [Position(x + dx, y + dy) for dy in range(2) for dx in range(2)]
                if body.intersection(square):
                    continue
                if not any(any(origin.distance_to(cell) <= actor.targeting_range()
                               and battle.cells_are_straight_aligned(origin, cell)
                               for origin in body) for cell in square):
                    continue
                result.append((anchor, square))
        return result

    def _area(self, battle: Battle, actor: Unit, payload: dict[str, Any] | None) -> list[Position]:
        data = payload or {}
        if data.get("queued_resolution"):
            declared = battle.payload_positions(data, "attack_cells")
            if declared:
                return declared
        raw = data.get("cells")
        if not isinstance(raw, list) or len(raw) != 1:
            if data.get("reaction_attack"):
                target = battle.units.get(str(data.get("target_unit_id") or ""))
                if target is not None:
                    for _, square in self._patterns(battle, actor):
                        if any(cell in battle.unit_cells(target) for cell in square):
                            return square
            raise ActionError("黑暗之臂普攻须选一片2×2区域的角格。")
        anchor = battle.payload_positions(data, "cells")
        if len(anchor) != 1:
            raise ActionError("黑暗之臂区域角格格式不正确。")
        for choice, square in self._patterns(battle, actor):
            if choice == anchor[0]:
                return square
        raise ActionError("黑暗之臂区域不在合法普攻范围内。")

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return self._area(battle, actor, payload)

    def validate_declaration(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> None:
        self._area(battle, actor, payload)

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        if not data.get("cells") and not data.get("reaction_attack"):
            return {}
        area = self._area(battle, actor, data)
        return {"attack_cells": positions_to_dict(area), "area_attack": True,
                "single_hit_per_recipient": True, "half_ignore_shield": True,
                "attack_name": "黑暗之臂普攻"}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        patterns = self._patterns(battle, actor)
        anchors = [anchor for anchor, _ in patterns]
        target_ids = sorted({target.unit_id for _, area in patterns
                             for target in battle.effect_units_at_cells(area)
                             if target.player_id != actor.player_id
                             and battle.unit_can_be_selected(target, actor=actor)[0]})
        return {"cells": positions_to_dict(anchors), "target_unit_ids": target_ids,
                "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [{"pattern": [anchor.to_dict()],
                                           "destination_cells": positions_to_dict(area)}
                                          for anchor, area in patterns],
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 1,
                              "patterns": [[anchor.to_dict()] for anchor in anchors]}}

    def on_targeted(self, battle: Battle, ctx: Any) -> None:
        self._half_pierce.on_targeted(battle, ctx)

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        self._half_pierce.on_before_damage(battle, ctx)

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        self._life_steal.on_after_damage(battle, ctx)
        self._mana_drain.on_after_damage(battle, ctx)

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner:
            return
        attacked = {ctx.target.unit_id for ctx in damage_contexts
                    if ctx.target.player_id != actor.player_id}
        if attacked:
            gained = actor.gain_mana_points(len(attacked))
            if gained:
                battle.log_public_event(f"{actor.name} 的黑暗之臂攻击了{len(attacked)}名对手，魔力点+{gained:g}。",
                                        source=actor)

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        best: tuple[float, Position] | None = None
        for anchor, area in self._patterns(battle, actor):
            gain = sum(min(target.current_hp, battle.damage_rule.calculate_damage(
                            actor.stat("attack"), target.stat("defense")))
                       for target in battle.effect_units_at_cells(area)
                       if target.player_id != actor.player_id and not target.physical_immunity
                       and battle.unit_can_be_selected(target, actor=actor)[0])
            if gain <= 0:
                continue
            score = gain * 100.0
            if best is None or score > best[0]:
                best = score, anchor
        if best is None:
            return None
        return {"type": "attack", "unit_id": actor.unit_id,
                "cells": [best[1].to_dict()]}


class BlackArmToggleSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("black_arm_toggle", "黑暗之臂", "每本人轮开局可切换一次；至少1魔力点；开启后攻+1并将普攻变为2×2半破魔吸血吸魔。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.mana_points < 1:
            return False, "黑暗之臂需要至少1魔力点。"
        if actor.actions_taken_this_turn or actor.move_used or actor.attacks_used or actor.performed_active_skill:
            return False, "黑暗之臂只能在本人回合开始时使用。"
        return True, ""

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        status = actor.get_status("黑暗之臂")
        if status is not None:
            actor.remove_status(status, battle)
            battle.log_public_event(f"{actor.name} 关闭黑暗之臂。", source=actor)
        else:
            actor.add_status(BlackArmStatus())
            battle.log_public_event(f"{actor.name} 开启黑暗之臂。", source=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.has_status("黑暗之臂") or actor.mana_points < 1:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished and unit.position is not None]
        if not enemies:
            return -1000.0
        near = min(battle.distance_between_units(actor, unit) for unit in enemies)
        if near > actor.normal_move_distance() + 3:
            return 5.0
        return 26.0 + min(18.0, actor.mana_points * 4.0)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class BlackRitualSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("black_ritual", "黑仪式", "本场一次；攻击身体外邻一周的双方单位，生命命中者不能回血；使用后魔力点+2。",
                         max_uses_per_battle=1, target_mode="self")

    def _cells(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return battle.payload_positions(payload, "black_ritual_cells") or _ring(battle, actor)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self._cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(self._cells(battle, actor, payload))
                if unit is not actor]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"black_ritual_cells": positions_to_dict(_ring(battle, actor))}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = _ring(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells)
                                    if unit is not actor],
                "secondary_cells": [], "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if not target.alive or target.banished or target.position is None:
                continue
            ctx = battle.resolve_damage(DamageContext(source=actor, target=target,
                                              attack_power=actor.stat("attack"), is_skill=True,
                                              action_name=self.name, tags={"black_ritual"}))
            if ctx.actual_damage > 0 and target.alive and not target.cannot_heal:
                target.add_status(FlagStatus("黑仪式禁疗", "cannot_heal",
                                             description="被黑仪式命中，不能回复生命。"), source=actor)
                battle.log_public_event(f"{target.name} 被黑仪式击中，不能回血。", source=actor, target=target)
        gained = actor.gain_mana_points(2)
        battle.log_public_event(f"{actor.name} 使用黑仪式，魔力点+{gained:g}。", source=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        score = 0.0
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target.magic_immunity and target.player_id != actor.player_id:
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            value = damage * 100.0 + (15.0 if target.current_hp < target.max_health and not target.cannot_heal else 0.0)
            score += value if target.player_id != actor.player_id else -value * 1.4
        return score + min(16.0, max(0.0, 4.0 - actor.mana_points) * 5.0) - 12.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
