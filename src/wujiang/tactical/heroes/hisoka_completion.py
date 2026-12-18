"""R156 answered mechanics: thread paths, Naraka trap, mirage, and off-turn play."""

from __future__ import annotations

from copy import copy
from copy import deepcopy
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, QueuedAction,
    Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.base import build_unit_id
from wujiang.tactical.heroes.ai_policy import AIReactionScoreContext
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.hisoka_r156 import HisokaControlSkill, _present
from wujiang.tactical.heroes.mechanics.clone_split import CloneHealthLinkStatus, maybe_swap_new_clones


def _copy_bound_component(component: Any) -> Any:
    replica = copy(component)
    replica.__dict__ = deepcopy({key: value for key, value in component.__dict__.items()
                                 if key != "owner"})
    return replica


class HisokaThreadSkill(HisokaControlSkill):
    """The caster declares a unit and the exact three-step ordinary path."""

    def __init__(self) -> None:
        super().__init__("hisoka_thread", "牵线",
                         "每本人轮一次；无伤命中后，西索指定被击中者恰好3步普通合法路径。",
                         max_uses_per_turn=1, target_mode="unit")

    def _path(self, battle: Battle, target: Unit,
              payload: dict[str, Any]) -> list[Position]:
        raw = payload.get("path")
        if not isinstance(raw, list) or len(raw) != 3:
            raise ActionError("牵线须指定恰好3步路径。")
        try:
            steps = [Position(int(item["x"]), int(item["y"])) for item in raw]
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("牵线路径格式无效。") from exc
        return battle.explicit_path(target, steps, max_distance=3,
                                    exact_distance=3, use_movement_cost=True)[1:]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("target_unit_id") and payload.get("path") is not None:
            try:
                self._path(battle, self.selected(battle, actor, payload), payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(Position(x, y)
                                           for x in range(battle.width) for y in range(battle.height)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_path", "max_steps": 3,
                              "subject_label": "牵线目标", "instruction": "先选单位，再逐格指定恰好3步路径。",
                              "candidates": [{"id": unit.unit_id, "name": unit.name,
                                              "position": unit.position.to_dict()}
                                             for unit in targets]}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        target = self.selected(battle, actor, payload)
        return battle.unit_cells(target)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target = self.selected(battle, actor, payload)
            path = self._path(battle, target, payload)
        except ActionError:
            return  # A reaction can block the declared route; the paid skill remains spent.
        hit = battle.validate_target(actor, target, action_name=self.name,
                                     is_skill=True, is_hostile=target.player_id != actor.player_id,
                                     tags={"skill", self.code})
        if hit.cancelled:
            return
        try:
            battle.move_unit(hit.target, path[-1], path=path,
                             max_distance=3, exact_distance=3,
                             forced=True, via_skill=True, tags={"skill", self.code})
        except ActionError:
            return

    def _paths(self, battle: Battle, target: Unit) -> list[list[Position]]:
        if target.position is None:
            return []
        result: list[list[Position]] = []

        def walk(at: Position, path: list[Position]) -> None:
            if len(result) >= 24:
                return
            if len(path) == 3:
                result.append(list(path))
                return
            for step in battle.neighbors(at):
                try:
                    battle.explicit_path(target, [*path, step], max_distance=3,
                                         use_movement_cost=True)
                except ActionError:
                    continue
                walk(step, [*path, step])

        walk(target.position, [])
        return result

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = []
        for target in self.targets(battle, actor):
            if target.player_id == actor.player_id:
                continue
            for path in self._paths(battle, target):
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": self.code, "target_unit_id": target.unit_id,
                           "path": positions_to_dict(path)}
                candidates.append((self.ai_payload_value(battle, actor, payload), payload))
        candidates.sort(key=lambda item: item[0], reverse=True)
        return [payload for score, payload in candidates[:8] if score > 0]

    def ai_empty_payload_filter_reason(self, context: Any,
                                       preview_patterns: list[Any]) -> str | None:
        del preview_patterns
        return ("no_profitable_exact_three_step_path"
                if not self.ai_payload_candidates(context.battle, context.actor, context.action)
                else None)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target = self.selected(battle, actor, payload)
            path = self._path(battle, target, payload)
        except ActionError:
            return -1000.0
        if target.magic_immunity or target.skill_non_damage_effects_blocked():
            return -1000.0
        before = battle.distance_between_units(actor, target)
        after = min((body.distance_to(cell) for body in battle.unit_cells(actor)
                     for cell in battle.unit_cells_at(target, path[-1])), default=before)
        return (before - after) * 15.0 + 15.0 - target.total_shields() * 12.0


class HisokaNarakaBind(StatusEffect):
    prevents_movement = True

    def __init__(self) -> None:
        super().__init__("奈落禁移", "直到下个本人回合开始前不能移动或用位移技能。",
                         duration=1, tick_scope="owner_turn_start")

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        return ((True, "奈落陷阱禁用位移技能。") if skill.is_displacement_skill
                else (False, ""))


class HisokaTrapSource(AbstractHero):
    hero_code = "hisoka_naraka_trap_source"
    hero_name = "奈落陷阱"
    base_stats = Stats(attack=1, defense=1, speed=1, attack_range=1, mana=0)

    def __init__(self, owner: Unit, serial: int, *, unit_id: str | None = None) -> None:
        self.hero_name = "奈落陷阱"
        super().__init__(owner.player_id, unit_id=unit_id or f"{owner.unit_id}:naraka:{serial}", is_summon=True)
        self.is_terrain = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []


def _resolve_naraka_hit(battle: Battle, source: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("naraka_target_id") or ""))
    cell = battle.payload_positions(queued.payload, "naraka_cell")
    if not _present(target) or not cell or not set(cell).intersection(battle.unit_cells(target)):
        return
    owner = battle.units.get(str(queued.payload.get("naraka_owner_id") or ""))
    trap = next((effect for effect in battle.field_effects
                 if isinstance(effect, HisokaNarakaTrap)
                 and effect.trap_source.unit_id == queued.payload.get("naraka_source_id")), None)
    source_unit = trap.trap_source if trap is not None else HisokaTrapSource(
        source, int(queued.payload.get("naraka_serial") or 0),
        unit_id=queued.payload.get("naraka_source_id"))
    attack = owner.stat("attack") if _present(owner) else float(queued.payload.get("naraka_attack") or 0)
    ctx = battle.resolve_damage(DamageContext(
        source=source_unit, target=target, attack_power=attack,
        is_skill=True, from_field_effect=True,
        action_name="奈落陷阱", ignore_shield=True,
        tags={"skill", "trap", "hisoka_naraka"},
    ))
    if not ctx.cancelled and _present(target):
        target.add_status(HisokaNarakaBind(), source=source_unit)


class HisokaNarakaTrap(BattleFieldEffect):
    def __init__(self, owner: Unit, cell: Position, serial: int) -> None:
        super().__init__("奈落陷阱", "西索本人回合结束时，对停留格上的单位造成以西索当前攻计算的破魔技能伤并禁移；触发后消失。")
        self.owner_unit_id = owner.unit_id
        self.player_id = owner.player_id
        self.cell = cell
        self.serial = serial
        self.attack_at_placement = owner.stat("attack")
        self.trap_source = HisokaTrapSource(owner, serial)

    def affected_cells(self, battle: Battle) -> list[Position]:
        return [self.cell]

    def board_marker(self, battle: Battle) -> str:
        return "陷"

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if battle.current_turn_slot_unit_id() != self.owner_unit_id:
            return
        targets = [unit for unit in battle.effect_units_at_cells([self.cell]) if _present(unit)]
        if not targets:
            return
        for target in targets:
            owner = battle.units.get(self.owner_unit_id)
            actor = owner or next((unit for unit in battle.player_units(self.player_id)
                                   if _present(unit)), self.trap_source)
            battle.queue_skill_effect_action(
                actor=actor, display_name="奈落陷阱",
                effect_code="hisoka_naraka_hit",
                payload={"naraka_target_id": target.unit_id,
                         "naraka_cell": [self.cell.to_dict()],
                         "naraka_owner_id": self.owner_unit_id,
                         "naraka_source_id": self.trap_source.unit_id,
                         "naraka_serial": self.serial,
                         "naraka_attack": self.attack_at_placement,
                         "attack_power": owner.stat("attack") if _present(owner) else self.attack_at_placement,
                         "ignore_shield": True},
                target_units=[target], target_cells=[self.cell],
                include_cell_units=False,
                hostile=target.player_id != self.player_id,
                effect_resolver=_resolve_naraka_hit,
            )
        battle.remove_field_effect(self)


class HisokaNarakaSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hisoka_naraka", "奈落",
                         "每本人轮一次；当前范内空格布陷阱；己方轮末以西索当前攻造成陷阱来源的破魔伤及暂时禁移。",
                         max_uses_per_turn=1, target_mode="cell")

    def legal_cells(self, battle: Battle, actor: Unit, *, observer_view: bool = True) -> list[Position]:
        return [cell for cell in battle.cells_within_distance(actor, actor.targeting_range())
                if not any(not observer_view or unit.player_id == actor.player_id
                           or battle.unit_can_be_selected(unit, actor=actor)[0]
                           for unit in battle.units_at(cell))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.legal_cells(battle, actor)
        if not cells:
            return False, "当前范内没有空格可放陷阱。"
        if payload and payload.get("x") is not None and payload_position(payload) not in self.legal_cells(
                battle, actor, observer_view=False):
            return False, "奈落须放在当前范内空格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.legal_cells(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.legal_cells(battle, actor, observer_view=False):
            return
        serial = sum(isinstance(effect, HisokaNarakaTrap) for effect in battle.field_effects) + battle.turn_number
        battle.add_field_effect(HisokaNarakaTrap(actor, cell, serial))
        battle.log_public_event(f"{actor.name} 在空格布下奈落陷阱。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = sorted(self.legal_cells(battle, actor),
                        key=lambda cell: self._cell_value(battle, actor, cell), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y}
                for cell in ranked[:8] if self._cell_value(battle, actor, cell) > 0]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_empty_payload_filter_reason(self, context: Any,
                                       preview_patterns: list[Any]) -> str | None:
        del preview_patterns
        return ("no_profitable_naraka_cell"
                if not self.ai_payload_candidates(context.battle, context.actor, context.action)
                else None)

    def _cell_value(self, battle: Battle, actor: Unit, cell: Position) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        distance = min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=20)
        return 50.0 - distance * 14.0

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        return self._cell_value(battle, actor, cell) if cell in self.legal_cells(battle, actor) else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class HisokaReactiveMove(Skill):
    """One ordinary-path move in each opposing hero turn's legal chain windows."""

    is_displacement_skill = True
    ai_pure_movement = True
    ai_owned_reaction_only = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    reacts_to_enemy_move = True
    reacts_to_unaffected_enemy_skill = True
    reacts_to_enemy_passive_reaction = True

    def __init__(self) -> None:
        super().__init__("hisoka_reactive_move", "西索连锁移动",
                         "每个对方英雄回合一次；在合法连锁窗口按当前速走普通合法路径。",
                         max_uses_per_turn=1, timing="instant", target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if (not _present(actor) or actor.innate_traits_suppressed()
                or battle.active_player == actor.player_id
                or actor.cannot_move or actor.cannot_normal_move):
            return []
        return battle.reachable_positions(actor, max_distance=int(actor.stat("speed")),
                                          use_movement_cost=True)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "对方回合没有合法连锁移动落格。"
        if payload and payload.get("x") is not None and payload_position(payload) not in cells:
            return False, "连锁移动落格不合法。"
        return True, ""

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok or queued_action.source_player_id == actor.player_id:
            return False, reason or "只能连锁对方动作。"
        return ((True, "") if self.destinations(battle, actor)
                else (False, "对方回合没有合法移动落格。"))

    def can_react_with_payload(self, battle: Battle, actor: Unit,
                               queued_action: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        try:
            cell = payload_position(payload or {})
        except (ActionError, KeyError, TypeError, ValueError):
            return False, "请选择连锁移动落格。"
        return ((True, "") if cell in self.destinations(battle, actor)
                else (False, "连锁移动落格不合法。"))

    def declared_reaction_landing_valid(self, battle: Battle, actor: Unit,
                                        payload: dict[str, Any]) -> bool:
        try:
            return payload_position(payload) in self.destinations(battle, actor)
        except (ActionError, KeyError, TypeError, ValueError):
            return False

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: QueuedAction) -> dict[str, Any]:
        return self.preview(battle, actor)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id,
                 "action_code": self.code, "x": cell.x, "y": cell.y}
                for cell in self.destinations(battle, actor)]

    def ai_reaction_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_reaction_payloads(context.battle, context.actor,
                                         context.queued_action, context.option)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.destinations(battle, actor):
            return -1000.0
        return self.position_value(battle, actor, cell)

    def position_value(self, battle: Battle, actor: Unit, cell: Position) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        before = min((battle.distance_between_units(actor, unit) for unit in enemies), default=20)
        after = min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=20)
        return (before - after) * 13.0 - 7.0

    def ai_reaction_score(self, context: AIReactionScoreContext) -> float:
        destination = context.destination()
        if destination is None:
            return -1000.0
        value = self.position_value(context.battle, context.actor, destination)
        if (context.actor.unit_id not in context.queued_action.target_unit_ids
                or not context.queued_action.target_cells):
            return value
        if context.destination_still_targeted(destination):
            return min(0.0, value)
        return value + context.threat(context.actor) + 18.0

    def ai_lightweight_reaction_score(self, battle: Battle, actor: Unit,
                                      queued_action: QueuedAction,
                                      payload: dict[str, Any]) -> float:
        cell = payload_position(payload)
        danger = (actor.unit_id in queued_action.target_unit_ids
                  and cell not in queued_action.target_cells)
        return (95.0 if danger else 0.0) + self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            return
        distance = int(actor.stat("speed"))
        path = battle.find_path(actor, cell, max_distance=distance,
                                use_movement_cost=True)
        battle.move_unit(actor, cell, path=path[1:], max_distance=distance,
                         triggered_by_reaction=True)


class HisokaEnemyTurnOptions(StatusEffect):
    """Expose off-turn movement and temporarily reclassify printed-free skills."""

    def __init__(self) -> None:
        super().__init__("西索敌轮机动", "对方回合可连锁移动一次，并按原次数使用不费魔技能。")
        self.move_skill = HisokaReactiveMove()
        self.original_timings: dict[str, str] = {}

    def bind(self, owner: Unit) -> HisokaEnemyTurnOptions:
        super().bind(owner)
        self.move_skill.bind(owner)
        self.original_timings = {skill.code: skill.timing for skill in owner.skills}
        return self

    def provided_components(self) -> tuple[Skill, ...]:
        return (self.move_skill,)

    def _refresh(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        off_turn = battle.active_player != owner.player_id and not owner.innate_traits_suppressed()
        for skill in owner.skills:
            original = self.original_timings.get(skill.code, skill.timing)
            if original != "active" or skill.mana_cost > 0:
                continue
            skill.timing = "instant" if off_turn else original

    def on_enter_battle(self, battle: Battle) -> None:
        self._refresh(battle)

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        self._refresh(battle)

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if (actor is self.owner and battle.active_player != actor.player_id
                and actor.innate_traits_suppressed()
                and self.original_timings.get(skill.code) == "active"):
            return True, "特性失效时不能在对方回合使用原主动技能。"
        return False, ""

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            for skill in self.owner.skills:
                skill.timing = self.original_timings.get(skill.code, skill.timing)


class HisokaEnemyTurnTrait(Trait):
    def __init__(self) -> None:
        super().__init__("敌轮机动", "对方回合在合法连锁窗口移动一次，并可按技能自身次数使用不费魔技能。")

    def on_enter_battle(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and not owner.has_status("西索敌轮机动"):
            options = HisokaEnemyTurnOptions()
            owner.add_status(options, source=owner)
            if options in owner.statuses:
                options._refresh(battle)


class HisokaMirageUnit(AbstractHero):
    """A real acting copy; mana is resolved through the original body."""

    hero_code = "hisoka_mirage"
    counts_as_clone_for_swap = True
    sync_health_with_source = True

    def __init__(self, source: Unit, root_id: str, *, probe: bool = False) -> None:
        self.hero_name = source.name
        self.hero_title = source.title
        self.role = source.role
        self.attribute = source.attribute
        self.race = source.race
        self.level = source.level
        self.base_stats = deepcopy(source.base_stats)
        self.base_footprint_offsets = list(source.base_footprint_offsets)
        self.footprint_offsets = list(source.footprint_offsets)
        self.max_health = source.max_health
        self.raw_skill_text = source.raw_skill_text
        self.raw_trait_text = source.raw_trait_text
        self._root_unit_id = root_id
        self._copied_skills = [_copy_bound_component(skill) for skill in source.skills]
        self._copied_traits = [_copy_bound_component(trait) for trait in source.traits]
        off_turn_options = source.get_status("西索敌轮机动")
        if isinstance(off_turn_options, HisokaEnemyTurnOptions):
            for copied in self._copied_skills:
                copied.timing = off_turn_options.original_timings.get(copied.code, copied.timing)
        super().__init__(source.player_id, unit_id=("hisoka-mirage-probe" if probe else build_unit_id("hisoka_mirage")),
                         is_summon=True)
        self.hisoka_mirage_copy = True
        self.current_hp = source.current_hp
        self.current_mana = source.current_mana
        self.mana_points = source.mana_points
        self.allow_unbounded_mana = source.allow_unbounded_mana
        self.shields = source.shields
        self.temporary_shields = deepcopy(source.temporary_shields)
        self.protection_shields = deepcopy(source.protection_shields)
        self.dodge_charges = source.dodge_charges
        self.magic_immunity = source.magic_immunity
        self.physical_immunity = source.physical_immunity
        for status in source.statuses:
            if isinstance(status, HisokaEnemyTurnOptions) or getattr(status, "internal_clone_link", False):
                continue  # The copied trait installs a fresh, correctly bound provider.
            self.add_status(_copy_bound_component(status), source=source)

    def build_skills(self) -> list[Skill]:
        return self._copied_skills

    def build_traits(self) -> list[Trait]:
        return self._copied_traits

    @property
    def current_mana(self) -> float:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        root = battle.units.get(self._root_unit_id) if battle is not None and hasattr(self, "_root_unit_id") else None
        return root.current_mana if root is not None else self.__dict__.get("_own_mana", 0.0)

    @current_mana.setter
    def current_mana(self, value: float) -> None:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        root = battle.units.get(self._root_unit_id) if battle is not None and hasattr(self, "_root_unit_id") else None
        if root is not None:
            root.current_mana = value
        else:
            self.__dict__["_own_mana"] = value


class HisokaMirageLink(BattleFieldEffect):
    """One three-owner-turn lifetime per declared pair, with an explicit choice."""

    ai_optional_choice_owned = True
    requires_turn_end_choice = True

    def __init__(self, caster: Unit, copy: Unit) -> None:
        super().__init__("马戏幻影期限", "本体第三次本人回合末，两体仍在时由操作者选择破坏一体。")
        self.caster_id = caster.unit_id
        self.copy_id = copy.unit_id
        self.player_id = caster.player_id
        self.owner_turn_ends = 0

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        caster = battle.units.get(self.caster_id)
        copy = battle.units.get(self.copy_id)
        if caster is None or copy is None or not copy.alive:
            battle.remove_field_effect(self)
            return
        if (ended_player_id != self.player_id
                or battle.current_turn_slot_unit_id() != battle.unit_turn_slot_id(caster)):
            return
        self.owner_turn_ends += 1
        if self.owner_turn_ends < 3:
            return
        if _present(caster) and _present(copy):
            options = [caster.unit_id, copy.unit_id]
            chosen = battle.optional_position_choice(
                caster, options, action_name="马戏幻影：选择要破坏的一体",
                kind="required_unit_selection",
                choice_context={"hisoka_mirage": self.copy_id,
                                "source_unit_id": self.caster_id,
                                "unit_ids": options},
            )
            if chosen in options:
                victim = battle.units.get(chosen)
                if victim is not None:
                    if victim is caster:
                        for status in caster.statuses:
                            if isinstance(status, CloneHealthLinkStatus):
                                status.clone_ids.discard(copy.unit_id)
                        if copy._root_unit_id == caster.unit_id:
                            mana = copy.current_mana
                            copy._root_unit_id = None
                            copy.current_mana = mana
                        copy.summoner_id = caster.summoner_id
                        copy.is_summon = caster.is_summon
                        battle.replace_hero_turn_slot(caster.unit_id, copy.unit_id)
                    victim.alive = False
                    victim.current_hp = 0
                    battle.log_public_event(f"{victim.name} 被马戏幻影选择破坏。", source=caster, target=victim)
                    battle.cleanup_dead_units()
        battle.remove_field_effect(self)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("choice_context") or {}).get("hisoka_mirage") != self.copy_id:
            return None
        victim = battle.units.get(choice)
        if victim is None:
            return -1000.0
        # Prefer the original when the bodies offer similar durability.
        return -100.0 * victim.current_hp - victim.total_shields() * 20.0 - (30.0 if choice == self.caster_id else 0.0)


class HisokaCircusMirageSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hisoka_circus_mirage", "马戏幻影",
                         "每3个本人回合一次；当前范内选合法落格生成行动分身，魔共用；三本人回合末选毁一体。",
                         cooldown_turns=3, target_mode="cell")

    def _root_id(self, actor: Unit) -> str:
        return getattr(actor, "_root_unit_id", None) or actor.unit_id

    def _probe(self, actor: Unit) -> Unit:
        # Placement reads body and occupancy only; copying the full acting kit
        # for every AI candidate would repeatedly clone nine skill objects.
        probe = copy(actor)
        probe.unit_id = "hisoka-mirage-probe"
        probe.position = None
        probe.is_summon = True
        return probe

    def legal_cells(self, battle: Battle, actor: Unit, *, observer_view: bool = True) -> list[Position]:
        probe = self._probe(actor)
        result = []
        for cell in battle.cells_within_distance(actor, actor.targeting_range()):
            if observer_view:
                if not battle.can_place_unit(probe, cell, ignore_units=True):
                    continue
                if any(unit.player_id == actor.player_id
                       or battle.unit_can_be_selected(unit, actor=actor)[0]
                       for part in battle.unit_cells_at(probe, cell)
                       for unit in battle.units_at(part)):
                    continue
            elif not battle.can_place_unit(probe, cell):
                continue
            result.append(cell)
        return result

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.legal_cells(battle, actor):
            return False, "当前范内没有幻影落格。"
        if payload and payload.get("x") is not None and payload_position(payload) not in self.legal_cells(
                battle, actor, observer_view=False):
            return False, "幻影落格不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.legal_cells(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.legal_cells(battle, actor, observer_view=False):
            battle.log_public_event("马戏幻影落格被占，未生成分身。", source=actor)
            return
        copy = HisokaMirageUnit(actor, self._root_id(actor))
        battle.summon_unit(copy, cell, summoner=actor)
        copy.turn_ready = True
        battle.add_field_effect(HisokaMirageLink(actor, copy))
        swapped = maybe_swap_new_clones(battle, actor, [copy])
        battle.log_public_event(f"{actor.name} 在 ({cell.x},{cell.y}) 生成行动幻影，与本体共魔"
                                + ("，并与己方同名幻影换位。" if swapped else "。"),
                                source=actor, target=copy)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        cells = sorted(self.legal_cells(battle, actor),
                       key=lambda cell: self._cell_value(battle, actor, cell), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in cells[:8]
                if self._cell_value(battle, actor, cell) > 0]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def _cell_value(self, battle: Battle, actor: Unit, cell: Position) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies:
            return -1000.0
        nearest = min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies)
        danger = sum(battle.unit_distance_to_cell(enemy, cell) <= enemy.targeting_range() for enemy in enemies)
        return 42.0 + max(0, 5 - nearest) * 7.0 - danger * 14.0

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        return self._cell_value(battle, actor, cell) if cell in self.legal_cells(battle, actor) else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
