"""R083 D。龙骑：独立复制、受体诅咒及定向追猎幻影。"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, Skill, Stats, StatusEffect,
    TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import payload_target_unit, positions_to_dict
from wujiang.tactical.heroes.mechanics.clone_split import SplitSkill, link_clone_health


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class DragonRiderCopy(AbstractHero):
    """An acting copy whose mana and skill use history are independent of its source."""

    hero_code = "dragon_rider_copy"
    is_unit_copy = True
    sync_health_with_source = True
    hero_name = "D。龙骑"
    base_stats = Stats(attack=4, defense=4, speed=4, attack_range=1, mana=5)

    def __init__(self, player_id: int, source: Unit) -> None:
        self.hero_name, self.hero_title = source.name, source.title
        self.role, self.attribute, self.race, self.level = (
            source.role, source.attribute, source.race, source.level)
        self.base_stats = Stats(
            attack=source.base_stats.attack, defense=source.base_stats.defense,
            speed=source.base_stats.speed,
            attack_range=source.base_stats.attack_range, mana=source.base_stats.mana,
        )
        self.base_footprint_offsets = list(source.base_footprint_offsets)
        self.footprint_offsets = list(source.footprint_offsets)
        self.raw_skill_text, self.raw_trait_text = source.raw_skill_text, source.raw_trait_text
        self._copy_skills = source.build_skills()
        original_skills = source.skill_map()
        for skill in self._copy_skills:
            previous = original_skills.get(skill.code)
            if previous is not None:
                for key in ("uses_this_turn", "uses_this_battle", "cooldown_remaining"):
                    setattr(skill, key, getattr(previous, key))
        self._copy_traits = source.build_traits()
        super().__init__(player_id, is_summon=True)
        self.max_health, self.current_hp = source.max_health, source.current_hp
        self.current_mana, self.mana_points = source.current_mana, source.mana_points
        self.allow_unbounded_mana = source.allow_unbounded_mana

    def build_skills(self) -> list[Skill]:
        return self._copy_skills

    def build_traits(self) -> list[Trait]:
        return self._copy_traits


class DragonRiderSplitSkill(SplitSkill):
    placement_name = "复制体"
    clone_count = 1
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__()
        self.code, self.name = "dragon_rider_split", "分裂"
        self.description = "本场一次；范内复制一个可独立行动、独立使用魔力的自己。"
        self.mana_cost = 0
        self.max_uses_per_battle = 1
        self.max_uses_per_turn = None

    def _clone_probe(self, actor: Unit) -> DragonRiderCopy:
        return DragonRiderCopy(actor.player_id, actor)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destinations = (battle.payload_positions(payload, "declared_clone_cells")
                        or self.selected_destinations(battle, actor, payload))
        if len(destinations) != 1 or not battle.can_place_unit(self._clone_probe(actor), destinations[0]):
            battle.log_public_event(f"{actor.name} 的分裂落格已被占用。", source=actor)
            return
        copy = self._clone_probe(actor)
        battle.summon_unit(copy, destinations[0], summoner=actor)
        link_clone_health(battle, actor, copy)
        battle.log_public_event(f"{actor.name} 分裂出独立魔力的同名单位。", source=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_destinations(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        distance = min((battle.unit_distance_to_cell(enemy, cells[0]) for enemy in enemies), default=5)
        # A permanent acting copy brings its own mana and future actions.
        # Keep this one-battle investment ahead of the repeatable decoy split.
        return 100.0 - 4.0 * distance

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.can_use(battle, actor)[0]:
            return []
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        ranked = sorted(self.legal_destinations(battle, actor), key=lambda cell: (
            min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=5),
            cell.y, cell.x))
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "cells": [cell.to_dict()]}
                for cell in ranked[:12]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class EvilDragonPhantom(AbstractHero):
    hero_code = "evil_dragon_phantom"
    hero_name = "恶龙幻影"
    base_stats = Stats(attack=1, defense=1, speed=1, attack_range=1, mana=0)

    def __init__(self, player_id: int, mirrored: Unit) -> None:
        self.mirrored_id = mirrored.unit_id
        self.role, self.attribute, self.race, self.level = (
            mirrored.role, mirrored.attribute, mirrored.race, mirrored.level)
        self.base_stats = Stats(
            attack=mirrored.stat("attack"), defense=mirrored.stat("defense"),
            speed=mirrored.stat("speed"), attack_range=mirrored.targeting_range(),
            mana=mirrored.max_mana(),
        )
        self.base_footprint_offsets = list(mirrored.base_footprint_offsets)
        self.footprint_offsets = list(mirrored.footprint_offsets)
        self._mirrored_traits = mirrored.build_traits()
        self.raw_trait_text = mirrored.raw_trait_text
        super().__init__(player_id, is_summon=True)
        self.current_hp = mirrored.current_hp
        self.current_mana = mirrored.current_mana

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [*self._mirrored_traits, PhantomPursuitTrait(self.mirrored_id)]


class PhantomPursuitTrait(Trait):
    def __init__(self, mirrored_id: str) -> None:
        super().__init__("恶龙幻影追猎", "只可对对应受诅咒单位造成伤害；该单位破坏时幻影随之破坏。")
        self.mirrored_id = mirrored_id

    def can_attack_target(self, battle: Battle, actor: Unit, target: Unit) -> tuple[bool, str]:
        return (True, "") if target.unit_id == self.mirrored_id else (False, "幻影只能攻击对应单位。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and ctx.target.unit_id != self.mirrored_id:
            ctx.cancelled = True
            ctx.reason = "幻影只能伤害对应单位。"

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if destroyed_unit.unit_id == self.mirrored_id and _present(self.owner):
            self.owner.current_hp = 0
            self.owner.alive = False


class EvilDragonCurseStatus(StatusEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("恶龙诅咒", "每次普攻自身魔-1，施术者魔+1。即使自身魔为0，施术者仍可回魔。使用主动技能后出现仅追猎自己的恶龙幻影。",
                         duration=2, tick_scope="owner_turn_end")
        self.source_unit_id = source_unit_id

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner:
            return
        source = battle.units.get(self.source_unit_id)
        if not _present(source):
            return
        lost = actor.drain_mana(1)
        gained = source.gain_mana(1)
        if lost > 0 or gained > 0:
            battle.log_public_event(
                f"【恶龙诅咒】{actor.name} 失去 {lost:g} 魔，{source.name} 回复 {gained:g} 魔。",
                source=source, target=actor,
            )

    def on_any_skill_declared(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        if actor is not self.owner or skill.timing != "active":
            return
        source = battle.units.get(self.source_unit_id)
        if not _present(source) or not _present(actor):
            return
        phantom = EvilDragonPhantom(source.player_id, actor)
        cells = [Position(x, y) for x in range(battle.width) for y in range(battle.height)
                 if battle.unit_distance_to_cell(actor, Position(x, y)) <= 1
                 and battle.can_place_unit(phantom, Position(x, y))]
        if not cells:
            return
        cells.sort(key=lambda cell: (battle.unit_distance_to_cell(source, cell), cell.y, cell.x))
        battle.summon_unit(phantom, cells[0], summoner=source)
        battle.log_public_event(f"{actor.name} 使用主动技能后出现恶龙幻影。", source=source, target=actor)


class EvilDragonCurseSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("evil_dragon_curse", "恶龙诅咒",
                         "每2本人轮一次，范6，破魔，持续2轮，不可叠加。目标每次普攻时目标魔-1，施术者魔+1，两者独立结算。目标使用主动技能后召唤恶龙幻影。",
                         cooldown_turns=2, target_mode="enemy")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 6

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.distance_between_units(actor, unit) <= 6
                and not unit.has_status("恶龙诅咒")]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok or not payload or not payload.get("target_unit_id"):
            return ok, reason
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return (True, "") if target in self.targets(battle, actor) else (False, "诅咒目标无效或已被诅咒。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([unit.position for unit in targets]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        unit = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [unit] if unit in self.targets(battle, actor) else []

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        if target not in self.targets(battle, actor):
            return
        result = battle.validate_target(actor, target, action_name=self.name,
                                        is_skill=True, is_hostile=True,
                                        ignore_shield=True)
        if result.cancelled:
            return
        target.add_status(EvilDragonCurseStatus(actor.unit_id), source=actor)
        battle.log_public_event(f"{actor.name} 对 {target.name} 施加恶龙诅咒。", source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.can_use(battle, actor)[0]:
            return []
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: Any = None,
                                  shared: Any = None, action: Any = None) -> bool:
        return bool(self.get_target_units_for_payload(battle, actor, payload))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        target = targets[0]
        return 23.0 + 5.0 * min(target.current_mana, 3) + 10.0 * len(target.action_skills())

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class DragonRiderFollowupTrait(Trait):
    def __init__(self) -> None:
        super().__init__("龙骑追击", "己方同名单位及其召唤物共享本回合攻击记录。普攻追击同一目标时破魔。")
        self._attack_scope: tuple[int, int, str] | None = None
        self._attacked_ids: set[str] = set()

    def _scope(self, battle: Battle) -> tuple[int, int, str]:
        return battle.turn_number, self.owner.player_id, self.owner.name

    def on_enter_battle(self, battle: Battle) -> None:
        # A copy created after an attack missed that notification. Seed its own
        # record without sharing mutable trait state or changing entry readiness.
        owner = self.owner
        if owner is None:
            return
        self._attack_scope = self._scope(battle)
        self._attacked_ids = set()
        for ally in battle.player_units(owner.player_id):
            if ally is owner or ally.name != owner.name:
                continue
            for trait in ally.traits:
                if isinstance(trait, DragonRiderFollowupTrait) and trait._attack_scope == self._attack_scope:
                    self._attacked_ids.update(trait._attacked_ids)

    def _shares_attacks(self, battle: Battle, actor: Unit) -> bool:
        # Follow summoning, not the turn controller: a borrowed ally does not
        # become a summon just because it acts on this hero's turn.
        owner = self.owner
        if owner is None:
            return False
        seen = set()
        unit = actor
        while unit is not None and unit.player_id == owner.player_id and unit.unit_id not in seen:
            if unit.name == owner.name:
                return True
            seen.add(unit.unit_id)
            unit = battle.units.get(unit.summoner_id or "")
        return False

    def _qualifies(self, battle: Battle, target: Unit) -> bool:
        return (self.owner is not None and self._attack_scope == self._scope(battle)
                and target.unit_id in self._attacked_ids)

    def on_any_basic_attack_finished(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any], damage_contexts: list[DamageContext],
                                     missed: bool) -> None:
        if payload.get("basic_attack_cancelled") or not self._shares_attacks(battle, actor):
            return
        scope = self._scope(battle)
        if self._attack_scope != scope:
            self._attack_scope = scope
            self._attacked_ids = set()
        # A shield can absorb the entire attack. Record the recipient even
        # then, but don't also mark a rider whose mount took the hit.
        if damage_contexts:
            self._attacked_ids.update(ctx.target.unit_id for ctx in damage_contexts)
        elif target_id := payload.get("target_unit_id"):
            self._attacked_ids.add(str(target_id))

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.actor is self.owner and not ctx.is_skill and self._qualifies(battle, ctx.target):
            ctx.ignore_shield = True

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.source is self.owner and not ctx.is_skill and "attack" in ctx.tags
                and self._qualifies(battle, ctx.target)):
            ctx.ignore_shield = True
