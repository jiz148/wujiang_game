"""R286 毒蛇神：persistent snake points, snake summons, and return from defeat."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, Skill, Stats, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.snake_king import (
    PoisonMarsh, SnakeAttackCadence, SnakeCounterStatus, present, snake_counters,
    snake_named, venom_counters,
)
from wujiang.tactical.prediction import direct_scoring


_BIG_SNAKE_BODY = ((0, 0), (1, 0), (0, 1), (1, 1))


def _points(unit: Unit) -> list[Any]:
    return [status for status in unit.statuses if status.name == "毒蛇计数点"]


def _spend_points(battle: Battle, unit: Unit, amount: int) -> bool:
    points = _points(unit)
    if len(points) < amount:
        return False
    for status in points[:amount]:
        unit.remove_status(status, battle)
    return True


def _adjacent_anchors(battle: Battle, host: Unit, guest: Unit) -> list[Position]:
    """Top-left anchors whose guest footprint touches the host's body."""
    anchors = {Position(neighbor.x - dx, neighbor.y - dy)
               for origin in battle.unit_cells(host)
               for neighbor in battle.neighbors(origin)
               for dx, dy in guest.footprint_offsets}
    return [cell for cell in sorted(anchors, key=lambda p: (p.y, p.x))
            if battle.can_place_unit(guest, cell, ignore=guest, mover=guest)]


class GreatSnakeBite(Trait):
    def __init__(self) -> None:
        super().__init__("大蛇毒牙", "普攻破魔；实际命中的单位得到一个长期毒蛇计数点。")

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"ignore_shield": True} if actor is self.owner else {}

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or missed:
            return
        marked: set[str] = set()
        for ctx in damage_contexts:
            target = ctx.target
            if (ctx.cancelled or not present(target) or target.unit_id in marked
                    or target.direct_effects_blocked()):
                continue
            marked.add(target.unit_id)
            target.add_status(SnakeCounterStatus(), source=actor)
            battle.log_public_event(f"{target.name} 被大蛇毒牙放置1个毒蛇计数点。",
                                    source=actor, target=target)


class GreatSnake(AbstractHero):
    hero_code = "great_snake_r286"
    hero_name = "大蛇"
    role = "召唤物"
    attribute = "水"
    race = "兽"
    level = 1
    base_stats = Stats(attack=4, defense=4, speed=4, attack_range=1, mana=0)
    stat_minimums = {"mana": 0.0}
    raw_skill_text = ""
    raw_trait_text = "占2×2；普攻破魔并放置长期毒蛇计数点"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.set_footprint_offsets(_BIG_SNAKE_BODY)

    def build_traits(self) -> list[Trait]:
        return [GreatSnakeBite()]

    def build_skills(self) -> list[Skill]:
        return []


class SnakeTurnPoint(Trait):
    def __init__(self) -> None:
        super().__init__("蛇神聚点", "每个本人行动回合开始时得到1个长期毒蛇计数点。")

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if present(owner):
            owner.add_status(SnakeCounterStatus(), source=owner)
            battle.log_public_event(f"{owner.name} 本人回合开始，得到1个毒蛇计数点。",
                                    source=owner, target=owner)


class ShortSnakeMarsh(PoisonMarsh):
    """The named short weather uses Poison Marsh's settled effects."""

    def __init__(self) -> None:
        super().__init__()
        self.name = "毒蛇沼泽"
        self.description = "与剧毒沼泽同效果；持续至下一全局英雄回合结束。"
        self.duration = 2

    def merge_into_existing(self, battle: Battle, existing_effects: list[Any]) -> bool:
        # A temporary snake marsh must not shorten a permanent Poison Marsh.
        return False


class SnakePointGuard(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("蛇点保命", "可能扣血时可去掉本人1个毒蛇计数点，使该次伤害无效并制造短期毒蛇沼泽。")

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.target is not owner or ctx.raw_damage is None
                or ctx.raw_damage <= 0 or not _points(owner)):
            return
        if direct_scoring():
            if ctx.raw_damage >= max(owner.current_hp, 0.25):
                ctx.complete_block_chance = 1.0
                ctx.complete_block_label = self.name
            return
        choice = battle.optional_position_choice(
            owner, ["use"], action_name="蛇点保命：消耗1点取消本次伤害？",
            kind="optional_skill_use",
            choice_context={"snake_point_guard": owner.unit_id,
                            "pending_damage": ctx.raw_damage},
        )
        if choice != "use" or not _spend_points(battle, owner, 1):
            return
        ctx.raw_damage = 0.0
        ctx.modifier_receipts.add("snake_point_guard")
        battle.add_field_effect(ShortSnakeMarsh(), source=owner)
        battle.log_public_event(f"{owner.name} 消耗1个毒蛇计数点，使本次伤害无效并制造毒蛇沼泽。",
                                source=owner, target=owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if actor is not self.owner or context.get("snake_point_guard") != actor.unit_id:
            return None
        if choice == "decline":
            return 0.0
        damage = float(context.get("pending_damage") or 0.0)
        lethal = damage >= actor.current_hp
        return (120.0 if lethal else damage * 80.0 - (30.0 if snake_counters(actor) <= 1 else 14.0))


class BlackSnakeDisease(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("black_snake_disease", "黑蛇病",
                         "每本人轮一次；消耗本人1个蛇点，全场敌军按各自身上的蛇点数承受破魔技能伤。",
                         max_uses_per_turn=1, target_mode="self")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.effect_units(battle.enemy_units(actor.player_id)) if present(unit)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not snake_counters(actor):
            return False, "黑蛇病须先消耗本人1个毒蛇计数点。"
        return (True, "") if self.targets(battle, actor) else (False, "场上没有敌军。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets
                                             for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        # Each recipient gets a separate followup with its own reaction window.
        return []

    @staticmethod
    def _resolve_hit(battle: Battle, actor: Unit, queued: Any) -> None:
        target = battle.units.get(queued.target_unit_ids[0]) if queued.target_unit_ids else None
        if not present(target) or target.player_id == actor.player_id:
            return
        power = snake_counters(target)
        if power <= 0:
            return
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=power, is_skill=True,
            ignore_shield=True, action_name="黑蛇病",
            tags={"skill", "black_snake_disease"},
        ))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not _spend_points(battle, actor, 1):
            battle.log_public_event(f"{actor.name} 的蛇点不足，黑蛇病未生效。", source=actor)
            return
        for target in self.targets(battle, actor):
            if snake_counters(target) <= 0:
                continue
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"黑蛇病：{target.name}",
                effect_code="black_snake_disease_hit", target_units=[target],
                target_cells=battle.unit_cells(target), include_cell_units=False,
                payload={"ignore_shield": True}, effect_resolver=self._resolve_hit,
            )

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        value = 0.0
        for unit in self.targets(battle, actor):
            if not snake_counters(unit) or unit.magic_immunity:
                continue
            damage = max(0.0, battle.damage_rule.calculate_damage(
                snake_counters(unit), unit.stat("defense")))
            value += damage * 95.0
            if damage >= unit.current_hp:
                value += 300.0
        return value - (38.0 if snake_counters(actor) <= 2 else 18.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class SummonGreatSnake(Skill):
    public_summon_type = GreatSnake
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    summons_units_on_use = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("summon_great_snake", "大蛇",
                         "消耗本人3个蛇点，在本体周围召唤一只2×2大蛇。", target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        return _adjacent_anchors(battle, actor, GreatSnake(actor.player_id))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if snake_counters(actor) < 3:
            return False, "大蛇需要本人3个毒蛇计数点。"
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "周围没有完整的2×2召唤位置。"
        if payload and ("x" in payload or "y" in payload):
            try:
                if payload_position(payload) not in cells:
                    return False, "大蛇落格不合法。"
            except (ActionError, TypeError, ValueError):
                return False, "大蛇落格不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError("大蛇落格不合法。")
        return [cell]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        except (ActionError, TypeError, ValueError):
            return -1000.0
        enemy_distance = min((battle.unit_distance_to_cell(unit, cell)
                              for unit in battle.enemy_units(actor.player_id) if present(unit)), default=10)
        reserve = 24.0 if snake_counters(actor) == 3 and actor.current_hp < 0.5 else 0.0
        return 90.0 + max(0, 5 - enemy_distance) * 9.0 - reserve

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        except (ActionError, TypeError, ValueError):
            battle.log_public_event(f"{actor.name} 的大蛇召唤格已失效。", source=actor)
            return
        if not _spend_points(battle, actor, 3):
            return
        battle.summon_unit(GreatSnake(actor.player_id), cell, summoner=actor)


class SnakeRebirth(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    summons_units_on_use = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("snake_rebirth", "复生",
                         "消耗本人5个蛇点，满状态召回一名己方已毁的毒蛇武将。", target_mode="cell")

    def candidates(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.destroyed_units
                if not unit.alive and not unit.banished and unit.unit_id not in battle.units
                and unit.player_id == actor.player_id and snake_named(unit)
                and not unit.is_summon and not unit.is_clone
                and battle.unit_entry_allowed(unit)[0]]

    def choices(self, battle: Battle, actor: Unit) -> list[tuple[Unit, Position]]:
        return [(unit, cell) for unit in self.candidates(battle, actor)
                for cell in _adjacent_anchors(battle, actor, unit)]

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[Unit, Position]:
        unit_id = str(payload.get("revive_unit_id") or "")
        cell = payload_position(payload)
        for unit, available in self.choices(battle, actor):
            if unit.unit_id == unit_id and available == cell:
                return unit, cell
        raise ActionError("请选择己方战死毒蛇武将及合法回场格。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if snake_counters(actor) < 5:
            return False, "复生需要本人5个毒蛇计数点。"
        if not self.choices(battle, actor):
            return False, "没有可召回的己方毒蛇武将或合法落格。"
        if payload and ("revive_unit_id" in payload or "x" in payload or "y" in payload):
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        candidates = [{"id": unit.unit_id, "name": unit.name,
                       "cells": positions_to_dict(_adjacent_anchors(battle, actor, unit))}
                      for unit in self.candidates(battle, actor)]
        cells = list(dict.fromkeys(cell for candidate in candidates
                                   for item in candidate["cells"]
                                   for cell in [Position(item["x"], item["y"])]))
        return {"cells": positions_to_dict(cells), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "revive_unit_cell", "candidates": candidates}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [self.selected(battle, actor, payload)[1]]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "revive_unit_id": unit.unit_id, "x": cell.x, "y": cell.y}
                for unit, cell in self.choices(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target, _ = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        return 90.0 + target.level * 18.0 + target.stat("attack") * 10.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, cell = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            battle.log_public_event(f"{actor.name} 的复生对象或落格已失效。", source=actor)
            return
        if not _spend_points(battle, actor, 5):
            return
        for status in list(target.statuses):
            if status.duration is not None:
                target.remove_status(status, battle)
        target.alive = True
        target.banished = False
        target.current_hp = target.max_health
        target.current_mana = target.max_mana()
        target.turn_ready = False
        target.can_act_on_entry_turn = False
        target.move_used = False
        target.normal_move_actions_used = 0
        target.normal_move_steps_used = 0
        target.attacks_used = 0
        target.performed_active_skill = False
        target.moved_this_turn = False
        target.actions_taken_this_turn = []
        battle.add_unit(target, cell)
        battle.destroyed_units = [unit for unit in battle.destroyed_units
                                  if unit.unit_id != target.unit_id]
        battle.notify_destroyed_hero_count_changed()
        battle.log_public_event(f"{actor.name} 使 {target.name} 满状态复生。", source=actor, target=target)


class SnakeLegacy(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True
    summons_units_on_use = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("snake_legacy", "毒蛇遗产",
                         "每3本人轮一次；按全场各被蛇点标记敌军的点数，在其周围尽量召唤2×2大蛇。",
                         cooldown_turns=3, target_mode="self")

    def marked_enemies(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if present(unit) and snake_counters(unit) > 0]

    def positions(self, battle: Battle, actor: Unit, target: Unit) -> list[Position]:
        return _adjacent_anchors(battle, target, GreatSnake(actor.player_id))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not any(self.positions(battle, actor, unit) for unit in self.marked_enemies(battle, actor)):
            return False, "没有带蛇点敌军周围可容纳2×2大蛇的落格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.marked_enemies(battle, actor)
        anchors = list(dict.fromkeys(cell for unit in targets
                                     for cell in self.positions(battle, actor, unit)))
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": positions_to_dict(anchors), "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        estimated = sum(min(snake_counters(unit), len(self.positions(battle, actor, unit)))
                        for unit in self.marked_enemies(battle, actor))
        return 58.0 * min(estimated, 5) - 25.0 if estimated else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if actor is not self.owner or context.get("snake_legacy") != actor.unit_id:
            return None
        if choice == "decline":
            return -1000.0
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return -1000.0
        target = battle.units.get(str(context.get("target_unit_id") or ""))
        if target is None or target.position is None:
            return -1000.0
        return 40.0 - battle.unit_distance_to_cell(target, Position(x, y)) * 3.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        plan = [(unit.unit_id, snake_counters(unit))
                for unit in self.marked_enemies(battle, actor)]
        for unit_id, count in plan:
            target = battle.units.get(unit_id)
            if not present(target) or target.player_id == actor.player_id:
                continue
            for _ in range(count):
                positions = self.positions(battle, actor, target)
                if not positions:
                    break
                options = [f"{cell.x},{cell.y}" for cell in positions]
                choice = battle.optional_position_choice(
                    actor, options, action_name=f"毒蛇遗产：在{target.name}周围选大蛇落格",
                    kind="required_placement",
                    choice_context={"snake_legacy": actor.unit_id,
                                    "target_unit_id": target.unit_id,
                                    "placement_cells": positions_to_dict(positions)},
                )
                if choice not in options:
                    continue
                cell = positions[options.index(choice)]
                if cell not in self.positions(battle, actor, target):
                    continue
                battle.summon_unit(GreatSnake(actor.player_id), cell, summoner=actor)
