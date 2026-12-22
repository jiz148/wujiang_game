"""R053 Dark Stab: acting shadow copies and stealth harvest."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus, StealthSkill
from wujiang.tactical.heroes.mechanics.clone_split import SplitSkill, link_clone_health
from wujiang.tactical.heroes.mechanics.unit_copy import SharedManaCopy


def _living(battle: Battle, unit: Unit) -> bool:
    return unit.unit_id in battle.units and unit.alive and not unit.banished and unit.position is not None


def _lightweight_clone_payloads(skill: SplitSkill, battle: Battle, actor: Unit) -> list[dict[str, Any]]:
    enemies = [unit for unit in battle.enemy_units(actor.player_id) if _living(battle, unit)]
    if not enemies:
        return []
    destinations = sorted(skill.legal_destinations(battle, actor),
                          key=lambda cell: min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies))
    selected: list[Position] = []
    occupied: set[tuple[int, int]] = set()
    probe = skill._placement_probe(actor)
    for cell in destinations:
        footprint = {(part.x, part.y) for part in battle.unit_cells_at(probe, cell)}
        if occupied & footprint:
            continue
        selected.append(cell)
        occupied.update(footprint)
        if len(selected) == skill.clone_count:
            break
    if len(selected) != skill.clone_count:
        return []
    return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": skill.code,
             "cells": [cell.to_dict() for cell in selected]}]


def _shadow_root_id(unit: Unit) -> str:
    return getattr(unit, "_shared_mana_source_id", unit.unit_id)


class ShadowCopy(SharedManaCopy):
    hero_code = "shadow_copy"

    def __init__(self, player_id: int, source: Unit) -> None:
        super().__init__(player_id, source)
        tribe = source.skill_map().get("shadow_tribe")
        copied_tribe = self.skill_map().get("shadow_tribe")
        if tribe is not None and copied_tribe is not None:
            copied_tribe.uses_this_battle = tribe.uses_this_battle


class ShadowCopySkill(SplitSkill):
    placement_name = "复制体"
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def _clone_probe(self, actor: Unit) -> ShadowCopy:
        return ShadowCopy(actor.player_id, actor)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return _lightweight_clone_payloads(self, battle, actor)


class ShadowTribeSkill(ShadowCopySkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "shadow_tribe"
        self.name = "暗影部落"
        self.description = "范内选三格复制自己，共用魔。本体与复制体共用一次大招，任一击破武将后清除本组部落复制体并重置。"
        self.mana_cost = 0.0
        self.max_uses_per_turn = None
        self.max_uses_per_battle = 1

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        super().prepay_resources(battle, actor, payload)
        self.set_family_uses(battle, actor, self.uses_this_battle)

    @staticmethod
    def set_family_uses(battle: Battle, actor: Unit, uses: int) -> None:
        root_id = _shadow_root_id(actor)
        for member in battle.units.values():
            if _shadow_root_id(member) == root_id:
                tribe = member.skill_map().get("shadow_tribe")
                if tribe is not None:
                    tribe.uses_this_battle = uses
                    if not uses:
                        tribe.cooldown_remaining = 0

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_destinations(battle, actor, payload)
        except ActionError:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _living(battle, unit)]
        if not enemies:
            return -1000.0
        return 28.0 + sum(max(0.0, 5.0 - min(battle.unit_distance_to_cell(enemy, cell)
                          for enemy in enemies)) for cell in cells)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destinations = battle.payload_positions(payload, "declared_clone_cells") or self.selected_destinations(battle, actor, payload)
        probe = self._placement_probe(actor)
        if any(not battle.can_place_unit(probe, cell) for cell in destinations):
            battle.log_public_event(f"{actor.name} 的【暗影部落】因落格被占用而落空。", source=actor)
            return
        for cell in destinations:
            replica = self._clone_probe(actor)
            replica.shadow_tribe_source_id = _shadow_root_id(actor)
            battle.summon_unit(replica, cell, summoner=actor)
            link_clone_health(battle, actor, replica)
        battle.log_public_event(f"{actor.name} 以【暗影部落】生成三个共用魔的复制体。", source=actor)


class ShadowTrickSkill(ShadowCopySkill):
    clone_count = 1

    def __init__(self) -> None:
        super().__init__()
        self.code = "shadow_trick"
        self.name = "暗影特技"
        self.description = "每本人轮一次，场上没有其他己方同名单位时，范5选格复制自己。复制体共用魔，当回合可行动。"
        self.mana_cost = 0.0

    def legal_destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        probe = self._placement_probe(actor)
        return [Position(x, y) for y in range(battle.height) for x in range(battle.width)
                if battle.unit_distance_to_cell(actor, Position(x, y)) <= 5
                and battle.can_place_unit(probe, Position(x, y))]

    def _same_name_present(self, battle: Battle, actor: Unit) -> bool:
        return any(unit is not actor and unit.player_id == actor.player_id
                   and unit.name == actor.name and _living(battle, unit)
                   for unit in battle.all_units())

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if self._same_name_present(battle, actor):
            return False, "场上已有己方同名单位。"
        return True, ""

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_destinations(battle, actor, payload)
        except ActionError:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _living(battle, unit)]
        if not enemies:
            return -1000.0
        return 32.0 + max(0.0, 5.0 - min(battle.unit_distance_to_cell(enemy, cells[0])
                                           for enemy in enemies)) * 4.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destinations = battle.payload_positions(payload, "declared_clone_cells") or self.selected_destinations(battle, actor, payload)
        cell = destinations[0]
        replica = self._clone_probe(actor)
        if not battle.can_place_unit(replica, cell):
            battle.log_public_event(f"{actor.name} 的【暗影特技】因落格被占用而落空。", source=actor)
            return
        battle.summon_unit(replica, cell, summoner=actor)
        replica.turn_ready = True
        link_clone_health(battle, actor, replica)
        battle.log_public_event(f"{actor.name} 以【暗影特技】生成可当回合行动的复制体。",
                                source=actor, target=replica)


class ShadowGroupStealthSkill(StealthSkill):
    def apply_to_self(self, battle: Battle, actor: Unit) -> None:
        bond = next((trait for trait in actor.traits if isinstance(trait, ShadowStealthBondTrait)), None)
        if bond is None:
            super().apply_to_self(battle, actor)
            return
        bond.hide_same_name_units(battle, actor)


class ShadowStealthBondTrait(Trait):
    def __init__(self) -> None:
        super().__init__("同名潜行", "使用隐身后，己方场上同名单位一起进入隐身。")

    def hide_same_name_units(self, battle: Battle, actor: Unit) -> None:
        for unit in list(battle.player_units(actor.player_id)):
            if unit.name != actor.name or not _living(battle, unit):
                continue
            existing = unit.get_status("隐身")
            if existing is not None:
                unit.remove_status(existing, battle)
            stealth = InvincibleUntilActionStatus()
            if unit.is_clone:
                # The sibling's stealth is bestowed by this trait, not by the
                # declared skill targeting the clone. Preserve normal clone
                # dissolution for other direct skill effects.
                stealth.is_skill_effect = False
            unit.add_status(stealth, source=actor)
        battle.log_public_event(f"{actor.name} 使己方所有同名单位进入隐身。", source=actor)
        battle.clear_all_stealth_if_all_heroes_stealthed()


class ShadowKillHarvestTrait(Trait):
    def __init__(self) -> None:
        super().__init__("暗刺收割", "击破单位后取得其剩余魔。击破武将时清除本组暗影部落复制体并重置共用的大招。")

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        owner = self.owner
        if (owner is None or not owner.alive or destroyed_unit is owner
                or getattr(destroyed_unit, "_destroying_source_unit_id", None) != owner.unit_id):
            return
        gained = owner.gain_mana(max(0.0, destroyed_unit.current_mana))
        if gained:
            battle.log_public_event(f"{owner.name} 击破{destroyed_unit.name}，取得{gained:g}魔。",
                                    source=owner, target=destroyed_unit)
        if destroyed_unit.is_summon or destroyed_unit.is_clone:
            return
        if "shadow_tribe" not in owner.skill_map():
            return
        root_id = _shadow_root_id(owner)
        ShadowTribeSkill.set_family_uses(battle, owner, 0)
        for unit in list(battle.all_units()):
            if unit.alive and getattr(unit, "shadow_tribe_source_id", None) == root_id:
                unit.current_hp = 0.0
                unit.alive = False
        battle.log_public_event(f"{owner.name} 击破武将，清除本组暗影部落复制体，大招重置。", source=owner)
