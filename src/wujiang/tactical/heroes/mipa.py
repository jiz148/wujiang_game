"""R294 Mipa: acting copies, linked defense, and adjacent recovery."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, HealContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.common import PassiveProtectionSkill, positions_to_dict
from wujiang.tactical.heroes.mechanics.clone_split import SplitSkill, link_clone_health
from wujiang.tactical.heroes.mechanics.unit_copy import SharedManaCopy


class MipaProtectSkill(PassiveProtectionSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "mipa_protect"
        self.name = "米帕？"
        self.description = "同保护：连锁时保护受影响单位。"


class MipaLinkedDefense(Trait):
    """Only a single connected same-team component contributes to this hit."""

    def __init__(self) -> None:
        super().__init__("米帕相连之守", "承受比较守的伤害时，连通的同队同名单位合守。")

    def linked_units(self, battle: Battle) -> list[Unit]:
        owner = self.owner
        if owner is None or not owner.alive or owner.position is None or owner.banished:
            return []
        peers = [unit for unit in battle.all_units()
                 if unit.alive and unit.position is not None and not unit.banished
                 and unit.player_id == owner.player_id and unit.name == owner.name]
        reached = {owner.unit_id}
        frontier = [owner]
        while frontier:
            current = frontier.pop()
            for peer in peers:
                if peer.unit_id in reached or battle.distance_between_units(current, peer) > 1:
                    continue
                reached.add(peer.unit_id)
                frontier.append(peer)
        return [unit for unit in peers if unit.unit_id in reached]

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self.owner is None or ctx.target is not self.owner or ctx.raw_damage is not None:
            return
        linked = self.linked_units(battle)
        if len(linked) <= 1:
            return
        combined = sum(unit.stat("defense") for unit in linked)
        ctx.defense_override = max(ctx.defense_override or 0.0, combined)


class MipaCopy(SharedManaCopy):
    hero_code = "mipa_copy"


class MipaCopySkill(SplitSkill):
    """Reuse the single-cell declaration, without ordinary illusion effects."""

    clone_count = 1
    placement_name = "复制体"
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "mipa_clone"
        self.name = "米帕！"
        self.description = "己方所有米帕每回合共用一次免费复制。范内选一格复制自己，本体和复制体共用魔。"
        self.mana_cost = 0

    def _clone_probe(self, actor: Unit) -> MipaCopy:
        return MipaCopy(actor.player_id, actor)

    def _share_turn_use(self, battle: Battle, unit: Unit) -> None:
        other = unit.skill_map().get(self.code)
        if isinstance(other, MipaCopySkill) and other is not self:
            other.sync_turn_scope(battle)
            other.uses_this_turn = self.uses_this_turn

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        super().prepay_resources(battle, actor, payload)
        # Commit on declaration, even if the caster dies or the cell is taken.
        for unit in battle.units.values():
            if unit.player_id == actor.player_id and unit.name == actor.name:
                self._share_turn_use(battle, unit)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        cells = sorted(self.legal_destinations(battle, actor),
                       key=lambda cell: self._placement_value(battle, actor, cell), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict([cell])} for cell in cells[:8]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)[:1]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destinations = (battle.payload_positions(payload, "declared_clone_cells")
                        or self.selected_destinations(battle, actor, payload))
        cell = destinations[0]
        copy = self._clone_probe(actor)
        if not battle.can_place_unit(copy, cell):
            battle.log_public_event(f"{actor.name} 的复制落格已被占据。", source=actor)
            return
        self._share_turn_use(battle, copy)
        battle.summon_unit(copy, cell, summoner=actor)
        link_clone_health(battle, actor, copy)
        battle.log_public_event(f"{actor.name} 在选定格复制了一个米帕。", source=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = self.selected_destinations(battle, actor, payload)[0]
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        return self._placement_value(battle, actor, cell)

    @staticmethod
    def _placement_value(battle: Battle, actor: Unit, cell: Position) -> float:
        allies = [unit for unit in battle.all_units() if unit.player_id == actor.player_id
                  and unit.name == actor.name and unit.alive and unit.position is not None]
        connected = any(battle.unit_distance_to_cell(unit, cell) <= 1 for unit in allies)
        danger = sum(12.0 for enemy in battle.enemy_units(actor.player_id)
                     if enemy.alive and enemy.position is not None
                     and battle.unit_distance_to_cell(enemy, cell) <= enemy.targeting_range())
        return (52.0 if connected else 12.0) - danger - len(allies) * 4.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class MipaRecoverySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("mipa_recover", "米帕~", "每本人轮免费一次；周围一单位回魔1、回血1/2。",
                         mana_cost=0, max_uses_per_turn=1, target_mode="unit")

    def valid_targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        if actor.position is None:
            return []
        return [unit for unit in battle.all_units()
                if unit is not actor and unit.alive and unit.position is not None and not unit.banished
                and battle.distance_between_units(actor, unit) <= 1
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.valid_targets(battle, actor)
        if not targets:
            return False, "周围没有可回复的单位。"
        if payload and payload.get("target_unit_id") not in {unit.unit_id for unit in targets}:
            return False, "请选择周围合法单位。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.valid_targets(battle, actor)
        return {"cells": [cell.to_dict() for unit in targets for cell in battle.unit_cells(unit)],
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        if target not in self.valid_targets(battle, actor):
            battle.log_public_event(f"{actor.name} 的米帕回复目标已离开周围。", source=actor)
            return
        assert target is not None
        battle.heal(HealContext(source=actor, target=target, amount=0.5,
                                action_name=self.name, tags={"skill"}))
        if target.alive and target.unit_id in battle.units:
            target.gain_mana(1)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.valid_targets(battle, actor):
            return -1000.0
        if target.player_id == actor.player_id and target.is_clone and target.clone_dissolves_from_skill_effect():
            return -1000.0
        health = min(0.5, target.max_health - target.current_hp) * 90.0
        mana = min(1.0, target.max_mana() - target.current_mana) * 25.0
        benefit = health + mana
        return benefit if target.player_id == actor.player_id else -benefit

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
