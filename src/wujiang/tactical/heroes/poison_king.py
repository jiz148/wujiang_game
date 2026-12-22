"""R092 毒王: attached leeches, venom marks, and end-turn poison."""

from __future__ import annotations

from itertools import combinations
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, Skill, Stats, StatusEffect,
    Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, payload_cells, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS, square_around_cells
from wujiang.tactical.heroes.snake_king import VenomCounterStatus, present, venom_counters


class LeechAttachment(StatusEffect):
    """The leech remains a unit; attachment changes position and movement only."""

    prevents_movement = True

    def __init__(self, carrier_id: str) -> None:
        super().__init__("水蛭附身", "随载体移动；不能被选中，魔免、物免；仍可攻击和施法，但不能自行移动。")
        self.carrier_id = carrier_id
        self.last_carrier_position: Position | None = None

    def bind(self, owner: Unit) -> "LeechAttachment":
        super().bind(owner)
        owner.attached_to_unit_id = self.carrier_id
        return self

    def carrier(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.carrier_id)
        return unit if unit is not None and unit.alive else None

    def sync_linked_state(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or not owner.alive:
            return
        carrier = self.carrier(battle)
        if carrier is None:
            owner.remove_status(self, battle)
            return
        position = getattr(carrier, "_resolution_actual_position", carrier.position)
        if position is not None:
            self.last_carrier_position = position
            if not hasattr(owner, "_resolution_actual_position"):
                owner.position = position
        owner.banished = carrier.banished
        owner.banish_turns_remaining = carrier.banish_turns_remaining
        owner.banish_return_position = self.last_carrier_position

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        if ctx.unit.unit_id == self.carrier_id and not ctx.cancelled:
            self.sync_linked_state(battle)

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if destroyed_unit.unit_id == self.carrier_id and self.owner is not None:
            self.owner.remove_status(self, battle)

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        owner.__dict__.pop("attached_to_unit_id", None)
        if not owner.alive:
            return
        carrier = battle.units.get(self.carrier_id)
        origin = ((carrier.position if carrier and carrier.position is not None else None)
                  or getattr(carrier, "last_position", None)
                  or self.last_carrier_position or owner.position)
        if origin is None:
            return
        owner.banish_return_position = origin
        options = battle.respawn_options_for(owner)
        if options:
            owner.position, owner.banished = options[0], False
        else:
            owner.position, owner.banished = origin, True
            battle.log_public_event(f"{owner.name} 解除附身后等待合法落格。", source=owner)

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["carrier_id"] = self.carrier_id
        return data


class LeechAttachSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("leech_attach", "水蛭附身",
                         "每本人轮一次；破魔，附在范内一个单位身上，随后随其移动。",
                         max_uses_per_turn=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        current = getattr(actor, "attached_to_unit_id", None)
        return [unit for unit in battle.all_units()
                if unit is not actor and unit.unit_id != current and present(unit)
                and not getattr(unit, "is_terrain", False)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        candidates = self.targets(battle, actor)
        if not candidates:
            return False, "水蛭周围没有可附身对象。"
        if payload and payload.get("target_unit_id"):
            target = battle.units.get(str(payload["target_unit_id"]))
            if target not in candidates:
                return False, "不是可附身对象。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for target in targets
                                             for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        if target.player_id != actor.player_id:
            return 98.0 + min(3.0, target.stat("attack")) * 5.0
        nearby_enemy = any(present(enemy) and battle.distance_between_units(target, enemy) <= 2
                           for enemy in battle.enemy_units(actor.player_id))
        return 55.0 if nearby_enemy else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            battle.log_public_event(f"{actor.name} 的附身对象已不在有效范围内。", source=actor)
            return
        recipient = battle.effect_recipient(target)
        ctx = battle.validate_target(actor, recipient, action_name=self.name,
                                     is_skill=True, is_hostile=recipient.player_id != actor.player_id,
                                     ignore_shield=True,
                                     tags={"skill", self.code})
        if ctx.cancelled:
            battle.log_public_event(ctx.reason, source=actor, target=recipient)
            return
        if recipient.player_id != actor.player_id and recipient.total_shields():
            recipient.consume_one_shield()
        old = actor.get_status("水蛭附身")
        if old is not None:
            actor.remove_status(old, battle)
        attached = LeechAttachment(recipient.unit_id)
        actor.add_status(attached, source=actor)
        attached.sync_linked_state(battle)
        battle.log_public_event(f"{actor.name} 附身于 {recipient.name}，随其移动。",
                                source=actor, target=recipient)


class LeechAttachedImmunity(Trait):
    def __init__(self) -> None:
        super().__init__("水蛭附身免疫", "仅附身期间免疫魔法和物理伤害。")

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner and unit.get_status("水蛭附身") is not None


class PoisonKingLeech(AbstractHero):
    hero_code = "poison_king_leech"
    hero_name = "水蛭"
    role = "召唤物"
    attribute = "水"
    race = "水蛭"
    level = 1
    base_stats = Stats(attack=2, defense=1, speed=3, attack_range=1, mana=0)
    stat_minimums = {"mana": 0.0}
    raw_skill_text = "水蛭附身（一回合一次；破魔）"
    raw_trait_text = "附身后随载体移动；不能被选中；无敌；可攻击或施法；不可独立移动"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return [LeechAttachSkill()]

    def build_traits(self) -> list[Trait]:
        return [LeechAttachedImmunity()]


class SummonLeechesSkill(Skill):
    public_summon_type = PoisonKingLeech
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    summons_units_on_use = True

    def __init__(self) -> None:
        super().__init__("summon_leeches", "召唤水蛭*5",
                         "费0.5魔，在身边最多五个不同合法格各召一只水蛭。",
                         mana_cost=0.5, target_mode="cell")

    def available_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        leech = PoisonKingLeech(actor.player_id)
        body = set(battle.unit_cells(actor))
        return sorted((cell for cell in square_around_cells(battle, body, 1)
                       if cell not in body and battle.can_place_unit(leech, cell)),
                      key=lambda cell: (cell.y, cell.x))

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        selected = payload_cells(payload)
        legal = set(self.available_cells(battle, actor))
        count = min(5, len(legal))
        if (len(selected) != count or len(set(selected)) != len(selected)
                or any(cell not in legal for cell in selected)):
            raise ActionError(f"请选择{count}个不同的合法水蛭落格。")
        return selected

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.available_cells(battle, actor):
            return False, "周围没有水蛭落格。"
        if payload and "cells" in payload:
            try:
                self.selected_cells(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.available_cells(battle, actor)
        return {"cells": positions_to_dict(cells), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "pattern_cells", "patterns": [],
                              "ordered": False, "required_cells": min(5, len(cells))}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_leech_cells": positions_to_dict(self.selected_cells(battle, actor, payload))}

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_cells(battle, actor, payload)
        except ActionError:
            return -1000.0
        current = sum(1 for unit in battle.all_units()
                      if unit.hero_code == PoisonKingLeech.hero_code
                      and unit.summoner_id == actor.unit_id and present(unit))
        if current >= 5:
            return -1000.0
        useful = sum(any(present(enemy) and battle.unit_distance_to_cell(enemy, cell) <= 3
                         for enemy in battle.enemy_units(actor.player_id)) for cell in cells)
        return max(0.0, len(cells) * 35.0 + useful * 11.0 - current * 45.0 - 20.0)

    def _ai_selections(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        cells = self.available_cells(battle, actor)
        count = min(5, len(cells))
        if not count:
            return []
        ranked = sorted(combinations(cells, count),
                        key=lambda group: self.ai_payload_value(
                            battle, actor, {"cells": positions_to_dict(group)}), reverse=True)
        return [list(group) for group in ranked[:4]]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(group)} for group in self._ai_selections(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = (battle.payload_positions(payload, "declared_leech_cells")
                 if "declared_leech_cells" in payload else self.selected_cells(battle, actor, payload))
        count = 0
        for cell in cells:
            leech = PoisonKingLeech(actor.player_id)
            if battle.can_place_unit(leech, cell):
                battle.summon_unit(leech, cell, summoner=actor)
                count += 1
        battle.log_public_event(f"{actor.name} 召出{count}只水蛭。", source=actor)


class ToxicLiquidSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("toxic_liquid", "毒性液体",
                         "费1魔、每本人轮一次；从范内起点向一个方向延伸最多七格，无伤害，破魔并给实际命中者1剧毒点。",
                         mana_cost=1, max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        patterns: list[list[Position]] = []
        seen: set[tuple[tuple[int, int], ...]] = set()
        for start in battle.cells_within_distance(actor, actor.targeting_range()):
            for dx, dy in ALL_DIRECTIONS:
                cells: list[Position] = []
                for step in range(7):
                    cell = start.offset(dx * step, dy * step)
                    if not battle.in_bounds(cell):
                        break
                    cells.append(cell)
                key = tuple(sorted((cell.x, cell.y) for cell in cells))
                if cells and key not in seen:
                    seen.add(key)
                    patterns.append(cells)
        return patterns

    def cells(self, battle: Battle, actor: Unit,
              payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_toxic_cells")
        if declared:
            return declared
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "范内没有可选的毒性液体落区。"
        if payload is not None and "cells" in payload:
            try:
                self.cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return list(battle.effect_units_at_cells(self.cells(battle, actor, payload), ignore=actor))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_toxic_cells": positions_to_dict(self.cells(battle, actor, payload))}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = sorted(self.patterns(battle, actor),
                        key=lambda cells: self._value_for_cells(battle, actor, cells),
                        reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in ranked[:12]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        return self._value_for_cells(battle, actor, cells)

    def _value_for_cells(self, battle: Battle, actor: Unit,
                         cells: list[Position]) -> float:
        value = -18.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if not present(target) or target.magic_immunity:
                continue
            effect = 45.0 + min(4, venom_counters(target)) * 9.0
            value += effect if target.player_id != actor.player_id else -effect * 1.4
        return value if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in battle.effect_units_at_cells(self.cells(battle, actor, payload), ignore=actor):
            if not present(target):
                continue
            recipient = battle.effect_recipient(target)
            ctx = battle.validate_target(
                actor, recipient, action_name=self.name, is_skill=True,
                is_hostile=recipient.player_id != actor.player_id,
                ignore_shield=True,
                tags={"skill", self.code, "venom_counter"})
            if ctx.cancelled:
                battle.log_public_event(ctx.reason, source=actor, target=recipient)
                continue
            if recipient.player_id != actor.player_id and recipient.total_shields():
                recipient.consume_one_shield()
            recipient.add_status(VenomCounterStatus(), source=actor)
            battle.log_public_event(f"{recipient.name} 获得1个剧毒计数点。",
                                    source=actor, target=recipient)


class PoisonReturnStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("剧毒回归", "永久速+5、每本人轮普攻最多9次、不能召唤；本体普攻命中放剧毒点。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 5 if stat_name == "speed" else value

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return max(value, 9)

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and getattr(skill, "summons_units_on_use", False):
            return True, "剧毒回归期间不能召唤单位。"
        return False, ""

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.source is not self.owner or ctx.is_skill or ctx.cancelled
                or ctx.actual_damage <= 0 or "attack" not in ctx.tags
                or not present(ctx.target)):
            return
        ctx.target.add_status(VenomCounterStatus(), source=self.owner)
        battle.log_public_event(f"{ctx.target.name} 被剧毒回归的普攻命中，获得1个剧毒计数点。",
                                source=self.owner, target=ctx.target)


class PoisonReturnSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("poison_return", "剧毒回归",
                         "大招：本场一次，永久速+5、普攻最多9次；不能召唤，本体普攻命中铺剧毒点。",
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
        if actor.get_status("剧毒回归") is not None:
            return -1000.0
        summon = actor.get_skill("summon_leeches")
        if (isinstance(summon, SummonLeechesSkill) and summon.uses_this_battle == 0
                and summon.can_use(battle, actor)[0]
                and summon.available_cells(battle, actor)):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if present(unit)]
        if not enemies:
            return -1000.0
        return 185.0 + 10.0 * min(3, len(enemies))

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.get_status("剧毒回归") is None:
            actor.add_status(PoisonReturnStatus(), source=actor)
            battle.log_public_event(f"{actor.name} 发动剧毒回归，速+5并取得九连击。", source=actor)


def _poison_tick(battle: Battle, actor: Unit, queued: Any) -> None:
    target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
    if not present(target):
        return
    points = venom_counters(target)
    for _ in range(points):
        if not present(target):
            break
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=1, is_skill=True,
            action_name="剧毒回合末伤害", tags={"skill", "poison_king_turn_venom"},
        ))


class PoisonKingVenomEnd(Trait):
    def __init__(self) -> None:
        super().__init__("剧毒轮末", "行动武将及其本轮召唤物在该轮末，每个剧毒计数点单独按攻1结算一次伤害。")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if not present(owner):
            return
        hero = battle.current_turn_unit()
        if hero is None:
            return
        for target in battle.current_turn_bundle_units():
            if target is not hero and not target.is_summon:
                continue
            points = venom_counters(target)
            if not present(target) or not points:
                continue
            battle.queue_skill_effect_action(
                actor=owner, display_name="剧毒回合末伤害", effect_code="poison_king_turn_venom",
                target_units=[target], include_cell_units=False,
                payload={"target_unit_id": target.unit_id, "venom_points": points, "attack_power": 1},
                hostile=target.player_id != owner.player_id,
                effect_resolver=_poison_tick,
            )

