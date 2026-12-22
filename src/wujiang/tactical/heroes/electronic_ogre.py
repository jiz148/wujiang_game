"""R227 Electronic Ogre: independent moving shields and their owner-side charge."""

from __future__ import annotations

from math import floor
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, MoveContext, Position, Skill, Stats,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import payload_position, positions_to_dict


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None
                and not unit.banished)


class ElectronicShieldSpeed(Trait):
    def __init__(self) -> None:
        super().__init__("无限速", "在当前有限棋盘内移动没有距离上限，路径仍须合法。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name != "speed" or self.owner is None:
            return value
        battle_ref = getattr(self.owner, "_battle_ref", None)
        battle = battle_ref() if battle_ref is not None else None
        return max(value, float(battle.width * battle.height * 2)) if battle is not None else value


class ElectronicShield(AbstractHero):
    hero_code = "electronic_shield"
    hero_name = "电子盾"
    role = "召唤物"
    attribute = ""
    race = ""
    level = 1
    base_stats = Stats(attack=0, defense=5, speed=1, attack_range=1, mana=0)
    raw_trait_text = "速无限；跟随召唤者移动"

    def __init__(self, player_id: int, *, unit_id: str | None = None) -> None:
        super().__init__(player_id, unit_id=unit_id, is_summon=True)
        self.stat_minimums["attack"] = 0

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [ElectronicShieldSpeed()]


class OgreShieldNetwork(StatusEffect):
    """The skill-created relation persists after its last shield is destroyed."""

    def __init__(self) -> None:
        super().__init__("电子计数点", "电子盾存续时免伤；每次失盾守翻倍并积累一枚电子计数点。")
        self.defense_factor = 1.0
        self.count = 0

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["count"] = self.count
        data["defense_factor"] = self.defense_factor
        return data

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value * self.defense_factor if stat_name == "defense" else value

    def shields(self, battle: Battle) -> list[ElectronicShield]:
        owner = self.owner
        if owner is None:
            return []
        return [unit for unit in battle.player_units(owner.player_id)
                if isinstance(unit, ElectronicShield) and _present(unit)
                and unit.summoner_id == owner.unit_id]

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and self.shields(battle):
            ctx.raw_damage = 0.0
            ctx.modifier_receipts.add("electronic_shield_protection")

    def on_owned_summon_destroyed(self, battle: Battle, summon: Unit) -> None:
        if not isinstance(summon, ElectronicShield) or summon.summoner_id != self.owner.unit_id:
            return
        self.defense_factor *= 2.0
        self.count += 1
        battle.log_public_event(
            f"{self.owner.name} 的电子盾破坏：守翻倍，电子计数点 {self.count}。",
            source=self.owner, target=summon,
        )

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if ctx.unit is not owner or not _present(owner) or "electronic_shield_follow" in ctx.tags:
            return
        for shield in self.shields(battle):
            if battle.distance_between_units(owner, shield) <= 1:
                continue
            max_steps = battle.width * battle.height * 2
            reachable = battle.reachable_positions(shield, max_distance=max_steps)
            if not reachable:
                continue
            nearby = [cell for cell in reachable if cell.distance_to(owner.position) <= 1]
            candidates = nearby or reachable
            paths: list[tuple[int, int, int, int, Position]] = []
            for cell in candidates:
                try:
                    length = len(battle.find_path(shield, cell, max_distance=max_steps)) - 1
                except ActionError:
                    continue
                paths.append((0 if nearby else cell.distance_to(owner.position),
                              length, cell.y, cell.x, cell))
            if not paths:
                continue
            destination = min(paths)[-1]
            try:
                battle.move_unit(shield, destination, via_skill=True, forced=True,
                                 max_distance=max_steps, tags={"electronic_shield_follow"})
            except ActionError:
                continue


def _network(actor: Unit) -> OgreShieldNetwork | None:
    status = actor.get_status("电子计数点")
    return status if isinstance(status, OgreShieldNetwork) else None


class FlyingShieldSkill(Skill):
    public_summon_type = ElectronicShield
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("flying_shield", "飞盾",
                         "守为正偶数时可用；选身体外邻合法格召电子盾，本体守除以2；"
                         "电子盾存续时本体免伤，盾破坏时守翻倍并获得电子计数点。",
                         target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        probe = ElectronicShield(actor.player_id, unit_id="electronic_shield-preview")
        probe.summoner_id = actor.unit_id
        if not battle.unit_entry_allowed(probe)[0]:
            return []
        return sorted((cell for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                       if (dx or dy) and battle.in_bounds(cell := actor.position.offset(dx, dy))
                       and battle.can_place_unit(probe, cell, mover=probe)),
                      key=lambda cell: (cell.y, cell.x))

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Position:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError("飞盾落格不合法。")
        return cell

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        defense = actor.stat("defense")
        if defense < 2 or not defense.is_integer() or int(defense) % 2:
            return False, "当前守必须是正偶数且至少为2。"
        if not self.destinations(battle, actor):
            return False, "身体外邻没有合法的电子盾落格。"
        if payload is not None and "x" in payload:
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": positions_to_dict(battle.unit_cells(actor)),
                "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [self.selected(battle, actor, payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        network = _network(actor)
        existing = network.shields(battle) if network else []
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearest = min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=9)
        danger = min((battle.distance_between_units(actor, enemy) for enemy in enemies), default=9)
        return ((45.0 if not existing else 12.0) + max(0, 5 - danger) * 18.0
                + max(0, nearest - 1) * 2.0 - max(0, 5 - nearest) * 3.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            cell = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            battle.log_public_event(f"{actor.name} 的飞盾落格失效。", source=actor)
            return
        shield = ElectronicShield(actor.player_id)
        battle.summon_unit(shield, cell, summoner=actor)
        network = _network(actor)
        if network is None:
            network = OgreShieldNetwork()
            actor.add_status(network, source=actor)
        network.defense_factor *= 0.5
        battle.log_public_event(f"{actor.name} 召唤电子盾，当前守除以2。", source=actor, target=shield)


class OgrePowerTrait(Trait):
    def __init__(self) -> None:
        super().__init__("电子食人魔2", "本人普攻或主动伤害技能锁定其他单位时，结算攻增加目标攻的一半，向下取整。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.source is not self.owner or ctx.target is self.owner or ctx.raw_damage is not None
                or ctx.from_field_effect or not (ctx.is_skill or "attack" in ctx.tags)):
            return
        bonus = floor(ctx.target.stat("attack") / 2)
        if bonus > 0:
            ctx.attack_power += bonus
            ctx.modifier_receipts.add("electronic_ogre_power")


class ElectronicOgreTwoSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("electronic_ogre_two", "电子食人魔2",
                         "需要至少2枚电子计数点；本场一次，永久获得对目标攻值的一半增攻特性。",
                         max_uses_per_battle=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not (network := _network(actor)) or network.count < 2:
            return False, "需要至少两枚电子计数点。"
        return True, ""

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        close = [unit for unit in enemies if battle.distance_between_units(actor, unit)
                 <= actor.targeting_range() + 1]
        return 30.0 + sum(floor(unit.stat("attack") / 2) * 22.0 for unit in close[:2])

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.traits.append(OgrePowerTrait().bind(actor))
        battle.log_public_event(f"{actor.name} 使用【电子食人魔2】，获得{actor.traits[-1].display_label()}。", source=actor)
