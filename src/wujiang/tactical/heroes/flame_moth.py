"""R270 Fire Moth and its independent Flame Swordsman transformation."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Stats, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    BlockCounterTrait, DashMoveSkill, DrainManaSkill, PassiveProtectionSkill,
    StatModifierStatus, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.foundation import NaturalHealTrait
from wujiang.tactical.heroes.mechanics.hell_slash import HellSlashSkill
from wujiang.tactical.heroes.mechanics.li import ChainPullSkill


def _present(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


def _within_square(battle: Battle, source: Unit, target: Unit, radius: int) -> bool:
    return any(max(abs(a.x - b.x), abs(a.y - b.y)) <= radius
               for a in battle.unit_cells(source) for b in battle.unit_cells(target))


def _samurai_near(battle: Battle, actor: Unit) -> list[Unit]:
    """The printed ally is a hero body, not a same-named clone or pet."""
    if actor.position is None:
        return []
    return [unit for unit in battle.player_units(actor.player_id)
            if unit is not actor and _present(unit) and not unit.is_summon and not unit.is_clone
            and unit.name == "热辣辣武士" and _within_square(battle, actor, unit, 1)]


def _resolve_flame_aura(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if target is not None and _present(target):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=float(queued.payload["power"]),
                is_skill=False, from_field_effect=True, action_name=str(queued.payload["label"]),
                tags={"trait", str(queued.payload["effect_code"])},
            ))


class FlameAuraTrait(Trait):
    def __init__(self, *, radius: int, power: int, enemies_only: bool) -> None:
        name = "火神虫周围灼烧" if enemies_only else "炎之剑豪周围灼烧"
        cadence = "每个英雄回合结束" if enemies_only else "该单位自己的英雄回合结束"
        super().__init__(name, f"范围{radius * 2 + 1}×{radius * 2 + 1}内符合条件的单位在{cadence}时受到威力{power}特性伤。")
        self.radius = radius
        self.power = power
        self.enemies_only = enemies_only

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if owner is None or not _present(owner):
            return
        candidates = (battle.enemy_units(owner.player_id) if self.enemies_only
                      else battle.current_turn_bundle_units(include_banished=False))
        for target in candidates:
            if (target is owner or not _present(target)
                    or (self.enemies_only and target.player_id == owner.player_id)
                    or not _within_square(battle, owner, target, self.radius)):
                continue
            battle.queue_skill_effect_action(
                actor=owner, display_name=self.name, effect_code="flame_aura",
                effect_resolver=_resolve_flame_aura,
                payload={"power": self.power, "label": self.name,
                         "effect_code": "moth_heat" if self.enemies_only else "swordsman_heat",
                         "after_death_effect": True},
                target_units=[target], include_cell_units=False,
                hostile=target.player_id != owner.player_id,
            )


class MothHeatTrait(FlameAuraTrait):
    def __init__(self) -> None:
        super().__init__(radius=3, power=4, enemies_only=True)


class SwordsmanHeatTrait(FlameAuraTrait):
    def __init__(self) -> None:
        super().__init__(radius=1, power=5, enemies_only=False)


class ButterflyDanceSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("butterfly_dance", "蝶之舞", "每4本人轮一次，永久攻守速范各+1。",
                         cooldown_turns=4, target_mode="self")

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 75.0 if _present(actor) else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(StatModifierStatus("蝶之舞", attack_delta=1, defense_delta=1,
                                            speed_delta=1, range_delta=1, duration=None,
                                            description="永久攻守速范各+1；可多次叠加。"))
        battle.log_public_event(f"{actor.name} 的蝶之舞令攻守速范各永久+1。", source=actor, target=actor)


class FlameWheelSlashSkill(HellSlashSkill):
    length = 5
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "flame_wheel_slash"
        self.name = "火轮斩"
        self.description = "选择一条最长5格直线造成当前攻的技能伤；每本人轮首次免费，之后每次费1.5魔。"
        self.mana_cost = 1.5
        self.max_uses_per_battle = None

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        self.sync_turn_scope(battle)
        return 0.0 if self.uses_this_turn == 0 else super().mana_cost_for_payload(battle, actor, payload)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["free_uses_remaining"] = int(self.uses_this_turn == 0)
        return result

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked: list[tuple[float, dict[str, Any]]] = []
        for cells in self.patterns(battle, actor):
            payload = {"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": self.code, "cells": positions_to_dict(cells)}
            score = self.ai_payload_value(battle, actor, payload)
            if score > 0:
                ranked.append((score, payload))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [payload for _, payload in ranked[:24]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = -8.0 - 10.0 * self.mana_cost_for_payload(battle, actor, payload)
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            damage = (0.25 if target.total_shields() > 0 else
                      min(target.current_hp, battle.damage_rule.calculate_damage(
                          actor.stat("attack"), target.stat("defense"))))
            value += damage * (125.0 if target.player_id != actor.player_id else -170.0)
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class FlameSwordsman(AbstractHero):
    hero_code = "flame_swordsman"
    hero_name = "炎之剑豪"
    role = "剑士"
    attribute = "炎"
    race = ""
    level = 7
    base_stats = Stats(attack=5, defense=5, speed=5, attack_range=1, mana=5)
    raw_skill_text = "火轮斩【1.5（一回合可以不费魔使用一次；5格） 保护 飞越 锁链 吸魔 蝶之舞"
    raw_trait_text = "可格挡反击；自然回血；周围单位在各自回合结束时受到5的伤害"

    def build_skills(self) -> list[Skill]:
        return [FlameWheelSlashSkill(), PassiveProtectionSkill(),
                DashMoveSkill("fly_leap", "飞越", "费1魔；直线飞行恰好3格。",
                              max_distance=3, exact_distance=3, mana_cost=1,
                              max_uses_per_turn=1, straight_only=True, ignore_units=True),
                ChainPullSkill(), DrainManaSkill(), ButterflyDanceSkill()]

    def build_traits(self) -> list[Trait]:
        return [BlockCounterTrait(), NaturalHealTrait(), SwordsmanHeatTrait()]


class VolcanoGiftSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("volcano_gift", "火山的礼物",
                         "本场一次；选择周围友方热辣辣武士，与本人一同破坏，在本人原格召唤独立7级炎之剑豪。",
                         max_uses_per_battle=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        if actor.position is None:
            return []
        child = FlameSwordsman(actor.player_id, unit_id="flame_swordsman-preview")
        if not battle.unit_entry_allowed(child)[0]:
            return []
        if not battle.can_place_unit(child, actor.position, ignore=actor, mover=child, summoning=True):
            return []
        return _samurai_near(battle, actor)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "周围没有可合体的友方热辣辣武士。"
        if payload is not None and payload.get("target_unit_id") is not None:
            if str(payload["target_unit_id"]) not in {unit.unit_id for unit in targets}:
                return False, "请选择周围友方热辣辣武士。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict([cell for target in self.targets(battle, actor)
                                             for cell in battle.unit_cells(target)]),
                "target_unit_ids": [unit.unit_id for unit in self.targets(battle, actor)],
                "secondary_cells": positions_to_dict(battle.unit_cells(actor)),
                "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target in self.targets(battle, actor) else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        ally = targets[0]
        benefit = (5 - actor.stat("attack")) * 30 + (5 - actor.stat("defense")) * 22
        benefit += (5 - ally.stat("attack")) * 15 + (5 - ally.stat("defense")) * 12
        benefit += 40 if actor.current_hp < actor.max_health * 0.5 else 0
        return benefit - 70

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets or actor.position is None:
            raise ActionError("合体对象不在周围。")
        ally, origin = targets[0], actor.position
        child = FlameSwordsman(actor.player_id)
        # Clear both old bodies together, then register the new independent hero.
        with battle.defer_win_condition():
            for body in (ally, actor):
                body.current_hp = 0.0
                body.alive = False
            battle.cleanup_dead_units()
            if not battle.can_place_unit(child, origin, summoning=True):
                raise ActionError("火山的礼物原格无法容纳炎之剑豪。")
            battle.summon_unit(child, origin)
            battle.replace_hero_turn_slot(actor.unit_id, child.unit_id)
        battle.log_public_event(f"{actor.name} 与 {ally.name} 合体为独立7级的{child.name}。",
                                source=actor, target=child)
