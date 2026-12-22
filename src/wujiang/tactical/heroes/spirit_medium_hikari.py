"""R125 spirit medium: original-body revival and one graveyard inheritance."""

from __future__ import annotations

from copy import copy
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleComponent, Position, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import payload_position, positions_to_dict


STATS = (("attack", "攻"), ("defense", "守"), ("speed", "速"),
         ("attack_range", "范"), ("mana", "魔"))


def _dead_candidates(battle: Battle) -> list[Unit]:
    return [unit for unit in battle.destroyed_units
            if not unit.alive and unit.unit_id not in battle.units
            and battle.unit_entry_allowed(unit)[0]]


class MediumBoundStatus(StatusEffect):
    """The returned original body must stay in the medium's moving 9×9 area."""

    def __init__(self, medium_id: str) -> None:
        super().__init__("灵媒活动范围", "不得离开施术者周围9×9；离开即破坏。")
        self.medium_id = medium_id

    def _inside(self, battle: Battle, position: Position) -> bool:
        medium = battle.units.get(self.medium_id)
        if medium is None or not medium.alive or medium.banished or medium.position is None:
            return False
        owner = self.owner
        if owner is None:
            return False
        return all(any(abs(cell.x - body.x) <= 4 and abs(cell.y - body.y) <= 4
                       for body in battle.unit_cells(medium))
                   for cell in battle.unit_cells_at(owner, position))

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        if (self.owner is not None and self.owner.alive and not self.owner.banished
                and (ctx.unit is self.owner or ctx.unit.unit_id == self.medium_id)
                and self.owner.position is not None and not self._inside(battle, self.owner.position)):
            self.owner.alive = False
            battle.log_public_event(f"{self.owner.name} 离开灵媒9×9范围而破坏。", target=self.owner)

    def on_any_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if (self.owner is not None and self.owner.alive and not self.owner.banished
                and self.owner.position is not None and not self._inside(battle, self.owner.position)):
            self.owner.alive = False
            battle.log_public_event(f"{self.owner.name} 已不在灵媒9×9范围而破坏。", target=self.owner)

    def on_unit_destruction_finalized(self, battle: Battle, unit: Unit,
                                      source_unit_id: str | None) -> None:
        if unit.unit_id == self.medium_id and self.owner is not None and self.owner.alive:
            self.owner.alive = False
            battle.log_public_event(f"{self.owner.name} 失去灵媒范围而破坏。", target=self.owner)


class MediumInheritedStat(StatusEffect):
    """A copied final stat overrides earlier modifiers; current mana is clamped."""

    def __init__(self, stat_name: str, value: float) -> None:
        label = dict(STATS)[stat_name]
        super().__init__(f"灵媒继承能力·{label}", f"{label}替换为已毁来源的最终值{value:g}。")
        self.stat_name = stat_name
        self.value = float(value)

    def finalize_stat(self, stat_name: str, value: float) -> float:
        return self.value if stat_name == self.stat_name else value


class SpiritMediumSkill(Skill):
    ai_payload_value_owned = True
    ai_optional_choice_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("spirit_medium", "禁术。灵媒术",
                         "每本人轮一次，现血减半；在当前范内满状态召回一名战死原体，"
                         "其不可离开施术者周围9×9；另继承一项已毁单位的能力、公开技能或特性。",
                         max_uses_per_turn=1, target_mode="cell")

    def landings(self, battle: Battle, actor: Unit, target: Unit,
                 *, observer_view: bool = True) -> list[Position]:
        if actor.position is None:
            return []
        cells = {Position(x, y) for x in range(battle.width) for y in range(battle.height)
                 if any(actor_cell.distance_to(Position(x, y)) <= actor.targeting_range()
                        for actor_cell in battle.unit_cells(actor))}
        legal: list[Position] = []
        for cell in sorted(cells, key=lambda p: (p.y, p.x)):
            if not battle.can_place_unit(target, cell, ignore=target, mover=target,
                                         ignore_units=observer_view):
                continue
            if observer_view and any(
                    occupant.player_id == actor.player_id
                    or battle.unit_can_be_selected(occupant, actor=actor)[0]
                    for body in battle.unit_cells_at(target, cell)
                    for occupant in battle.units_at(body, ignore=target)
                    if battle.blocks_position_for(occupant, mover=target)):
                continue
            legal.append(cell)
        return legal

    def choices(self, battle: Battle, actor: Unit,
                *, observer_view: bool = True) -> list[tuple[Unit, Position]]:
        return [(unit, cell) for unit in _dead_candidates(battle)
                for cell in self.landings(battle, actor, unit, observer_view=observer_view)]

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any], *, observer_view: bool = True) -> tuple[Unit, Position]:
        unit_id = str(payload.get("revive_unit_id") or "")
        cell = payload_position(payload)
        for unit, position in self.choices(battle, actor, observer_view=observer_view):
            if unit.unit_id == unit_id and position == cell:
                return unit, cell
        raise ActionError("灵媒术须选择已毁单位及当前范内合法落格。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.choices(battle, actor):
            return False, "没有可回归的已毁单位或当前范内合法落格。"
        if payload and any(key in payload for key in ("revive_unit_id", "x", "y")):
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        by_target: dict[str, tuple[Unit, list[Position]]] = {}
        for target, cell in self.choices(battle, actor):
            by_target.setdefault(target.unit_id, (target, []))[1].append(cell)
        return {"cells": positions_to_dict({cell for _, cells in by_target.values() for cell in cells}),
                "target_unit_ids": [], "secondary_cells": positions_to_dict(battle.unit_cells(actor)),
                "requires_target": True,
                "selection": {"mode": "revive_unit_cell", "candidates": [
                    {"id": unit.unit_id, "name": unit.name, "cells": positions_to_dict(cells)}
                    for unit, cells in by_target.values()]}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [self.selected(battle, actor, payload)[1]]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def inheritance_options(self, battle: Battle, revived: Unit) -> dict[str, tuple[Unit, str, Any]]:
        sources = {unit.unit_id: unit for unit in battle.destroyed_units}
        sources[revived.unit_id] = revived
        options: dict[str, tuple[Unit, str, Any]] = {}
        for source in sources.values():
            for stat, label in STATS:
                options[f"{source.unit_id}:stat:{stat}"] = (source, f"{source.name} 的{label} {source.stat(stat):g}", ("stat", stat))
            if source.is_summon or source.is_clone:
                continue  # Saved answer limits copied definitions to hero units.
            for skill in source.action_skills():
                if skill.code and not getattr(skill, "hidden", False) and skill.code != self.code:
                    options[f"{source.unit_id}:skill:{skill.code}"] = (source, f"{source.name} 的技能【{skill.name}】", ("skill", skill))
            for index, trait in enumerate(source.traits):
                if not getattr(trait, "hidden", False):
                    options[f"{source.unit_id}:trait:{index}"] = (source, f"{source.name} 的{trait.display_label()}", ("trait", trait))
        return options

    def public_choice_references(self, context, options):
        if context.get("spirit_medium_inherit") != self.owner.unit_id:
            return {}
        references = {}
        for key in options:
            if ":trait:" in key:
                source, index = key.rsplit(":trait:", 1)
                references[key] = ("trait", source, int(index))
            elif ":skill:" in key:
                source, code = key.rsplit(":skill:", 1)
                references[key] = ("fresh_skill", source, code)
        return references

    def apply_inheritance(self, battle: Battle, actor: Unit,
                          selected: tuple[Unit, str, Any]) -> None:
        source, label, (kind, definition) = selected
        if kind == "stat":
            old = actor.get_status(f"灵媒继承能力·{dict(STATS)[definition]}")
            if old is not None:
                actor.remove_status(old, battle)
            actor.add_status(MediumInheritedStat(definition, source.stat(definition)), source=actor)
            actor.clamp_mana()
        elif kind == "skill":
            if definition.code not in actor.skill_map():
                fresh = next((skill for skill in source.build_skills() if skill.code == definition.code), None) if callable(getattr(source, "build_skills", None)) else None
                borrowed = fresh if fresh is not None else copy(definition)
                if fresh is None:
                    BattleComponent.__init__(borrowed, borrowed.name, borrowed.description)
                borrowed.uses_this_turn = borrowed.uses_this_battle = borrowed.cooldown_remaining = 0
                borrowed._uses_turn_number = None
                actor.skills.append(borrowed.bind(actor))
        else:
            fresh = next((trait for trait in source.build_traits() if trait.name == definition.name), None) if callable(getattr(source, "build_traits", None)) else None
            inherited = fresh if fresh is not None else copy(definition)
            if fresh is None:
                BattleComponent.__init__(inherited, inherited.name, inherited.description)
            inherited.inherit_source_text(definition)
            actor.traits.append(inherited.bind(actor))
            inherited.on_enter_battle(battle)
        battle.log_public_event(f"{actor.name} 继承{label}。", source=actor)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if context.get("spirit_medium_inherit") != actor.unit_id:
            return None
        return float((context.get("option_values") or {}).get(choice, -1000.0))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, cell = self.selected(battle, actor, payload, observer_view=False)
        except (ActionError, TypeError, ValueError):
            battle.log_public_event(f"{actor.name} 的灵媒术落格或战死对象失效。", source=actor)
            return
        before = actor.current_hp
        actor.current_hp = round(before / 2.0, 4)
        for status in tuple(target.statuses):
            if status.duration is not None:
                target.remove_status(status, battle)
        target.alive = True
        target.banished = False
        battle.transfer_unit_control(target, actor)
        if target.is_summon:
            target.summoner_id = actor.unit_id
        target.current_hp = target.max_health
        target.current_mana = target.max_mana()
        target.turn_ready = False
        battle.add_unit(target, cell)
        battle.destroyed_units = [unit for unit in battle.destroyed_units if unit.unit_id != target.unit_id]
        target.add_status(MediumBoundStatus(actor.unit_id), source=actor)
        battle.notify_destroyed_hero_count_changed()
        battle.log_public_event(f"{actor.name} 支付{before - actor.current_hp:g}血，"
                                f"使{target.name}在({cell.x},{cell.y})满状态回归己方。",
                                source=actor, target=target)
        options = self.inheritance_options(battle, target)
        if not options:
            return
        values = {}
        for key, (source, _, (kind, definition)) in options.items():
            if kind == "stat":
                values[key] = max(0.0, source.stat(definition) - actor.stat(definition)) * 22.0
            elif kind == "skill":
                values[key] = -20.0 if definition.code in actor.skill_map() else 40.0
            else:
                values[key] = (-15.0 if any(trait.name == definition.name for trait in actor.traits)
                               else 30.0)
        choice = battle.optional_position_choice(
            actor, list(options), action_name="灵媒术：选择一项继承",
            kind="required_option_selection",
            choice_context={"spirit_medium_inherit": actor.unit_id,
                            "option_labels": {key: item[1] for key, item in options.items()},
                            "option_values": values},
        )
        if choice in options:
            self.apply_inheritance(battle, actor, options[choice])

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "revive_unit_id": target.unit_id, "x": cell.x, "y": cell.y}
                for target, cell in self.choices(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target, cell = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        cost = actor.current_hp / 2.0
        return (target.stat("attack") * 21.0 + target.stat("defense") * 9.0
                + target.level * 15.0 + min(5.0, target.max_health) * 8.0
                - cost * 105.0 - actor.position.distance_to(cell) * 2.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
