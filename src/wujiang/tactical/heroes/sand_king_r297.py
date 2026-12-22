"""R297 沙王: forced paths, persistent sand, marks and death reprisal."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, QueuedAction,
    Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    is_mana_drain_immune, match_payload_pattern, pattern_selection_preview,
    payload_target_unit, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.electric_wind import front_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect
from wujiang.tactical.heroes.mechanics.next_five_geometry import (
    position_key, square_around_cells,
)
from wujiang.tactical.heroes.mechanics.sandstorm import apply_local_sandstorm_end


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _aura_targets(battle: Battle, owner: Unit) -> list[Unit]:
    cells = {(cell.x, cell.y) for cell in square_around_cells(
        battle, battle.unit_cells(owner), radius=5)}
    return [unit for unit in battle.effect_units(battle.enemy_units(owner.player_id))
            if _present(unit) and not unit.is_summon and not unit.is_clone
            and any((cell.x, cell.y) in cells for cell in battle.unit_cells(unit))]


def _resolve_sand_king_drain(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("sand_king_drain_target_id") or ""))
    from_flow = bool(queued.payload.get("sand_king_flow"))
    flow_cells = set(battle.payload_positions(queued.payload, "sand_king_flow_cells")) if from_flow else set()
    if not _present(actor) or not _present(target) or battle.effect_recipient(target) is not target or (
        not from_flow and target not in _aura_targets(battle, actor)
    ) or (from_flow and not flow_cells.intersection(battle.unit_cells(target))):
        return
    aura = next((trait for trait in actor.traits if isinstance(trait, SandKingDrainAura)), None)
    if aura is not None:
        aura.drain_target(battle, target, from_flow=from_flow)


class SandKingDrainAura(Trait):
    """The source-row 11×11 drain fires after the owner's own turn."""

    def __init__(self) -> None:
        super().__init__("沙王周围吸魔", "每个沙王自己的回合结束，对身体周围11×11敌方武将逐个发动破魔吸魔。")
        self._processed_turn_by_target: dict[str, int] = {}

    def drain_target(self, battle: Battle, target: Unit, *, from_flow: bool = False) -> None:
        """Shared with 沙流 later, so overlapping fields never drain twice."""
        owner = self.owner
        if (not _present(owner) or not _present(target)
                or (owner.innate_traits_suppressed() and not from_flow)
                or self._processed_turn_by_target.get(target.unit_id) == battle.turn_number):
            return
        ctx = battle.validate_target(
            owner, target, action_name="虚无的沙流吸魔" if from_flow else "沙王周围吸魔", is_skill=True,
            is_hostile=True, ignore_shield=True, record_effect_on_validation=False,
        )
        if ctx.cancelled or is_mana_drain_immune(target):
            return
        self._processed_turn_by_target[target.unit_id] = battle.turn_number
        if target.total_shields() > 0:
            target.consume_one_shield()
            battle.log_public_event(f"{target.name} 的1层护盾被沙王吸魔贯穿并打碎。",
                                    source=owner, target=target)
        lost = target.drain_mana(1)
        gained = owner.gain_mana(lost)
        if lost > 0:
            battle.record_skill_effect(target)
        battle.log_public_event(
            f"{owner.name} 从 {target.name} 破魔吸取 {lost:g} 点魔，回复 {gained:g} 点魔。",
            source=owner, target=target,
        )

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if (not _present(owner) or owner.innate_traits_suppressed()
                or battle.current_turn_unit() is not owner):
            return
        for target in _aura_targets(battle, owner):
            battle.queue_skill_effect_action(
                actor=owner, display_name="沙王周围吸魔", effect_code="sand_king_drain",
                payload={"sand_king_drain_target_id": target.unit_id,
                         "ignore_shield": True},
                target_units=[target], target_cells=battle.unit_cells(target),
                include_cell_units=False, hostile=True,
                effect_resolver=_resolve_sand_king_drain,
            )


class SandKingGustWeather(BattleFieldEffect):
    weather_name = "沙尘"

    def __init__(self, owner_unit_id: str) -> None:
        super().__init__("巨蝎沙尘", "巨蝎的突风期间，本体与周围一圈为沙尘天气。")
        self.owner_unit_id = owner_unit_id

    def affected_cells(self, battle: Battle) -> list[Position]:
        owner = battle.units.get(self.owner_unit_id)
        if not _present(owner) or not owner.has_status("巨蝎的突风"):
            return []
        return square_around_cells(battle, battle.unit_cells(owner), radius=1)

    def board_marker(self, battle: Battle) -> str:
        return "沙"

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if not self.affected_cells(battle):
            battle.remove_field_effect(self)
            return
        apply_local_sandstorm_end(
            battle, {position_key(cell) for cell in self.affected_cells(battle)})


def _resolve_gust_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("gust_target_id") or ""))
    if (not _present(actor) or not _present(target) or target is actor
            or battle.distance_between_units(actor, target) > 1):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=3,
        is_skill=True, ignore_shield=True, action_name="巨蝎的突风",
        tags={"skill", "sand_king_gust", "pierce"},
    ))


class SandKingGustStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("巨蝎的突风", "3本人进攻轮末，周围其他单位受到按攻3结算的破魔技能伤害；本体及周围天气为沙尘。",
                         duration=3, tick_scope="owner_turn_end")

    def on_owner_turn_end(self, battle: Battle) -> None:
        owner = self.owner
        if _present(owner):
            for target in battle.effect_units(battle.all_units(), ignore=owner):
                if (not _present(target)
                        or battle.distance_between_units(owner, target) > 1):
                    continue
                battle.queue_skill_effect_action(
                    actor=owner, display_name="巨蝎的突风", effect_code="sand_king_gust_hit",
                    payload={"gust_target_id": target.unit_id, "ignore_shield": True},
                    target_units=[target], target_cells=battle.unit_cells(target),
                    include_cell_units=False,
                    hostile=target.player_id != owner.player_id,
                    effect_resolver=_resolve_gust_hit,
                )
        super().on_owner_turn_end(battle)

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        for effect in list(battle.field_effects):
            if isinstance(effect, SandKingGustWeather) and effect.owner_unit_id == owner.unit_id:
                battle.remove_field_effect(effect)


class SandKingGustSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("sand_king_gust", "巨蝎的突风",
                         "费0.5魔，3本人轮内本体周围为沙尘，每本人轮末对周围其他单位按攻3造成破魔伤害。",
                         mana_cost=0.5, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = square_around_cells(battle, battle.unit_cells(actor), radius=1)
        targets = [unit for unit in battle.effect_units_at_cells(cells, ignore=actor)
                   if _present(unit)]
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.has_status("巨蝎的突风"):
            return -1000.0
        value = -20.0
        for unit in battle.effect_units(battle.all_units(), ignore=actor):
            if not _present(unit):
                continue
            if battle.distance_between_units(actor, unit) > 1:
                continue
            impact = 45.0 if not unit.magic_immunity else 0.0
            value += impact if unit.player_id != actor.player_id else -impact * 1.5
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        previous = actor.get_status("巨蝎的突风")
        if previous is not None:
            actor.remove_status(previous, battle)
        actor.add_status(SandKingGustStatus(), source=actor)
        battle.add_field_effect(SandKingGustWeather(actor.unit_id))
        battle.log_public_event(f"{actor.name} 施放巨蝎的突风，周围形成3轮沙尘。", source=actor)


def _piercing_non_damage_hit(battle: Battle, actor: Unit, target: Unit,
                             action_name: str) -> bool:
    """A shield is pierced and spent; immunity and dodge still defend."""
    if target.direct_effects_blocked():
        return False
    ctx = battle.validate_target(
        actor, target, action_name=action_name, is_skill=True,
        is_hostile=target.player_id != actor.player_id, ignore_shield=True,
        resolve_defenses=False, record_effect_on_validation=False,
    )
    if ctx.cancelled:
        return False
    if target.player_id != actor.player_id and target.total_shields() > 0:
        target.consume_one_shield()
        battle.log_public_event(f"{target.name} 的1层护盾被【{action_name}】贯穿。",
                                source=actor, target=target)
    if target.player_id != actor.player_id and target.dodge_charges > 0:
        target.dodge_charges -= 1
        battle.log_public_event(f"{target.name} 闪避了【{action_name}】。",
                                source=actor, target=target)
        return False
    if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=action_name):
        return False
    battle.record_skill_effect(target)
    return True


class SandKingInducementSkill(Skill):
    """The controller chooses both the affected unit and its exact path."""

    requires_direct_unit_target_line = False
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("sand_king_inducement", "死灵的引诱",
                         "每本人轮一次；破魔。选周围11×11的单位，并在本体周围15×15内指定恰好4步合法路径。",
                         max_uses_per_turn=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        area = set(square_around_cells(battle, battle.unit_cells(actor), 5))
        return [unit for unit in battle.effect_units(battle.all_units(), ignore=actor) if _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and any(cell in area for cell in battle.unit_cells(unit))]

    def _region(self, battle: Battle, actor: Unit) -> set[Position]:
        return set(square_around_cells(battle, battle.unit_cells(actor), 7))

    def _path(self, battle: Battle, actor: Unit, target: Unit,
              payload: dict[str, Any]) -> list[Position]:
        raw = payload.get("path")
        if not isinstance(raw, list) or len(raw) != 4:
            raise ActionError("死灵的引诱须指定恰好4步路径。")
        try:
            steps = [Position(int(cell["x"]), int(cell["y"])) for cell in raw]
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("死灵的引诱路径无效。") from exc
        region = self._region(battle, actor)
        if any(any(body not in region for body in battle.unit_cells_at(target, step))
               for step in steps):
            raise ActionError("死灵的引诱路径超出15×15范围。")
        return battle.explicit_path(target, steps, max_distance=4,
                                    exact_distance=4, use_movement_cost=True)[1:]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "11×11内没有可引诱单位。"
        if payload and payload.get("target_unit_id"):
            target = battle.units.get(str(payload["target_unit_id"]))
            if target not in targets:
                return False, "引诱目标不合法。"
            try:
                self._path(battle, actor, target, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        region = self._region(battle, actor)
        return {"cells": positions_to_dict(region),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_path", "max_steps": 4,
                              "subject_label": "引诱目标", "instruction": "先选择单位，再逐格指定恰好4步路径。",
                              "candidates": [{"id": unit.unit_id, "name": unit.name,
                                              "position": unit.position.to_dict()}
                                             for unit in targets]}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target in self.targets(battle, actor) else []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        return battle.unit_cells(targets[0]) if targets else []

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return
        try:
            path = self._path(battle, actor, target, payload)
        except ActionError:
            return
        if not _piercing_non_damage_hit(battle, actor, target, self.name):
            return
        try:
            battle.move_unit(target, path[-1], path=path, max_distance=4,
                             exact_distance=4, forced=True, via_skill=True,
                             tags={"skill", self.code})
        except ActionError:
            return

    def _paths(self, battle: Battle, actor: Unit, target: Unit) -> list[list[Position]]:
        if target.position is None:
            return []
        region = self._region(battle, actor)
        found: list[list[Position]] = []

        def walk(at: Position, path: list[Position]) -> None:
            if len(found) >= 32:
                return
            if len(path) == 4:
                found.append(list(path))
                return
            for nxt in battle.neighbors(at):
                if any(cell not in region for cell in battle.unit_cells_at(target, nxt)):
                    continue
                try:
                    battle.explicit_path(target, [*path, nxt], max_distance=4,
                                         use_movement_cost=True)
                except ActionError:
                    continue
                walk(nxt, [*path, nxt])

        walk(target.position, [])
        return found

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = []
        for target in self.targets(battle, actor):
            for path in self._paths(battle, actor, target):
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": self.code, "target_unit_id": target.unit_id,
                           "path": positions_to_dict(path)}
                candidates.append((self.ai_payload_value(battle, actor, payload), payload))
        candidates.sort(key=lambda item: item[0], reverse=True)
        return [payload for score, payload in candidates[:8] if score > 0]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        try:
            path = self._path(battle, actor, target, payload)
        except ActionError:
            return -1000.0
        if target.player_id == actor.player_id:
            enemies = battle.enemy_units(actor.player_id)
            before = min((battle.distance_between_units(target, unit) for unit in enemies), default=20)
            after = min((min(step.distance_to(cell) for cell in battle.unit_cells(unit))
                         for unit in enemies for step in battle.unit_cells_at(target, path[-1])), default=20)
            return max(-20.0, (before - after) * 16.0 - 10.0)
        threat = min((cell.distance_to(body) for cell in battle.unit_cells(actor)
                      for body in battle.unit_cells_at(target, path[-1])), default=20)
        return 25.0 + max(0, 5 - threat) * 7.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class SandKingImmobileStatus(StatusEffect):
    prevents_movement = True

    def __init__(self, source_unit_id: str) -> None:
        super().__init__("虚无沙流禁移", "4本人轮不能移动或使用位移技能。",
                         duration=4, tick_scope="owner_turn_end")
        self.source_unit_id = source_unit_id

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        return ((True, "虚无沙流期间不能使用位移技能。") if skill.is_displacement_skill
                else (False, ""))


class SandKingVoidFlow(BattleFieldEffect):
    def __init__(self, owner_unit_id: str, cells: list[Position]) -> None:
        super().__init__("虚无的沙流", "固定5×5，持续4本人轮；己方轮末对范围内敌将吸魔。")
        self.owner_unit_id = owner_unit_id
        self.cells = tuple(cells)
        self.remaining_owner_turns = 4

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.cells)

    def board_marker(self, battle: Battle) -> str:
        return "流"

    def contains(self, battle: Battle, target: Unit) -> bool:
        return _present(target) and bool(set(self.cells).intersection(battle.unit_cells(target)))

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = battle.units.get(self.owner_unit_id)
        if not _present(owner):
            battle.remove_field_effect(self)
            return
        if ended_player_id == owner.player_id:
            for target in battle.effect_units(battle.enemy_units(owner.player_id)):
                if not self.contains(battle, target) or target.is_summon or target.is_clone:
                    continue
                battle.queue_skill_effect_action(
                    actor=owner, display_name="虚无的沙流吸魔", effect_code="sand_king_drain",
                    payload={"sand_king_drain_target_id": target.unit_id,
                             "sand_king_flow": True,
                             "sand_king_flow_cells": positions_to_dict(self.cells),
                             "ignore_shield": True},
                    target_units=[target], target_cells=battle.unit_cells(target),
                    include_cell_units=False, hostile=True,
                    effect_resolver=_resolve_sand_king_drain,
                )
        if battle.unit_belongs_to_current_turn(owner):
            self.remaining_owner_turns -= 1
            if self.remaining_owner_turns <= 0:
                battle.remove_field_effect(self)


class SandKingVoidFlowSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("sand_king_void_flow", "虚无的沙流",
                         "每5本人轮一次；选择身前固定5×5；破魔禁移4轮，此后己方轮末对区域敌将吸魔。",
                         cooldown_turns=5, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        body = set(battle.unit_cells(actor))
        return [cells for cells in front_rectangle_patterns(battle, actor, depth=5, width=5)
                if len(cells) == 25 and not body.intersection(cells)]

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "sand_king_flow_cells")
        return declared or match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "身前没有完整5×5区域。"
        if payload and payload.get("cells"):
            try:
                self.selected_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return pattern_selection_preview(self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        cells = self.selected_cells(battle, actor, payload)
        return [unit for unit in battle.effect_units_at_cells(cells) if _present(unit)]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.selected_cells(battle, actor, payload)
        return {"sand_king_flow_cells": positions_to_dict(cells),
                "sand_king_flow_target_ids": [unit.unit_id for unit in
                                               battle.effect_units_at_cells(cells)]}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.selected_cells(battle, actor, payload)
        battle.add_field_effect(SandKingVoidFlow(actor.unit_id, cells))
        ids = payload.get("sand_king_flow_target_ids") or [unit.unit_id for unit in
                                                            battle.effect_units_at_cells(cells)]
        for unit_id in ids:
            target = battle.units.get(str(unit_id))
            if not _present(target) or not set(cells).intersection(battle.unit_cells(target)):
                continue
            battle.queue_skill_effect_action(
                actor=actor, display_name=self.name, effect_code="sand_king_flow_hit",
                payload={"sand_king_flow_target_id": target.unit_id,
                         "ignore_shield": True}, target_units=[target],
                target_cells=battle.unit_cells(target), include_cell_units=False,
                hostile=target.player_id != actor.player_id,
                effect_resolver=self._resolve_hit,
            )

    def _resolve_hit(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(str(queued.payload.get("sand_king_flow_target_id") or ""))
        if not _present(actor) or not _present(target):
            return
        apply_piercing_status_effect(
            battle, actor, target, action_name=self.name,
            status=SandKingImmobileStatus(actor.unit_id), is_skill=True,
            cannot_evade=False,
        )

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "cells": positions_to_dict(cells)}
                for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = set(self.selected_cells(battle, actor, payload))
        except (ActionError, ValueError, TypeError):
            return -1000.0
        targets = [unit for unit in battle.effect_units(battle.enemy_units(actor.player_id))
                   if _present(unit) and cells.intersection(battle.unit_cells(unit))
                   and not unit.magic_immunity]
        return sum(50.0 + unit.current_mana * 12.0 for unit in targets) - 18.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class SandKingCounterPoint(StatusEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("沙王记数点", "沙王被非己方伤害击毁后，15×15内将遭不可连锁的破坏。")
        self.source_unit_id = source_unit_id


class SandKingSameTravelSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("sand_king_same_travel", "同旅",
                         "本场一次；无伤破魔，对命中单位放置沙王记数点。",
                         max_uses_per_battle=1, target_mode="enemy")

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = [unit for unit in battle.effect_units(battle.enemy_units(actor.player_id))
                   if _present(unit) and battle.unit_target_in_range_and_line(
                       actor, unit, actor.targeting_range())]
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        if target is None or not _present(target):
            return
        apply_piercing_status_effect(
            battle, actor, target, action_name=self.name,
            status=SandKingCounterPoint(actor.unit_id), is_skill=True,
            cannot_evade=False,
        )

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit_id}
                for unit_id in self.preview(battle, actor)["target_unit_ids"]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if (target is None or target.unit_id not in self.preview(battle, actor)["target_unit_ids"]
                or target.magic_immunity or target.has_status("沙王记数点")):
            return -1000.0
        return 35.0 + target.max_health * 4.0 + target.total_shields() * 5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class SandKingDeathReprisal(Trait):
    def __init__(self) -> None:
        super().__init__("沙王遗毁", "非己方伤害真正击毁本体后，死亡原位15×15内已标记敌将立即遭不可连锁破坏。")
        self._fatal_external_damage = False

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is ctx.target and ctx.actual_damage > 0 and not owner.alive
                and not owner.innate_traits_suppressed()):
            self._fatal_external_damage = (ctx.source is None
                                           or ctx.source.player_id != owner.player_id)

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        owner = self.owner
        if (destroyed_unit is not owner or owner is None or not self._fatal_external_damage
                or not owner.last_destroyed_cells):
            return
        area = set(square_around_cells(battle, owner.last_destroyed_cells, 7))
        for target in battle.effect_units(battle.all_units()):
            if (not _present(target) or target.is_summon or target.is_clone
                    or not area.intersection(battle.unit_cells(target))
                    or not any(isinstance(status, SandKingCounterPoint)
                               and status.source_unit_id == owner.unit_id
                               for status in target.statuses)):
                continue
            ctx = battle.validate_target(
                owner, target, action_name="沙王遗毁", is_skill=True, is_hostile=True,
                record_effect_on_validation=False,
            )
            if ctx.cancelled:
                continue
            target.current_hp = 0
            target.alive = False
            target._destroying_source_unit_id = owner.unit_id
            battle.log_public_event(f"{target.name} 因沙王记数点被遗毁破坏。",
                                    source=owner, target=target)
