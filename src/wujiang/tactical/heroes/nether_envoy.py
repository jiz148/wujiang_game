"""R090 Nether Envoy: linked seeds, chosen nurture, and narrow skill immunity."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, Skill, Stats, StatusEffect,
    Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import DrainManaSkill, payload_position, positions_to_dict
from wujiang.tactical.heroes.kanzaki import SummonFollowerSkill
from wujiang.tactical.heroes.mechanics.foundation import BasicAttackPierceTrait
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


STATS = {"attack": "攻", "defense": "守", "speed": "速", "attack_range": "范", "mana": "魔"}


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class NetherSeedDrainSkill(DrainManaSkill):
    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if (not _present(target) or target.player_id == actor.player_id
                or not battle.unit_target_in_range_and_line(actor, target, actor.targeting_range())):
            raise ActionError("魔种吸魔须选范内敌方单位。")
        checked = battle.validate_target(actor, target, action_name="魔种吸魔", is_skill=True,
                                         is_hostile=True, record_effect_on_validation=False)
        if checked.cancelled:
            battle.log(checked.reason)
            return
        from wujiang.tactical.heroes.common import is_mana_drain_immune
        if is_mana_drain_immune(target):
            battle.log_public_event(f"{target.name} 无法被魔种吸魔。", source=actor, target=target)
            return
        lost = target.drain_mana(1.0)
        envoy = battle.units.get(getattr(actor, "origin_envoy_id", ""))
        if _present(envoy):
            envoy.gain_mana(lost)
        if lost > 0:
            battle.record_skill_effect(target)
        battle.log_public_event(f"{actor.name} 从 {target.name} 吸取 {lost:g} 魔并交给召唤者。",
                                source=actor, target=target)


class NetherSeedBond(Trait):
    def __init__(self) -> None:
        super().__init__("魔种同源", "读取同源培育成长；普攻破魔；击毁敌人后原地繁殖。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        growth = getattr(owner, "nether_growth", {}) if owner is not None else {}
        return value + float(growth.get(stat_name, 0))

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        result = super().to_public_dict(battle)
        result["growth"] = dict(getattr(self.owner, "nether_growth", {}))
        return result

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        seed = self.owner
        if (not _present(seed) or getattr(destroyed_unit, "_destroying_source_unit_id", None) != seed.unit_id
                or destroyed_unit.last_position is None):
            return
        offspring = NetherSeed(seed.player_id, seed.origin_envoy_id, seed.nether_growth)
        cell = destroyed_unit.last_position
        if not battle.can_place_unit(offspring, cell):
            return
        envoy = battle.units.get(seed.origin_envoy_id)
        battle.summon_unit(offspring, cell, summoner=envoy if _present(envoy) else seed)
        battle.log_public_event(f"{seed.name} 击破 {destroyed_unit.name}，在原地繁殖魔种。",
                                source=seed, target=offspring)


class NetherSeed(AbstractHero):
    hero_code = "nether_envoy_seed"
    hero_name = "魔种"
    role = "召唤物"
    attribute = "暗"
    race = "恶魔"
    level = 1
    base_stats = Stats(attack=3, defense=3, speed=3, attack_range=1, mana=0)
    raw_skill_text = "吸魔（所得魔交给召唤者）"
    raw_trait_text = "普攻破魔；击毁敌人后原地繁殖；同源魔种共享培育能力"

    def __init__(self, player_id: int, origin_envoy_id: str, growth: dict[str, int]) -> None:
        self.origin_envoy_id = origin_envoy_id
        self.nether_growth = dict(growth)
        super().__init__(player_id, is_summon=True)
        self.current_mana = float(self.nether_growth.get("mana", 0))

    def build_skills(self) -> list[Skill]:
        return [NetherSeedDrainSkill()]

    def build_traits(self) -> list[Trait]:
        return [BasicAttackPierceTrait(), NetherSeedBond()]


class NetherGrowthTrait(Trait):
    def __init__(self) -> None:
        super().__init__("魔种培育记录", "同源魔种共享累积的永久能力成长。")
        self.seed_growth = {stat: 0 for stat in STATS}

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        result = super().to_public_dict(battle)
        result["seed_growth"] = dict(self.seed_growth)
        return result

    def seeds(self, battle: Battle) -> list[NetherSeed]:
        owner = self.owner
        return [unit for unit in battle.all_units()
                if isinstance(unit, NetherSeed) and unit.origin_envoy_id == owner.unit_id
                and _present(unit)] if owner is not None else []

class NetherNeighborWardTrait(Trait):
    def __init__(self) -> None:
        super().__init__("邻种守护", "己方同源魔种一周内，仅免疫技能非伤害效果。")

    def blocks_skill_non_damage_effects(self) -> bool:
        owner = self.owner
        if not _present(owner):
            return False
        reference = getattr(owner, "_battle_ref", None)
        battle = reference() if reference is not None else None
        return bool(battle is not None and any(
            battle.distance_between_units(owner, seed) <= 1
            for seed in _envoy_trait(owner).seeds(battle)))

    def accepts_status(self, status: StatusEffect) -> bool:
        return not (self.blocks_skill_non_damage_effects()
                    and getattr(status, "is_skill_effect", False))


class NetherAttackLifestealTrait(BasicAttackPierceTrait):
    def __init__(self) -> None:
        super().__init__()
        self.name = "冥府普攻吸血"
        self.description = "普攻破魔，造成血量伤害后回血1/4。"

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (_present(owner) and ctx.source is owner and not ctx.is_skill
                and "attack" in ctx.tags and ctx.actual_damage > 0):
            battle.heal(HealContext(source=owner, target=owner, amount=0.25,
                                    action_name="冥府普攻吸血", effect_source=self))


class NetherSeedDeathHealTrait(Trait):
    def __init__(self) -> None:
        super().__init__("魔种毁灭回生", "本人召唤的任一同源魔种被破坏后，回血1/4。")

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        owner = self.owner
        if (_present(owner) and isinstance(destroyed_unit, NetherSeed)
                and destroyed_unit.origin_envoy_id == owner.unit_id):
            battle.heal(HealContext(source=owner, target=owner, amount=0.25,
                                    action_name="魔种毁灭回生", effect_source=self))


class NetherSeedSkill(SummonFollowerSkill):
    public_summon_type = NetherSeed
    ai_nonhostile_throttle_exempt = True
    simple_repeatable_limit = 2

    def __init__(self) -> None:
        super().__init__()
        self.code = "nether_seed"
        self.name = "魔种"
        self.description = "费2魔在外邻合法格召唤魔种；每3本人轮有一次免费召唤。"
        self.mana_cost = 2.0
        self.max_uses_per_turn = None
        self.owner_turns_started = 0
        self.last_free_owner_turn = -2

    def on_owner_turn_start(self, battle: Battle) -> None:
        super().on_owner_turn_start(battle)
        self.owner_turns_started += 1

    def free_available(self) -> bool:
        return self.owner_turns_started - self.last_free_owner_turn >= 3

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self.free_available() else 2.0

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        free = self.free_available()
        super().prepay_resources(battle, actor, payload)
        if free:
            self.last_free_owner_turn = self.owner_turns_started
            battle.log_public_event(f"{actor.name} 免费召唤魔种。", source=actor)

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        body = set(battle.unit_cells(actor))
        probe = NetherSeed(actor.player_id, actor.unit_id, _envoy_trait(actor).seed_growth)
        return sorted((cell for cell in set(square_around_cells(battle, body, 1)) - body
                       if battle.can_place_unit(probe, cell)), key=lambda cell: (cell.y, cell.x))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["free_use_available"] = self.free_available()
        result["mana_cost"] = self.mana_cost_for_payload(battle, actor, {})
        return result

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        active = len(_envoy_trait(actor).seeds(battle))
        placement = super().ai_payload_value(battle, actor, payload)
        return placement + 17.0 - 14.0 * active - 15.0 * self.mana_cost_for_payload(battle, actor, payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的魔种落格已失效。", source=actor)
            return
        seed = NetherSeed(actor.player_id, actor.unit_id, _envoy_trait(actor).seed_growth)
        battle.summon_unit(seed, cell, summoner=actor)


def _envoy_trait(actor: Unit) -> NetherGrowthTrait:
    return next(trait for trait in actor.traits if isinstance(trait, NetherGrowthTrait))


class NetherNurtureSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("nether_nurture", "魔府培育",
                         "每本人轮一次；自身失去1/4血，选择一项能力令所有同源魔种永久+1，可叠加。",
                         max_uses_per_turn=1, target_mode="cell")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and any(key in payload for key in ("choice_code", "cells", "x")):
            if str(payload.get("choice_code") or "") not in STATS:
                return False, "请选择要培育的能力值。"
            if actor.position not in battle.payload_positions(payload, "cells"):
                return False, "请选择本体格确认培育。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cell = actor.position.to_dict() if actor.position is not None else None
        return {"cells": [cell] if cell else [], "target_unit_ids": [actor.unit_id],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "choice_pattern", "ordered": False,
                              "choices": [{"code": stat, "label": f"{label}+1",
                                           "patterns": [[cell]] if cell else []}
                                          for stat, label in STATS.items()],
                              "choice_prompt": "选择全体同源魔种永久增加的能力。",
                              "cell_prompt": "点击冥府使者确认培育。"}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [actor.position] if actor.position is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if actor.position is None:
            return []
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "choice_code": stat, "cells": [actor.position.to_dict()]}
                for stat in STATS]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        stat = str(payload.get("choice_code") or "")
        if stat not in STATS or actor.current_hp <= 0.25:
            return -1000.0
        seeds = _envoy_trait(actor).seeds(battle)
        if not seeds:
            return -1000.0
        weight = {"attack": 35.0, "defense": 18.0, "speed": 12.0,
                  "attack_range": 22.0, "mana": 5.0}[stat]
        return weight * min(4, len(seeds)) - 28.0 - (25.0 if actor.current_hp <= 0.5 else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        stat = str(payload.get("choice_code") or "")
        if stat not in STATS:
            raise ActionError("魔府培育需要选择一项能力。")
        battle.resolve_damage(DamageContext(
            source=actor, target=actor, attack_power=0.0, raw_damage=0.25,
            raw_damage_was_explicit=True, is_skill=False, action_name="魔府培育血费",
            ignore_shield=True, ignore_magic_immunity=True, ignore_physical_immunity=True,
            tags={"nether_nurture", "self_cost"},
        ))
        if not _present(actor):
            return
        trait = _envoy_trait(actor)
        trait.seed_growth[stat] += 1
        for seed in trait.seeds(battle):
            seed.nether_growth[stat] += 1
            if stat == "mana":
                seed.gain_mana(1)
        battle.log_public_event(f"{actor.name} 培育全体同源魔种：{STATS[stat]}+1。", source=actor)


