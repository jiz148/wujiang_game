"""R180 六武冢。矢一: hollow wooden fences and clan rescue."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Position, Skill, Stats, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, positions_to_dict
from wujiang.tactical.heroes.magus_cleric import MagusBlinkSkill
from wujiang.tactical.heroes.mechanics.clan_guard import ClanGuardTraitBase, clan_neighbors
from wujiang.tactical.heroes.mechanics.foundation import PermanentMagicImmunityTrait


class WoodFenceLifetime(Trait):
    def __init__(self) -> None:
        super().__init__("木篱期限", "第三个本方英雄回合结束时消散。")
        self.owner_turns = 0

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        fence = self.owner
        if fence is None or not fence.alive or ended_player_id != fence.player_id:
            return
        self.owner_turns += 1
        if self.owner_turns >= 3:
            fence.alive = False
            battle.remove_unit(fence)
            battle.log_public_event(f"{fence.name} 持续三轮后消散。", source=fence)


class YaichiWoodFence(AbstractHero):
    hero_code = "yaichi_wood_fence"
    hero_name = "六五冢的木篱"  # The current source row spells this 六五冢.
    role = "地形单位"
    attribute = "木"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=0, defense=5, speed=0, attack_range=0, mana=0)
    stat_minimums = {"attack": 0.0, "speed": 0.0, "attack_range": 0.0, "mana": 0.0}
    raw_skill_text = ""
    raw_trait_text = "守5，魔免，既是可攻击单位也是可站立地形；持续3轮。"

    def __init__(self, player_id: int) -> None:
        self.is_terrain = True
        self.standable_terrain = True
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [PermanentMagicImmunityTrait(), WoodFenceLifetime()]

    def can_take_turn_actions(self, battle: Battle) -> bool:
        return False


class YaichiTeleport(MagusBlinkSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "yaichi_teleport"
        self.description = "随时使用；每4本人轮一次，瞬移到全场合法空格。"
        self.cooldown_turns = 4
        self.timing = "instant"


class YaichiWoodBow(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("yaichi_wood_bow", "六武冢的木弓",
                         "每3本人轮一次；范内选完整空的n×n口字区域，边框召唤守5魔免地形木篱3轮；紫炎的霞城中每轮一次。",
                         cooldown_turns=3, max_uses_per_turn=1, target_mode="cell")

    @staticmethod
    def _border(x: int, y: int, size: int) -> list[Position]:
        return [Position(xx, yy) for yy in range(y, y + size)
                for xx in range(x, x + size)
                if xx in (x, x + size - 1) or yy in (y, y + size - 1)]

    def patterns(self, battle: Battle, actor: Unit, *, viewer_preview: bool = False) -> list[list[Position]]:
        if actor.position is None:
            return []
        fence = YaichiWoodFence(actor.player_id)
        result: list[list[Position]] = []
        for size in range(3, min(battle.width, battle.height) + 1):
            for y in range(battle.height - size + 1):
                for x in range(battle.width - size + 1):
                    square = [Position(xx, yy) for yy in range(y, y + size)
                              for xx in range(x, x + size)]
                    if not any(battle.unit_distance_to_cell(actor, cell) <= actor.targeting_range()
                               for cell in square):
                        continue
                    if any(any(not (viewer_preview and unit.player_id != actor.player_id
                                    and unit.is_stealthed())
                               for unit in battle.units_at(cell)) for cell in square):
                        continue
                    border = self._border(x, y, size)
                    if all(battle.can_place_unit(fence, cell, mover=fence,
                                                 allow_stealth_overlap=viewer_preview)
                           for cell in border):
                        result.append(border)
        return result

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def allows_additional_use_during_cooldown(self, battle: Battle, actor: Unit) -> bool:
        self.sync_turn_scope(battle)
        return battle.unit_in_weather("紫炎的霞城", actor) and self.uses_this_turn == 0

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        patterns = self.patterns(battle, actor)
        if not patterns:
            return False, "范内没有完整空的口字形区域。"
        if payload and "cells" in payload:
            try:
                match_payload_pattern(payload, patterns)
            except (ActionError, TypeError, ValueError, KeyError):
                return False, "请选择完整空的n×n口字形区域。"
        return True, ""

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        self.selected_cells(battle, actor, payload or {})
        super().prepay_resources(battle, actor, payload)
        if battle.unit_in_weather("紫炎的霞城", actor):
            self.cooldown_remaining = 1

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor, viewer_preview=True))
        return {**result, "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        patterns = self.patterns(battle, actor, viewer_preview=True)
        ranked = sorted(patterns, key=lambda cells: self._pattern_value(battle, actor, cells), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in ranked[:4]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def _pattern_value(self, battle: Battle, actor: Unit, cells: list[Position]) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None
                   and battle.unit_can_be_selected(unit, actor=actor)[0]]
        if not enemies:
            return -100.0
        nearest = min(battle.unit_distance_to_cell(enemy, cell)
                      for enemy in enemies for cell in cells)
        owned = sum(unit.hero_code == YaichiWoodFence.hero_code
                    and unit.summoner_id == actor.unit_id and unit.alive
                    for unit in battle.all_units())
        return 34.0 + max(0.0, 5.0 - nearest) * 7.0 - owned * 1.5

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            return self._pattern_value(battle, actor, self.selected_cells(battle, actor, payload))
        except (ActionError, TypeError, ValueError, KeyError):
            return -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for cell in self.selected_cells(battle, actor, payload):
            battle.summon_unit(YaichiWoodFence(actor.player_id), cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 召唤六五冢的木篱。", source=actor)


class YaichiClanTrait(ClanGuardTraitBase):
    def __init__(self) -> None:
        super().__init__("矢一六武冢", "周围11×11同族使魔上限+1，并可代受真正致命伤。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None)
        battle = ref() if callable(ref) else None
        return value + 1 if (stat_name == "mana" and owner is not None and owner.alive
                             and battle is not None and clan_neighbors(battle, owner)) else value
