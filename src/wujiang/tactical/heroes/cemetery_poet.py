"""R266 Cemetery Poet: two-bone chant, typed fusions, and a one-turn bone march."""

from __future__ import annotations

from itertools import combinations
from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Position, Skill, Stats, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    KnockbackSkill, PassiveEvasionSkill, PierceSkill, match_payload_pattern,
    pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.dragon_breath import RemoteDragonBreathSkill


def _adjacent(battle: Battle, actor: Unit) -> set[Position]:
    body = set(battle.unit_cells(actor))
    return {neighbor for origin in body for neighbor in battle.neighbors(origin) if neighbor not in body}


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class PlainBone(AbstractHero):
    hero_code = "cemetery_plain_bone"
    hero_name = "白骨"
    role = "召唤物"
    attribute = "暗"
    race = "灵体"
    level = 1
    base_stats = Stats(attack=1, defense=5, speed=2, attack_range=1, mana=0)

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []


class BoneArcher(AbstractHero):
    public_skill_text = "回避、远程龙吸（每回合各一次，不费魔）"
    hero_code = "cemetery_bone_archer"
    hero_name = "白骨弓箭手"
    role = "召唤物"
    attribute = "暗"
    race = "灵体"
    level = 1
    base_stats = Stats(attack=3, defense=2, speed=2, attack_range=3, mana=0)

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        evade = PassiveEvasionSkill()
        evade.max_uses_per_turn = 1
        evade.mana_cost = 0
        breath = RemoteDragonBreathSkill()
        breath.name = "远程龙吸"
        breath.max_uses_per_turn = 1
        breath.mana_cost = 0
        return [evade, breath]

    def build_traits(self) -> list[Trait]:
        return []


class BoneSwordsman(AbstractHero):
    public_skill_text = "震开、穿刺（每回合各一次，不费魔）"
    hero_code = "cemetery_bone_swordsman"
    hero_name = "白骨剑士"
    role = "召唤物"
    attribute = "暗"
    race = "灵体"
    level = 1
    base_stats = Stats(attack=3, defense=4, speed=2, attack_range=1, mana=0)

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        pressure = KnockbackSkill()
        pressure.max_uses_per_turn = 1
        pressure.mana_cost = 0
        pierce = PierceSkill()
        pierce.max_uses_per_turn = 1
        pierce.mana_cost = 0
        return [pressure, pierce]

    def build_traits(self) -> list[Trait]:
        return []


class CemeteryChantSkill(Skill):
    public_summon_type = PlainBone
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("cemetery_chant", "吟唱", "每本人轮一次；选择两块本人外邻合法空格，各召一只白骨。",
                         max_uses_per_turn=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        probe = PlainBone(actor.player_id)
        return sorted((cell for cell in _adjacent(battle, actor)
                       if battle.can_place_unit(probe, cell)), key=lambda cell: (cell.y, cell.x))

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [list(pair) for pair in combinations(self.destinations(battle, actor), 2)]

    def chosen_cells(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_chant_cells")
        return declared or match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if len(self.destinations(battle, actor)) < 2:
            return False, "周围不足两块可召唤白骨的空格。"
        if payload and "cells" in payload:
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_chant_cells": positions_to_dict(self.chosen_cells(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pair)} for pair in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        enemies = [unit for unit in battle.all_units() if _present(unit) and unit.player_id != actor.player_id]
        return 48.0 + sum(8.0 - min(6, min((cell.distance_to(enemy.position) for enemy in enemies),
                                          default=6)) for cell in cells)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        for cell in cells:
            bone = PlainBone(actor.player_id)
            if battle.can_place_unit(bone, cell):
                battle.summon_unit(bone, cell, summoner=actor)
                battle.log_public_event(f"{actor.name} 吟唱召唤 {bone.name}。", source=actor, target=bone)


class CemeteryFusionSkill(Skill):
    @property
    def public_summon_type(self):
        return self.product_type

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    requires_direct_unit_target_line = False
    product_type: type[AbstractHero] = PlainBone

    def __init__(self, code: str, name: str, product_type: type[AbstractHero]) -> None:
        super().__init__(code, name, "选择本人周围两只同源普通白骨，先选者的原格成为合成兵落格。",
                         target_mode="multi_unit")
        self.product_type = product_type

    def materials(self, battle: Battle, actor: Unit) -> list[Unit]:
        neighbors = _adjacent(battle, actor)
        return [unit for unit in battle.player_units(actor.player_id)
                if _present(unit) and unit.hero_code == PlainBone.hero_code
                and unit.summoner_id == actor.unit_id
                and any(cell in neighbors for cell in battle.unit_cells(unit))]

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Unit]:
        ids = [str(unit_id) for unit_id in payload.get("target_unit_ids", [])]
        if len(ids) != 2 or len(set(ids)) != 2:
            raise ActionError("合成需要依次选择两只不同的同源普通白骨。")
        available = {unit.unit_id: unit for unit in self.materials(battle, actor)}
        if any(unit_id not in available for unit_id in ids):
            raise ActionError("合成材料已不在本人周围或不属于本人的普通白骨。")
        return [available[unit_id] for unit_id in ids]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if len(self.materials(battle, actor)) < 2:
            return False, "周围不足两只同源普通白骨。"
        if payload and "target_unit_ids" in payload:
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        materials = self.materials(battle, actor)
        return {"cells": positions_to_dict([cell for unit in materials for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in materials],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "multi_unit", "min_targets": 2, "max_targets": 2,
                              "prompt": "先选择合成落格所在的白骨，再选择另一只材料。"}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.selected(battle, actor, payload)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_ids": [first.unit_id, second.unit_id]}
                for first, second in combinations(self.materials(battle, actor), 2)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            materials = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        enemies = [unit for unit in battle.all_units() if _present(unit) and unit.player_id != actor.player_id]
        near = min((origin.distance_to(cell) for origin in battle.unit_cells(materials[0])
                    for enemy in enemies for cell in battle.unit_cells(enemy)), default=8)
        future = (72.0 if near <= 2 else 28.0) if self.product_type is BoneSwordsman else (
            20.0 if near <= 2 else 43.0)
        return future + max(0.0, 5.0 - near) * 4.0 - 8.0 * sum(
            material.attacks_used < material.attack_actions_per_turn() for material in materials)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            first, second = self.selected(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{actor.name} 的合成材料已失效。", source=actor)
            return
        destination = first.position
        if destination is None:
            return
        first.alive = second.alive = False
        battle.cleanup_dead_units()
        product = self.product_type(actor.player_id)
        if battle.can_place_unit(product, destination):
            battle.summon_unit(product, destination, summoner=actor)
            battle.log_public_event(f"{actor.name} 以两只白骨合成 {product.name}。",
                                    source=actor, target=product)


class CemeteryArcherSkill(CemeteryFusionSkill):
    def __init__(self) -> None:
        super().__init__("cemetery_archer", "白骨弓箭手", BoneArcher)


class CemeterySwordsmanSkill(CemeteryFusionSkill):
    def __init__(self) -> None:
        super().__init__("cemetery_swordsman", "白骨剑士", BoneSwordsman)


class CemeterySongBuff(StatusEffect):
    def __init__(self) -> None:
        super().__init__("灭亡歌鼓舞", "本轮速+2、范+1。", duration=1, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 2 if stat_name == "speed" else value + 1 if stat_name == "attack_range" else value


class CemeterySongLock(StatusEffect):
    prevents_movement = True

    def __init__(self) -> None:
        super().__init__("灭亡歌禁行", "本轮本人不能移动或普攻。", duration=1, tick_scope="owner_turn_end")
        self.flag_name = "cannot_attack"

    def bind(self, owner: Unit) -> "CemeterySongLock":
        super().bind(owner)
        owner.cannot_attack = True
        return self

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.cannot_attack = self.owner.is_clone or any(
                status is not self and getattr(status, "flag_name", "") in {"cannot_attack", "cannot_act"}
                for status in self.owner.statuses)


class CemeterySongSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("cemetery_song", "灭亡歌", "本人轮开局一次；当前同队白骨速+2、范+1，本人本轮不能移动或普攻。",
                         max_uses_per_turn=1, target_mode="none")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if ok and (actor.actions_taken_this_turn or actor.move_used or actor.attacks_used
                   or actor.performed_active_skill):
            return False, "灭亡歌只能在本人进攻回合开局使用。"
        return ok, reason

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id)
                if _present(unit) and unit is not actor and "白骨" in unit.name]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.targets(battle, actor)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        targets = self.targets(battle, actor)
        enemies = [unit for unit in battle.all_units() if _present(unit) and unit.player_id != actor.player_id]
        if not targets or not enemies:
            return -1000.0
        benefit = 0.0
        for target in targets:
            near = min(battle.distance_between_units(target, enemy) for enemy in enemies)
            reach = target.normal_move_distance() + target.targeting_range()
            if reach < near <= reach + 3:
                benefit += 68.0
            elif near <= reach:
                benefit += 14.0
        return benefit - 20.0 if benefit > 20.0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.targets(battle, actor):
            target.add_status(CemeterySongBuff(), source=actor)
        actor.add_status(CemeterySongLock(), source=actor)
        battle.log_public_event(f"{actor.name} 唱起灭亡歌，鼓舞 {len(self.targets(battle, actor))} 名白骨。",
                                source=actor)


class CemeteryPoetShelter(Trait):
    def __init__(self) -> None:
        super().__init__("白骨庇护", "本人外邻有自己的活召唤物时获得物免。")

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        owner = self.owner
        return (owner is unit and _present(owner)
                and any(_present(summon) and summon.summoner_id == owner.unit_id
                        and any(cell in _adjacent(battle, owner) for cell in battle.unit_cells(summon))
                        for summon in battle.player_units(owner.player_id) if summon.is_summon))
