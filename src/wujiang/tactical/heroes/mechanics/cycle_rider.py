"""R198 cycle riders and attack-triggered movement economy."""

from __future__ import annotations

from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HeroUnit, Position, Skill, Stats, Trait,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext, HeroAIPolicy
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


class CycleRiderAIPolicy(HeroAIPolicy):
    def skill_score_bonus(self, battle: Battle, actor: HeroUnit, action: dict,
                          payload: dict, score: float) -> float:
        if payload.get("skill_code") != "pierce":
            return 0.0
        free = actor.skill_map().get("chess_synergy_pierce")
        if free is None:
            return 0.0
        equivalent = {**payload, "skill_code": free.code}
        if (free.can_use(battle, actor, equivalent)[0]
                and free.mana_cost_for_payload(battle, actor, equivalent)
                < actor.get_skill("pierce").mana_cost_for_payload(battle, actor, payload)):
            # Break equal effect scores without overriding a tactical advantage.
            return -1e-6
        return 0.0


class ExtraMoveAfterAttackTrait(Trait):
    def __init__(self) -> None:
        super().__init__("攻击后移动次数+1", "本回合每完成一次普攻声明，普通移动次数上限 +1。")

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        owner = self.owner
        # Independent basic attacks can spend no quota, while a refresh can
        # restore quota without undoing an attack already made this turn.
        return value + (owner.actions_taken_this_turn.count("attack") if owner is not None else 0)


class ResetMoveAfterAttackTrait(Trait):
    def __init__(self) -> None:
        super().__init__("攻击后重置移动", "每次普攻完成后，重置本回合普通移动次数和距离。")

    def on_basic_attack_finished(
        self,
        battle: Battle,
        actor: HeroUnit,
        payload: dict[str, Any],
        damage_contexts: list[DamageContext],
        missed: bool,
    ) -> None:
        owner = self.owner
        if owner is None or actor.unit_id != owner.unit_id:
            return
        owner.move_used = False
        owner.normal_move_actions_used = 0
        owner.normal_move_steps_used = 0
        battle.log(f"{owner.name} 攻击后重置了本回合普通移动。")


class UnicycleSummon(AbstractHero):
    public_trait_text = "攻击后重置移动"
    hero_code = "unicycle_rider"
    hero_name = "一轮车人"
    role = "召唤物"
    attribute = "雷"
    race = "机甲"
    level = 1
    base_stats = Stats(attack=2, defense=3, speed=5, attack_range=1, mana=0)

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [ResetMoveAfterAttackTrait()]


class CycleSummonSkill(Skill):
    @property
    def public_summon_type(self):
        return self.summon_class

    summon_class: type[AbstractHero]

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return context.shared.cycle_summon_score(context, context.shared.destination(context.payload))

    def available_cells(self, battle: Battle, actor: HeroUnit) -> list[Position]:
        with isolated_ids():
            probe = self.summon_class(actor.player_id)
            return [cell for cell in square_around_cells(battle, battle.unit_cells(actor), radius=1)
                    if battle.can_place_unit(probe, cell)]

    def can_use(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        available = self.available_cells(battle, actor)
        if not available:
            return False, f"周围没有可以召唤{self.summon_class.hero_name}的合法空位。"
        if payload is not None and ("x" in payload or "y" in payload):
            try:
                destination = payload_position(payload)
            except (ActionError, TypeError, ValueError):
                return False, "请选择完整的召唤坐标。"
            if destination not in available:
                return False, f"请选择{actor.name}周围的合法格召唤{self.summon_class.hero_name}。"
        return True, ""

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        destination = payload_position(payload)
        if destination not in self.available_cells(battle, actor):
            raise ActionError(f"请选择{actor.name}周围的合法格召唤{self.summon_class.hero_name}。")
        battle.summon_unit(self.summon_class(actor.player_id), destination, summoner=actor)

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        return {
            "cells": positions_to_dict(self.available_cells(battle, actor)),
            "target_unit_ids": [],
            "secondary_cells": positions_to_dict(battle.unit_cells(actor)),
            "requires_target": True,
        }

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]


class SummonUnicycleSkill(CycleSummonSkill):
    summon_class = UnicycleSummon

    def ai_open_space_score(self, adjacent_open: int) -> float:
        return adjacent_open * 1.5

    def __init__(self) -> None:
        super().__init__(
            "summon_unicycle",
            "一轮车人",
            "普通技能：每回合一次；在周围召唤攻2守3速5范1的一轮车人。",
            max_uses_per_turn=1,
            target_mode="cell",
        )


class BicycleSummon(AbstractHero):
    public_skill_text = "一轮车人（每回合一次，攻2守3速5范1，攻击后重置移动）"
    public_trait_text = "攻击后重置移动"
    hero_code = "bicycle_rider"
    hero_name = "二轮车"
    role = "召唤物"
    attribute = "雷"
    race = "机甲"
    level = 1
    base_stats = Stats(attack=3, defense=3, speed=5, attack_range=1, mana=0)

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return [SummonUnicycleSkill()]

    def build_traits(self) -> list[Trait]:
        return [ResetMoveAfterAttackTrait()]


class SummonBicycleSkill(CycleSummonSkill):
    summon_class = BicycleSummon

    def ai_open_space_score(self, adjacent_open: int) -> float:
        return adjacent_open * 5.0 - (80.0 if adjacent_open == 0 else 0.0)

    def __init__(self) -> None:
        super().__init__(
            "summon_bicycle",
            "二轮车",
            "普通技能：2 轮一次；在周围召唤攻3守3速5范1、攻击后重置移动的二轮车。",
            cooldown_turns=2,
            target_mode="cell",
        )
