"""Reusable split and clone battlefield objects."""

from __future__ import annotations

from functools import partial
from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.engine.core import Battle
from wujiang.tactical.engine.core import HeroUnit
from wujiang.tactical.engine.core import Position
from wujiang.tactical.engine.core import Skill
from wujiang.tactical.engine.core import Stats
from wujiang.tactical.engine.core import StatusEffect
from wujiang.tactical.engine.core import Trait
from wujiang.tactical.engine.core import Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.ai_policy import AISkillCandidateContext
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.prediction import direct_scoring
from wujiang.tactical.prediction import expected_local
from wujiang.tactical.prediction import random


class CloneHealthLinkStatus(StatusEffect):
    """Keep a copy's real HP aligned with its source after summoning."""

    negative_effect = False
    hidden = True
    internal_clone_link = True

    def __init__(self) -> None:
        super().__init__("分身血量同步", "以本单位为模板的分身或复制体真实血量随本体变化。")
        self.clone_ids: set[str] = set()

    def on_owner_hp_changed(self, battle: Battle, previous: float, current: float) -> None:
        source = self.owner
        if source is None:
            return
        retained = set()
        for clone_id in self.clone_ids:
            clone = battle.units.get(clone_id)
            if clone is None or not clone.alive or clone.banished:
                continue
            clone.max_health = source.max_health
            clone.current_hp = current
            if current <= 0:
                clone.alive = False
            retained.add(clone_id)
        self.clone_ids = retained


def link_clone_health(battle: Battle, source: Unit, clone: Unit) -> None:
    """Bind a copy to its source without changing its action or damage rules."""
    if not getattr(clone, "sync_health_with_source", False):
        return
    link = next((status for status in source.statuses
                 if isinstance(status, CloneHealthLinkStatus)), None)
    if link is None:
        link = CloneHealthLinkStatus()
        source.statuses.append(link.bind(source))
    link.clone_ids.add(clone.unit_id)
    clone.max_health = source.max_health
    clone.current_hp = source.current_hp


def maybe_swap_new_clones(battle: Battle, actor: HeroUnit, clones: list[Unit],
                          *, actual_position: Position | None = None,
                          allow_existing_without_new: bool = False) -> bool:
    """After a clone summon, optionally exchange with any allied same-name clone."""
    for clone in clones:
        link_clone_health(battle, actor, clone)
    if (not clones and not allow_existing_without_new) or actor.position is None:
        return False
    original = actual_position or actor.position

    def can_exchange_into(unit: Unit, position: Position) -> bool:
        return all(permits(battle, unit, position)
                   for component in unit.iter_components()
                   if not isinstance(component, StatusEffect)
                   if (permits := getattr(component, "allows_unit_position", None)) is not None)

    candidates = sorted((unit for unit in battle.all_units()
                         if unit is not actor and unit.player_id == actor.player_id
                         and unit.name == actor.name and unit.alive and not unit.banished
                         and unit.position is not None
                         and (unit.is_clone or getattr(unit, "counts_as_clone_for_swap", False))
                         and battle.can_place_unit(actor, unit.position, ignore=unit, mover=actor)
                         and battle.can_place_unit(unit, original, ignore=actor, mover=unit)
                         and can_exchange_into(actor, unit.position)
                         and can_exchange_into(unit, original)),
                        key=lambda unit: unit.unit_id)
    if not candidates:
        return False
    if direct_scoring():
        actor._ai_expected_positions = ((original, 0.5), *(
            (clone.position, 0.5 / len(candidates)) for clone in candidates))
        return False
    if not battle.roll_chance(0.5, action_name="分身制造换位判定"):
        return False
    chosen = battle.choose_random(candidates, action_name="分身制造换位对象")
    actor.position, chosen.position = chosen.position, original
    if actual_position is not None and hasattr(actor, "_resolution_actual_position"):
        actor._resolution_actual_position = actor.position
    return True


class StandardCloneSummon(AbstractHero):
    hero_code = "standard_clone"
    sync_health_with_source = True
    hero_name = "分身"
    role = "分身"
    attribute = ""
    race = ""
    level = 1
    base_stats = Stats(attack=1, defense=1, speed=1, attack_range=1, mana=0)
    raw_skill_text = "分身"
    raw_trait_text = ""

    def __init__(self, player_id: int, source: HeroUnit) -> None:
        self.hero_name = source.name
        self.hero_title = source.title
        self.role = source.role
        self.attribute = source.attribute
        self.race = source.race
        self.level = source.level
        self.raw_skill_text = source.raw_skill_text
        self.raw_trait_text = source.raw_trait_text
        self.base_stats = self._snapshot_stats(source, player_id)
        self.base_footprint_offsets = list(source.base_footprint_offsets)
        self.footprint_offsets = list(source.footprint_offsets)
        super().__init__(player_id, is_summon=True, is_clone=True)
        self.max_health = source.max_health
        self.current_hp = min(source.current_hp, self.max_health)
        self.current_mana = source.current_mana
        self.allow_unbounded_mana = source.allow_unbounded_mana
        self.clamp_mana()
        self.mana_points = source.mana_points
        self.cannot_attack = True
        self.cannot_use_skills = True

    @staticmethod
    def _snapshot_stats(source: HeroUnit, player_id: int) -> Stats:
        omit_statuses = frozenset()
        if source.statuses:
            from wujiang.tactical.rooms.synergy_effects import SynergyField

            omit_statuses = SynergyField.stat_bonuses_reapplied_on_entry(source, player_id)
        # Preserve other current modifiers. Reissued synergies belong to the
        # clone's own live statuses so their normal eligibility runs once.
        stat = (partial(source._stat_without_query_cache, omit_statuses=omit_statuses)
                if omit_statuses else source.stat)
        return Stats(attack=source.stat("attack"), defense=stat("defense"), speed=stat("speed"),
                     attack_range=source.targeting_range(omit_statuses=omit_statuses), mana=source.max_mana())

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []


class SplitSkill(Skill):
    clone_count = 3
    ai_summon_base_bonus = 10.0

    def can_use(self, battle: Battle, actor: HeroUnit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if len(self.legal_destinations(battle, actor)) < self.clone_count:
            return False, "没有足够的合法分身落格。"
        return True, ""

    def ai_clone_placement_enemies(self, battle: Battle, actor: HeroUnit) -> list[Unit]:
        return []

    def ai_candidate_payloads(self, context: AISkillCandidateContext) -> list[dict[str, Any]]:
        battle, actor = context.battle, context.actor
        preview = context.action.get("preview", {}) or {}
        candidate_cells = context.positions(preview.get("cells"))
        required = int((preview.get("selection") or {}).get("required_cells") or self.clone_count)
        probe = self._placement_probe(actor)
        selected: list[Position] = []
        occupied: set[tuple[int, int]] = set()
        enemies = self.ai_clone_placement_enemies(battle, actor)

        @expected_local(battle)
        def placement_key(cell: Position) -> float:
            return (-min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies)
                    if enemies else battle.unit_distance_to_cell(actor, cell))

        for cell in sorted(candidate_cells, key=placement_key):
            footprint_keys = {(footprint.x, footprint.y) for footprint in battle.unit_cells_at(probe, cell)}
            if occupied & footprint_keys:
                continue
            occupied.update(footprint_keys)
            selected.append(cell)
            if len(selected) >= required:
                break
        if len(selected) != required:
            return []
        payload = {**context.base_payload,
                   "cells": context.geometry.positions_to_payload(selected)}
        try:
            self.selected_destinations(battle, actor, payload)
        except Exception:
            return []
        return [payload]

    def __init__(self) -> None:
        super().__init__(
            "split",
            "分身",
            "普通技能：费 1.5 魔，每回合最多 1 次，在范内制造 3 个分身；本体本回合不能继续行动，分身登场当回合不能行动，随机决定是否与全场一个己方同名分身交换位置。",
            mana_cost=1.5,
            max_uses_per_turn=1,
            target_mode="cell",
        )

    def _clone_probe(self, actor: HeroUnit) -> StandardCloneSummon:
        return StandardCloneSummon(actor.player_id, actor)

    def _placement_probe(self, actor: HeroUnit) -> StandardCloneSummon:
        with isolated_ids():
            return self._clone_probe(actor)

    def legal_destinations(self, battle: Battle, actor: HeroUnit) -> list[Position]:
        if actor.position is None:
            return []
        probe = self._placement_probe(actor)
        return [
            Position(x, y)
            for x in range(battle.width)
            for y in range(battle.height)
            if battle.unit_distance_to_cell(actor, Position(x, y)) <= actor.targeting_range()
            and battle.can_place_unit(probe, Position(x, y))
        ]

    def selected_destinations(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        raw_cells = payload.get("cells")
        if not isinstance(raw_cells, list):
            raise ActionError(f"需要选择 {self.clone_count} 个合法的分身位置。")
        selected: list[Position] = []
        seen: set[tuple[int, int]] = set()
        legal_keys = {(cell.x, cell.y) for cell in self.legal_destinations(battle, actor)}
        probe = self._placement_probe(actor)
        occupied: set[tuple[int, int]] = set()
        for raw in raw_cells:
            if not isinstance(raw, dict) or raw.get("x") is None or raw.get("y") is None:
                raise ActionError("分身位置不合法。")
            cell = Position(int(raw["x"]), int(raw["y"]))
            key = (cell.x, cell.y)
            if key in seen:
                raise ActionError("分身位置不能重复。")
            if key not in legal_keys:
                raise ActionError("分身位置不合法。")
            footprint_keys = {(footprint.x, footprint.y) for footprint in battle.unit_cells_at(probe, cell)}
            if occupied & footprint_keys:
                raise ActionError("分身位置不能互相重叠。")
            occupied.update(footprint_keys)
            seen.add(key)
            selected.append(cell)
        if len(selected) != self.clone_count:
            raise ActionError(f"需要选择 {self.clone_count} 个合法的分身位置。")
        return selected

    def queued_payload_metadata(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_clone_cells": positions_to_dict(self.selected_destinations(battle, actor, payload))}

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("单位不在战场上。")
        destinations = battle.payload_positions(payload, "declared_clone_cells") or self.selected_destinations(battle, actor, payload)
        probe = self._placement_probe(actor)
        if any(not battle.can_place_unit(probe, cell) for cell in destinations):
            battle.log(f"{actor.name} 的分身落点被占用，未能召唤。")
            return
        clones: list[StandardCloneSummon] = []
        for destination in destinations:
            clone = self._clone_probe(actor)
            if not battle.can_place_unit(clone, destination):
                raise ActionError("分身位置已被占用。")
            battle.summon_unit(clone, destination, summoner=actor)
            clones.append(clone)
        exchanged = maybe_swap_new_clones(battle, actor, clones)
        actor.turn_ready = False
        battle.log(f"{actor.name} 使用分身制造了 {self.clone_count} 个分身，"
                   + ("并与一个己方同名分身交换了位置。" if exchanged else "本体留在原位。"))

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        return {
            "cells": positions_to_dict(self.legal_destinations(battle, actor)),
            "target_unit_ids": [],
            "secondary_cells": [],
            "requires_target": True,
            "selection": {
                "mode": "pattern_cells",
                "patterns": [],
                "ordered": False,
                "required_cells": self.clone_count,
            },
        }


