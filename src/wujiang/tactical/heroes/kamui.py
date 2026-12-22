"""R293 Kamui: point economy, bonded wind hawks, and piercing wind lines."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, MoveContext, Position, Skill, Stats,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.kanzaki import SummonFollowerSkill
from wujiang.tactical.heroes.mechanics.h1_line_damage import H1LineDamageSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import (
    apply_piercing_status_effect, damage_followup_effect_applies,
)
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


class KamuiWindHawk(AbstractHero):
    hero_code = "kamui_wind_hawk"
    hero_name = "熏风之使者。风鹰"
    role = "召唤物"
    attribute = "风"
    race = "飞鸟"
    level = 1
    base_stats = Stats(attack=4, defense=4, speed=4, attack_range=3, mana=0)
    raw_skill_text = ""
    raw_trait_text = "飞行；与神威互相沿最短合法路径跟进。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.flying = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []


class KamuiLetterSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("kamui_letter", "熏风之来信", "每本人轮一次，不费魔；魔力点+1。",
                         max_uses_per_turn=1, target_mode="self")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        gained = actor.gain_mana_points(1)
        battle.log_public_event(f"{actor.name} 收到熏风之来信，魔力点+{gained:g}。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 50.0 if actor.mana_points < 1 else 29.0 if actor.mana_points < 3 else 10.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class KamuiHawkSkill(SummonFollowerSkill):
    public_summon_type = KamuiWindHawk

    def __init__(self) -> None:
        super().__init__()
        self.code = "kamui_hawk"
        self.name = "熏风之使者。风鹰"
        self.description = "每本人轮最多一次；费1魔力点，在外邻合法格召唤攻4守4速4范3的飞行风鹰。"
        self.max_uses_per_turn = 1
        self.mana_cost = 0

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        body = set(battle.unit_cells(actor))
        probe = KamuiWindHawk(actor.player_id)
        return sorted((cell for cell in set(square_around_cells(battle, body, 1)) - body
                       if battle.can_place_unit(probe, cell)), key=lambda cell: (cell.y, cell.x))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (False, "召唤风鹰需要1魔力点。") if actor.mana_points < 1 else (True, "")

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        if actor.mana_points < 1:
            raise ActionError("召唤风鹰需要1魔力点。")
        super().prepay_resources(battle, actor, payload)
        actor.spend_mana_points(1)

    def mana_cost_text(self) -> str | None:
        return "费 1 魔力点"

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["mana_point_cost"] = 1
        return data

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        existing = sum(isinstance(unit, KamuiWindHawk) and unit.summoner_id == actor.unit_id
                       and _present(unit) for unit in battle.player_units(actor.player_id))
        return super().ai_payload_value(battle, actor, payload) - existing * 36.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = Position(int(payload["x"]), int(payload["y"]))
        if cell not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的风鹰落格已失效。", source=actor)
            return
        bird = KamuiWindHawk(actor.player_id)
        battle.summon_unit(bird, cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 召唤飞行风鹰。", source=actor, target=bird)


class KamuiYashaStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("夜叉封足", "三个本人轮不能普通移动或使用位移技能。",
                         duration=3, tick_scope="owner_turn_end")

    @property
    def prevents_movement(self) -> bool:
        return True

    def can_use_normal_move(self, battle: Battle, actor: Unit,
                            destination: Position | None = None) -> tuple[bool, str]:
        return False, "夜叉封足期间不能移动。"

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (True, "夜叉封足期间不能用位移技能。") if skill.is_displacement_skill else (False, "")

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is self.owner:
            ctx.cancelled = True
            ctx.reason = "夜叉封足期间不能移动。"


class _KamuiWindLine(H1LineDamageSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    piercing_damage = True

    def __init__(self, code: str, name: str, description: str, *, length: int,
                 point_cost: int, max_uses_per_turn: int | None = None,
                 cooldown_turns: int = 0) -> None:
        super().__init__(code, name, description, length=length,
                         max_uses_per_turn=max_uses_per_turn, cooldown_turns=cooldown_turns)
        self.point_cost = point_cost

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (False, "魔力点不足。") if actor.mana_points < self.point_cost else (True, "")

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        if actor.mana_points < self.point_cost:
            raise ActionError("魔力点不足。")
        super().prepay_resources(battle, actor, payload)
        if self.point_cost:
            actor.spend_mana_points(self.point_cost)

    def mana_cost_text(self) -> str | None:
        return f"费 {self.point_cost} 魔力点" if self.point_cost else "不费魔"

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["mana_point_cost"] = self.point_cost
        return data

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_area_cells": positions_to_dict(super().chosen_cells(battle, actor, payload)),
                "ignore_shield": True}

    def chosen_cells(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return battle.payload_positions(payload, "declared_area_cells") or super().chosen_cells(battle, actor, payload)

    def resolve_hit(self, battle: Battle, actor: Unit, target: Unit,
                    cells: list[Position]) -> DamageContext:
        return battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"),
            is_skill=True, ignore_shield=self.piercing_damage, action_name=self.name,
            area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
            tags={"skill", "attack", self.code},
        ))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, ValueError, TypeError):
            return -1000.0
        value = -10.0 - self.point_cost * 10.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.player_id == actor.player_id:
                value -= 60.0
            elif not target.magic_immunity:
                value += 32.0 + min(target.stat("attack"), 6) * 3.0
        return value

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class KamuiYashaSkill(_KamuiWindLine):
    piercing_damage = False

    def __init__(self) -> None:
        super().__init__("kamui_yasha", "夜叉",
                         "每本人轮最多两次；费1魔力点；身前直线5格正常伤害，附带破魔封移动和位移技能3轮。",
                         length=5, point_cost=1, max_uses_per_turn=2)

    def resolve_hit(self, battle: Battle, actor: Unit, target: Unit,
                    cells: list[Position]) -> DamageContext:
        result = super().resolve_hit(battle, actor, target, cells)
        recipient = result.target
        if (damage_followup_effect_applies(result, allow_on_shield_break=True)
                and _present(recipient) and recipient.player_id != actor.player_id):
            apply_piercing_status_effect(
                battle, actor, recipient, action_name=self.name,
                status=KamuiYashaStatus(), is_skill=True,
                tags={"skill", self.code}, consume_shield=not result.shield_consumed,
                cannot_evade=False,
            )
        return result


class KamuiClawSkill(_KamuiWindLine):
    def __init__(self) -> None:
        super().__init__("kamui_claw", "熏风之爪",
                         "每两本人轮一次；身前直线3格破魔伤；正式使用后魔力点+3。",
                         length=3, point_cost=0, cooldown_turns=2)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        super().execute(battle, actor, payload)
        gained = actor.gain_mana_points(3)
        battle.log_public_event(f"{actor.name} 的熏风之爪使魔力点+{gained:g}。", source=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return super().ai_payload_value(battle, actor, payload) + (38.0 if actor.mana_points < 2 else 17.0)


class KamuiBondTrait(Trait):
    def __init__(self) -> None:
        super().__init__("熏风同进", "风鹰和召唤者任一移动后，超出周围一格则另一方循最短合法路径尽量跟进。")

    def hawks(self, battle: Battle) -> list[KamuiWindHawk]:
        owner = self.owner
        if owner is None:
            return []
        return [unit for unit in battle.player_units(owner.player_id)
                if isinstance(unit, KamuiWindHawk) and unit.summoner_id == owner.unit_id
                and _present(unit)]

    def _approach(self, battle: Battle, follower: Unit, leader: Unit) -> None:
        if battle.distance_between_units(follower, leader) <= 1:
            return
        speed = max(1, int(follower.stat("speed")))
        options = battle.reachable_positions(follower, max_distance=speed)
        ranked: list[tuple[tuple[int, int, int, int, int], Position]] = []
        leader_cells = battle.unit_cells(leader)
        for cell in options:
            try:
                steps = len(battle.find_path(follower, cell, max_distance=speed)) - 1
            except ActionError:
                continue
            distance = min(cell.distance_to(part) for part in leader_cells)
            key = ((0, steps, distance, cell.y, cell.x) if distance <= 1
                   else (1, distance, steps, cell.y, cell.x))
            ranked.append((key, cell))
        if not ranked:
            return
        destination = min(ranked)[1]
        if destination == follower.position:
            return
        try:
            battle.move_unit(follower, destination, via_skill=True, forced=True,
                             max_distance=speed, tags={"kamui_bond_follow"})
        except ActionError:
            return

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if not _present(owner) or "kamui_bond_follow" in ctx.tags:
            return
        hawks = self.hawks(battle)
        if ctx.unit is owner:
            for hawk in hawks:
                self._approach(battle, hawk, owner)
        elif ctx.unit in hawks:
            self._approach(battle, owner, ctx.unit)
            for hawk in hawks:
                if hawk is not ctx.unit:
                    self._approach(battle, hawk, owner)


class KamuiKillPointTrait(Trait):
    def __init__(self) -> None:
        super().__init__("破敌之风", "本人真正击毁一个敌方单位后魔力点+2。")

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        owner = self.owner
        if (owner is None or source_unit_id != owner.unit_id
                or destroyed_unit.player_id == owner.player_id):
            return
        gained = owner.gain_mana_points(2)
        battle.log_public_event(f"{owner.name} 击毁 {destroyed_unit.name}，魔力点+{gained:g}。",
                                source=owner, target=destroyed_unit)
