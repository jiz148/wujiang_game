"""R110 Steel Monk's persistent, mutually exclusive attack modes."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import positions_to_dict


MODE_NAME = "钢铁法僧攻击方式"
MODE_LABELS = {
    "marbles": "魔法弹珠机枪",
    "sniper": "热力重狙",
    "beam": "光栅炮",
    "phantom": "幻象弹",
}


class SteelMonkBodyTrait(Trait):
    def __init__(self) -> None:
        super().__init__("四格机甲身体", "固定占用2×2格。")


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


class SteelMonkMode(StatusEffect):
    ai_optional_choice_owned = True

    def __init__(self, mode: str) -> None:
        super().__init__(MODE_NAME, f"当前武器：{MODE_LABELS[mode]}；持续到更换方式。")
        self.mode = mode
        self.overrides_basic_attack_shape = mode == "beam"
        self.requires_damage_choice = mode == "phantom"

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        actor = self.owner
        if self.mode != "phantom" or action_type != "attack" or actor is None:
            return
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if not _present(target) or target.player_id == actor.player_id:
            return
        options = [f"{dx},{dy}" for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                   if (dx, dy) != (0, 0)]
        chosen = battle.optional_position_choice(
            actor, options, action_name="幻象弹：声明推移方向",
            kind="required_option_selection",
            choice_context={"steel_monk_phantom_direction": actor.unit_id,
                            "target_unit_id": target.unit_id,
                            "option_labels": {option: f"方向 {option}" for option in options}})
        if chosen in options:
            payload["phantom_dx"], payload["phantom_dy"] = map(int, chosen.split(",", 1))

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (actor is not self.owner or self.mode != "phantom"
                or context.get("steel_monk_phantom_direction") != actor.unit_id):
            return None
        target = battle.units.get(str(context.get("target_unit_id") or ""))
        if not _present(target):
            return -100.0
        try:
            dx, dy = (int(piece) for piece in choice.split(",", 1))
        except (ValueError, AttributeError):
            return -100.0
        legal = 0
        for distance in range(1, 5):
            cell = target.position.offset(dx * distance, dy * distance)
            if not battle.in_bounds(cell) or not battle.can_place_unit(target, cell, ignore=target):
                break
            legal = distance
        away = target.position.distance_to(actor.position) if actor.position else 0
        landing = target.position.offset(dx * legal, dy * legal)
        return 10.0 * legal + (landing.distance_to(actor.position) - away if actor.position else 0.0)

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name == "attack" and self.mode in {"marbles", "phantom"}:
            return value - 1
        if self.mode == "sniper":
            if stat_name == "attack":
                return value + 1
            if stat_name == "attack_range":
                return value + 3
        return value

    def _beam_patterns(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position]]]:
        body = battle.unit_cells(actor)
        if not body:
            return []
        occupied = set(body)
        result: list[tuple[Position, list[Position]]] = []
        for y in range(battle.height - 3):
            for x in range(battle.width - 3):
                anchor = Position(x, y)
                area = [Position(x + dx, y + dy) for dy in range(4) for dx in range(4)]
                if occupied.intersection(area):
                    continue
                if any(origin.distance_to(cell) <= actor.targeting_range()
                       and battle.cells_are_straight_aligned(origin, cell)
                       for origin in body for cell in area):
                    result.append((anchor, area))
        return result

    def _beam_area(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        if payload.get("queued_resolution"):
            declared = battle.payload_positions(payload, "attack_cells")
            if declared:
                return declared
        raw = battle.payload_positions(payload, "cells")
        if len(raw) == 1:
            for anchor, area in self._beam_patterns(battle, actor):
                if anchor == raw[0]:
                    return area
        raise ActionError("光栅炮普攻须选择合法4×4区域的左上角。")

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return self._beam_area(battle, actor, payload or {}) if self.mode == "beam" else None

    def validate_declaration(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> None:
        if self.mode == "beam" and payload.get("type") == "attack":
            self._beam_area(battle, actor, payload)

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        if self.mode == "sniper":
            return {"half_ignore_shield": True, "attack_name": "热力重狙普攻"}
        if self.mode == "beam" and (data.get("cells") or data.get("queued_resolution")):
            return {"attack_cells": positions_to_dict(self._beam_area(battle, actor, data)),
                    "area_attack": True, "single_hit_per_recipient": True,
                    "attack_name": "光栅炮普攻"}
        return {}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        if self.mode != "beam":
            return None
        patterns = self._beam_patterns(battle, actor)
        anchors = [anchor for anchor, _ in patterns]
        target_ids = sorted({unit.unit_id for _, area in patterns
                             for unit in battle.effect_units_at_cells(area)
                             if unit.player_id != actor.player_id
                             and battle.unit_can_be_selected(unit, actor=actor)[0]})
        return {"cells": positions_to_dict(anchors), "target_unit_ids": target_ids,
                "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [
                    {"pattern": [anchor.to_dict()], "destination_cells": positions_to_dict(area)}
                    for anchor, area in patterns],
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 1,
                              "patterns": [[anchor.to_dict()] for anchor in anchors]}}

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        if self.mode != "beam":
            return None
        best: tuple[float, Position] | None = None
        for anchor, area in self._beam_patterns(battle, actor):
            gain = sum(min(unit.current_hp, battle.damage_rule.calculate_damage(
                           actor.stat("attack"), unit.stat("defense")))
                       for unit in battle.effect_units_at_cells(area)
                       if unit.player_id != actor.player_id and not unit.physical_immunity
                       and battle.unit_can_be_selected(unit, actor=actor)[0])
            if gain > 0 and (best is None or gain > best[0]):
                best = gain, anchor
        return ({"type": "attack", "unit_id": actor.unit_id,
                 "cells": [best[1].to_dict()]} if best is not None else None)

    def basic_attack_secondary_preview_cells(self, battle: Battle, actor: Unit,
                                             payload: dict[str, Any],
                                             target_unit_ids: list[str]) -> list[Position]:
        if self.mode != "phantom":
            return []
        cells: list[Position] = []
        for target_id in target_unit_ids:
            target = battle.units.get(target_id)
            if not _present(target) or actor.position is None:
                continue
            dx, dy = _sign(target.position.x - actor.position.x), _sign(target.position.y - actor.position.y)
            cells.extend(target.position.offset(dx * step, dy * step)
                         for step in range(1, 5) if battle.in_bounds(target.position.offset(dx * step, dy * step)))
        return list(dict.fromkeys(cells))

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (self.mode != "marbles" or owner is None or ctx.source is not owner
                or ctx.is_skill or "attack" not in ctx.tags or ctx.cancelled
                or ctx.actual_damage <= 0 or ctx.target.player_id == owner.player_id):
            return
        from wujiang.tactical.heroes.mechanics.soul_wraith import is_mana_drain_immune

        if is_mana_drain_immune(ctx.target):
            return
        lost = ctx.target.drain_mana(1)
        gained = owner.gain_mana(lost if lost > 0 else 1)
        if gained:
            battle.log_public_event(f"{owner.name} 的机枪从 {ctx.target.name} 吸取魔力，回复{gained:g}魔。",
                                    source=owner, target=ctx.target)

    @staticmethod
    def _phantom_push(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
        if not _present(target) or target.player_id == actor.player_id:
            return
        check = battle.validate_target(actor, target, action_name="幻象弹推移", is_skill=True,
                                       is_hostile=True, ignore_shield=True)
        if check.cancelled:
            return
        dx, dy = int(queued.payload["dx"]), int(queued.payload["dy"])
        for distance in range(4, 0, -1):
            destination = target.position.offset(dx * distance, dy * distance)
            if not battle.in_bounds(destination):
                continue
            try:
                battle.move_unit(target, destination, via_skill=True, forced=True,
                                 straight_only=True, max_distance=4,
                                 tags={"phantom_bullet", "pierce"})
                return
            except ActionError:
                continue

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or missed:
            return
        successful = [ctx.target for ctx in damage_contexts
                      if not ctx.cancelled and ctx.actual_damage > 0
                      and ctx.target.player_id != actor.player_id]
        if self.mode == "marbles":
            # Four bullets belong to one declared attack.  A shield may stop
            # the first bullet without cancelling the remaining three.
            targets = list(dict.fromkeys(ctx.target for ctx in damage_contexts
                                         if ctx.target.player_id != actor.player_id))
            for target in targets:
                for _ in range(3):
                    if not _present(target):
                        break
                    battle.resolve_attack_damage(actor, target, action_name="魔法弹珠机枪追加攻击",
                                                 payload={"reaction_attack": True})
        elif self.mode == "phantom" and actor.position is not None:
            for target in successful:
                if not _present(target):
                    continue
                dx = int(payload.get("phantom_dx") or 0)
                dy = int(payload.get("phantom_dy") or 0)
                if dx == dy == 0:
                    continue
                battle.queue_skill_effect_action(
                    actor=actor, display_name="幻象弹推移", effect_code="steel_monk_phantom_push",
                    payload={"target_unit_id": target.unit_id, "dx": dx, "dy": dy,
                             "ignore_shield": True}, target_units=[target],
                    target_cells=battle.unit_cells(target), include_cell_units=False,
                    effect_resolver=self._phantom_push)


class SteelMonkModeSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self, mode: str, code: str, description: str) -> None:
        super().__init__(code, MODE_LABELS[mode], description,
                         max_uses_per_turn=1, target_mode="self")
        self.mode = mode

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        current = actor.get_status(MODE_NAME)
        if isinstance(current, SteelMonkMode) and current.mode == self.mode:
            return False, "已经处于该攻击方式。"
        return True, ""

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        current = actor.get_status(MODE_NAME)
        if current is not None:
            actor.remove_status(current, battle)
        actor.add_status(SteelMonkMode(self.mode))
        battle.log_public_event(f"{actor.name} 切换为{self.name}。", source=actor)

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
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        if actor.attacks_used >= actor.attack_actions_per_turn() and not actor.has_status("末世的死亡射手"):
            return -45.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        if not enemies:
            return -35.0
        range_bonus = 3 if self.mode == "sniper" else 0
        in_reach = [unit for unit in enemies
                    if battle.distance_between_units(actor, unit) <= actor.targeting_range() + range_bonus]
        if not in_reach:
            return -20.0
        current = actor.get_status(MODE_NAME)
        if isinstance(current, SteelMonkMode) and current.mode != self.mode:
            current_bonus = {"marbles": 30.0, "sniper": 24.0,
                             "beam": 20.0, "phantom": 14.0}[current.mode]
        else:
            current_bonus = 0.0
        damage_bonus = {"marbles": 30.0, "sniper": 24.0,
                        "beam": 20.0, "phantom": 14.0}[self.mode]
        switch_value = damage_bonus - current_bonus
        extra_attack = actor.has_status("末世的死亡射手")
        return (20.0 + max(-35.0, switch_value)
                + (35.0 if extra_attack else 0.0)) if switch_value > 0 or extra_attack else -30.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class MarbleGunSkill(SteelMonkModeSkill):
    def __init__(self) -> None:
        super().__init__("marbles", "steel_monk_marble_gun", "换为机枪：攻-1，一次普攻打4下；每次成功命中吸魔，目标魔0仍回自己1魔。")


class HeatSniperSkill(SteelMonkModeSkill):
    def __init__(self) -> None:
        super().__init__("sniper", "steel_monk_heat_sniper", "换为重狙：范+3、攻+1、普攻半破魔。")


class GratingCannonSkill(SteelMonkModeSkill):
    def __init__(self) -> None:
        super().__init__("beam", "steel_monk_grating_cannon", "换为光栅炮：普攻选择4×4区域。")


class PhantomBulletSkill(SteelMonkModeSkill):
    def __init__(self) -> None:
        super().__init__("phantom", "steel_monk_phantom_bullet", "换为幻象弹：攻-1，命中后沿攻击方向尽可能推移4格；位移破魔且可连锁。")


class DoomsdayShooterStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("末世的死亡射手", "3个本人轮内每次换攻击方式，本轮普攻次数+1。",
                         duration=3, tick_scope="owner_turn_end")
        self.bonus_attacks = 0

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + self.bonus_attacks

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.bonus_attacks = 0

    def on_own_skill_finished(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        if actor is self.owner and isinstance(skill, SteelMonkModeSkill):
            self.bonus_attacks += 1


class DoomsdayShooterSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("steel_monk_doomsday", "末世的死亡射手",
                         "本场一次；3本人轮内每次更换攻击方式，本轮普攻次数+1。",
                         max_uses_per_battle=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (False, "末世之力已生效。") if actor.has_status("末世的死亡射手") else (True, "")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(DoomsdayShooterStatus())

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        enemy_near = any(_present(unit) and battle.distance_between_units(actor, unit) <= actor.targeting_range() + 3
                         for unit in battle.enemy_units(actor.player_id))
        return 56.0 if enemy_near and actor.attacks_used == 0 else 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class HeroReturnSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("steel_monk_hero_return", "英雄归来",
                         "每本人轮一次；场上敌方单位数较多时重置末世的死亡射手。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        own_count = sum(_present(unit) and unit.player_id == actor.player_id for unit in battle.all_units())
        enemy_count = sum(_present(unit) and unit.player_id != actor.player_id for unit in battle.all_units())
        if enemy_count <= own_count:
            return False, "敌方在场单位数须多于己方。"
        ultimate = actor.get_skill("steel_monk_doomsday")
        if ultimate.uses_this_battle == 0:
            return False, "末世的死亡射手尚未使用。"
        return True, ""

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        ultimate = actor.get_skill("steel_monk_doomsday")
        ultimate.uses_this_battle = 0
        ultimate.cooldown_remaining = 0
        battle.log_public_event(f"{actor.name} 重置了末世的死亡射手。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        return -20.0 if actor.has_status("末世的死亡射手") else 40.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
