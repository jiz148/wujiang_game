"""R230 Seahorse Knight: a short spear bind and sea-fuelled twin copies."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Skill, Stats, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.clone_split import SplitSkill, link_clone_health


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


class SeaSpearBind(StatusEffect):
    def __init__(self) -> None:
        super().__init__("海神刺封移", "下个本人进攻轮结束前不能移动或使用位移技能。",
                         duration=1, tick_scope="owner_turn_end")

    @property
    def prevents_movement(self) -> bool:
        return True

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.is_displacement_skill:
            return True, "海神刺期间不能使用位移技能。"
        return False, ""


class SeaSpearSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("seahorse_spear", "海神刺", "每本人轮一次；范2单体技能攻击，命中后封锁下一进攻轮的移动与位移技能。",
                         max_uses_per_turn=1, target_mode="enemy")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 2

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, 2)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "海神刺范内没有合法敌人。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                target.unit_id for target in targets}:
            return False, "海神刺目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.magic_immunity:
            return -1000.0
        if target.total_shields() > 0 or target.dodge_charges > 0:
            return 4.0
        damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
        mobility = 0 if target.cannot_move else min(5, target.normal_move_distance())
        displacement = sum(skill.is_displacement_skill for skill in target.skills)
        return damage * 75.0 + mobility * 7.0 + min(2, displacement) * 12.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return target in self.targets(battle, actor) and not target.magic_immunity

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        if target not in self.targets(battle, actor):
            return
        result = battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
            action_name=self.name, tags={"skill", self.code},
        ))
        recipient = result.target
        if result.cancelled or not _present(recipient) or result.actual_damage <= 0:
            return
        for old in list(recipient.statuses):
            if isinstance(old, SeaSpearBind):
                recipient.remove_status(old, battle)
        recipient.add_status(SeaSpearBind(), source=actor)
        battle.log_public_event(f"{recipient.name} 被海神刺封住移动与位移技能。", source=actor, target=recipient)


class SeahorseCopyUnit(AbstractHero):
    """A full acting copy with independent actions and a shared mana pool."""

    hero_code = "seahorse_copy_unit"
    sync_health_with_source = True
    hero_name = "海马骑士"
    base_stats = Stats(attack=3, defense=3, speed=3, attack_range=1, mana=4)

    def __init__(self, player_id: int, source: Unit) -> None:
        self.hero_name = source.name
        self.hero_title = source.title
        self.role = source.role
        self.attribute = source.attribute
        self.race = source.race
        self.level = source.level
        self.base_stats = Stats(
            attack=source.base_stats.attack, defense=source.base_stats.defense,
            speed=source.base_stats.speed, attack_range=source.base_stats.attack_range,
            mana=source.base_stats.mana,
        )
        self.base_footprint_offsets = list(source.base_footprint_offsets)
        self.footprint_offsets = list(source.footprint_offsets)
        self.max_health = source.max_health
        self.raw_skill_text = source.raw_skill_text.split("¥复制", 1)[0].strip()
        self.raw_trait_text = source.raw_trait_text
        self._copied_skills = [skill for skill in source.build_skills()
                               if skill.code != "seahorse_copy"]
        self._copied_traits = source.build_traits()
        self._shared_mana_source_id = source.unit_id
        super().__init__(player_id, is_summon=True)
        self.current_hp = source.current_hp
        self.current_mana = source.current_mana
        self.mana_points = source.mana_points
        self.allow_unbounded_mana = source.allow_unbounded_mana

    def build_skills(self) -> list[Skill]:
        return self._copied_skills

    def build_traits(self) -> list[Trait]:
        return self._copied_traits

    @property
    def current_mana(self) -> float:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        source = battle.units.get(self._shared_mana_source_id) if battle is not None and hasattr(self, "_shared_mana_source_id") else None
        return source.current_mana if source is not None else self.__dict__.get("_own_mana", 0.0)

    @current_mana.setter
    def current_mana(self, value: float) -> None:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        source = battle.units.get(self._shared_mana_source_id) if battle is not None and hasattr(self, "_shared_mana_source_id") else None
        if source is not None:
            source.current_mana = value
        else:
            self.__dict__["_own_mana"] = value


class SeahorseCopySkill(SplitSkill):
    clone_count = 2
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "seahorse_copy"
        self.name = "复制"
        self.description = "大招：范内选择两个合法格，生成可各自行动、普攻和施原技能的同名单位；本体和全部复制体共用魔，复制体不能再复制。大海中每3本人轮可再次使用。"
        self.mana_cost = 0
        self.max_uses_per_battle = 1
        self.cooldown_turns = 3

    def _clone_probe(self, actor: Unit) -> SeahorseCopyUnit:
        return SeahorseCopyUnit(actor.player_id, actor)

    def additional_battle_uses(self, battle: Battle, actor: Unit) -> int:
        return self.uses_this_battle if battle.unit_in_weather("大海", actor) else 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destinations = (battle.payload_positions(payload, "declared_clone_cells")
                        or self.selected_destinations(battle, actor, payload))
        if len(destinations) != self.clone_count or any(
            not battle.can_place_unit(self._clone_probe(actor), cell) for cell in destinations
        ):
            battle.log_public_event(f"{actor.name} 的复制落点被占用，未能生成复制体。", source=actor)
            return
        copies = []
        for cell in destinations:
            copy = self._clone_probe(actor)
            battle.summon_unit(copy, cell, summoner=actor)
            link_clone_health(battle, actor, copy)
            copies.append(copy)
        battle.log_public_event(f"{actor.name} 生成了 {len(copies)} 名共享魔力的海马骑士。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        destinations = sorted(self.legal_destinations(battle, actor),
                              key=lambda cell: min((battle.unit_distance_to_cell(enemy, cell)
                                                    for enemy in enemies), default=0))
        selected = []
        occupied = set()
        probe = self._clone_probe(actor)
        for cell in destinations:
            footprint = {(part.x, part.y) for part in battle.unit_cells_at(probe, cell)}
            if footprint & occupied:
                continue
            selected.append(cell)
            occupied.update(footprint)
            if len(selected) == self.clone_count:
                break
        if len(selected) != self.clone_count:
            return []
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(selected)}]

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_destinations(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        danger = sum(8.0 for cell in cells for enemy in enemies
                     if battle.unit_distance_to_cell(enemy, cell) <= enemy.targeting_range())
        future_pressure = sum(10.0 for cell in cells for enemy in enemies
                              if battle.unit_distance_to_cell(enemy, cell) <= actor.stat("speed") + 2)
        return 75.0 + min(25.0, future_pressure) - danger


class SeahorseSeaTrait(Trait):
    def __init__(self) -> None:
        super().__init__("海中骑士", "大海中速+2，复制大招每3本人轮可再次使用。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = ref() if ref is not None else None
        if stat_name == "speed" and battle is not None and battle.unit_in_weather("大海", owner):
            return value + 2
        return value
