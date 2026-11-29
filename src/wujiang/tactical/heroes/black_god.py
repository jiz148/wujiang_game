"""R164 Black God: six independently draining, source-owned clones."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import DrainManaSkill
from wujiang.tactical.heroes.mechanics.clone_split import SplitSkill, StandardCloneSummon
from wujiang.tactical.prediction import direct_scoring


class BlackGodCloneMovementTrait(Trait):
    def __init__(self) -> None:
        super().__init__("黑神分身步法", "各分身可独立吸魔；普通移动仍按通用分身共享。")

    def can_use_normal_move(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        if not battle.clone_can_act_this_turn(actor):
            return False, "本武将回合已有另一个分身移动。"
        return True, ""


class BlackGodCloneDrainTrait(Trait):
    def __init__(self) -> None:
        super().__init__("分身独立吸魔", "每具本体召出的分身在本人进攻轮各可使用一次吸魔。")


class BlackGodCloneDrainSkill(DrainManaSkill):
    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not isinstance(actor, BlackGodClone) or not actor.drain_granted(battle):
            return False, "黑神的分身吸魔特性当前无效。"
        return True, ""


class BlackGodClone(StandardCloneSummon):
    """A standard decoy with one personal Mana Drain action each owner turn."""

    def __init__(self, player_id: int, source: Unit) -> None:
        super().__init__(player_id, source)
        self.cannot_use_skills = False
        self.black_god_source_id = source.unit_id

    def drain_granted(self, battle: Battle) -> bool:
        owner = battle.units.get(self.black_god_source_id)
        return (owner is not None and owner.alive and not self.innate_traits_suppressed()
                and any(isinstance(component, BlackGodCloneDrainTrait)
                        for component in owner.iter_components()))

    def has_independent_clone_actions(self, battle: Battle) -> bool:
        return self.drain_granted(battle)

    def build_skills(self) -> list[Skill]:
        return [BlackGodCloneDrainSkill()]

    def build_traits(self) -> list[Trait]:
        return [BlackGodCloneMovementTrait()]


class BlackGodSplitSkill(SplitSkill):
    clone_count = 6
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "black_god_split"
        self.name = "分身*6"
        self.description = "费1.5魔，每本人轮一次；在范内六个合法格制造同名分身，分身各可每轮吸魔一次。"

    def _clone_probe(self, actor: Unit) -> BlackGodClone:
        return BlackGodClone(actor.player_id, actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if enemy.alive and enemy.position is not None and enemy.current_mana > 0]
        if not enemies:
            return []
        destinations = sorted(self.legal_destinations(battle, actor),
                              key=lambda cell: min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies))
        probe = self._clone_probe(actor)
        chosen: list[Position] = []
        covered: set[tuple[int, int]] = set()
        for cell in destinations:
            footprint = {(part.x, part.y) for part in battle.unit_cells_at(probe, cell)}
            if covered & footprint:
                continue
            chosen.append(cell)
            covered.update(footprint)
            if len(chosen) == self.clone_count:
                break
        if len(chosen) != self.clone_count:
            return []
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": [cell.to_dict() for cell in chosen]}]

    def ai_candidate_payloads(self, context) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_destinations(battle, actor, payload)
        except ActionError:
            return -1000.0
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if enemy.alive and enemy.position is not None and enemy.current_mana > 0]
        if not enemies:
            return -1000.0
        in_range = sum(any(battle.unit_distance_to_cell(enemy, cell) <= actor.targeting_range()
                           for enemy in enemies) for cell in cells)
        return 16.0 + in_range * 5.0 if in_range else -10.0


class BlackGodCloneManaTrait(Trait):
    def __init__(self) -> None:
        super().__init__("分身返魔", "每有一具本体召出的分身被破坏，独立以1/6概率恢复本体1.5魔。")

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        owner = self.owner
        if (owner is None or not owner.alive
                or getattr(destroyed_unit, "black_god_source_id", None) != owner.unit_id):
            return
        if direct_scoring():
            # Resource gain is linear after the cap; use its exact one-event
            # expectation without consuming random state during AI probes.
            headroom = max(0.0, owner.max_mana() - owner.current_mana)
            owner.gain_mana(min(1.5, headroom) / 6)
            return
        if battle.roll_chance(1 / 6, action_name="黑神分身返魔", beneficiary_player_id=owner.player_id):
            gained = owner.gain_mana(1.5)
            battle.log_public_event(f"{owner.name} 的分身消散，回收{gained:g}魔。", source=owner,
                                    target=destroyed_unit)
