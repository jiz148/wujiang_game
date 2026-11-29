"""R267 confirmed area attacks and isolated recovery; bone effects await answers."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    Battle, BattleFieldEffect, DamageContext, HealContext, Position, QueuedAction, Skill, StatusEffect,
    Trait, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


def _ring(battle: Battle, actor: Unit) -> list[Position]:
    body = set(battle.unit_cells(actor))
    return sorted({cell for origin in body for cell in battle.neighbors(origin)
                   if cell not in body}, key=lambda cell: (cell.y, cell.x))


def _resolve_ring_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("r267_target_id") or ""))
    if (not _present(actor) or not _present(target) or target is actor
            or not set(battle.unit_cells(target)).intersection(_ring(battle, actor))):
        return
    battle.log_public_event(f"{actor.name} 的{queued.display_name}影响 {target.name}。",
                            source=actor, target=target)
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=4, is_skill=True,
        action_name=queued.display_name, tags={"skill", str(queued.payload["effect_code"]), "dark"},
    ))


class _SkeletonRingSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    hp_cost = 0.0

    def __init__(self, code: str, name: str, description: str, *, once: bool) -> None:
        super().__init__(code, name, description,
                         max_uses_per_turn=1 if once else None, target_mode="self")

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return _ring(battle, actor)

    def committed_effect_covers_target(self, battle: Battle, actor: Unit,
                                       queued_action: QueuedAction, target: Unit) -> bool:
        return (queued_action.payload.get("effect_code") == self.code
                and queued_action.payload.get("r267_target_id") == target.unit_id
                and _present(actor) and _present(target)
                and bool(set(battle.unit_cells(target)).intersection(_ring(battle, actor))))

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        ids = payload.get("r267_target_ids")
        if isinstance(ids, list):
            return [unit for unit_id in ids if _present(unit := battle.units.get(str(unit_id)))]
        return [unit for unit in battle.effect_units_at_cells(_ring(battle, actor))
                if unit is not actor]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"r267_target_ids": [unit.unit_id for unit in
                                   self.get_target_units_for_payload(battle, actor, payload)]}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = [unit for unit in self.get_target_units_for_payload(battle, actor, {})
                   if unit.player_id == actor.player_id
                   or battle.unit_can_be_selected(unit, actor=actor)[0]]
        return {"cells": positions_to_dict(_ring(battle, actor)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        score = -self.hp_cost * 180.0
        if self.hp_cost and actor.current_hp <= self.hp_cost + 0.25:
            score -= 250.0
        enemy_impact = 0.0
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target.magic_immunity:
                continue
            if target.total_shields() > 0:
                impact = 12.0
            else:
                expected_damage = battle.damage_rule.calculate_damage(4, target.stat("defense"))
                impact = min(target.current_hp, expected_damage) * 100.0
                if expected_damage + 1e-9 >= target.current_hp:
                    impact += 100.0
            if target.player_id != actor.player_id:
                if battle.unit_can_be_selected(target, actor=actor)[0]:
                    enemy_impact += impact
                    score += impact
            else:
                score -= impact * 1.5
        return score if enemy_impact > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if self.hp_cost:
            battle.resolve_damage(DamageContext(
                source=actor, target=actor, attack_power=0, raw_damage=self.hp_cost,
                ignore_shield=True, ignore_magic_immunity=True,
                ignore_physical_immunity=True, is_skill=True,
                action_name=self.name, tags={"skill", self.code, "friendly_hp_cost"},
            ))
            if not actor.alive:
                return
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target is actor:
                continue
            battle.queue_skill_effect_action(
                actor=actor, display_name=self.name, effect_code=self.code,
                payload={"r267_target_id": target.unit_id},
                target_units=[target], include_cell_units=False,
                hostile=target.player_id != actor.player_id,
                effect_resolver=_resolve_ring_hit,
            )


class SkeletonExplosionSkill(_SkeletonRingSkill):
    def __init__(self) -> None:
        super().__init__("skeleton_explosion", "爆裂",
                         "每本人回合一次，以威力4伤害身体外一周双方单位。", once=True)


class SoulBurstLock(StatusEffect):
    def __init__(self, turn_number: int) -> None:
        super().__init__("魂爆封技", "本次被动反应后，本回合不能再使用技能。")
        self.turn_number = turn_number

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (True, "魂爆：本回合不能再使用技能。") if battle.turn_number == self.turn_number else (False, "")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if self.owner is not None:
            self.owner.remove_status(self, battle)


class SkeletonSoulExplosionSkill(_SkeletonRingSkill):
    hp_cost = 0.5

    def __init__(self) -> None:
        super().__init__("skeleton_soul_explosion", "魂爆",
                         "支付0.5血，以威力4伤害身体外一周；针对本技能用被动技能的单位本回合不能再用技能。",
                         once=False)

    def on_chain_reaction_resolved(self, battle: Battle, declared_action: QueuedAction,
                                   reaction: QueuedAction) -> None:
        if declared_action.actor_id != (self.owner.unit_id if self.owner else None):
            return
        payload = declared_action.payload
        if (payload.get("skill_code") != self.code
                and payload.get("effect_code") != self.code):
            return
        if reaction.action_type != "reaction_skill":
            return
        reactor = battle.units.get(reaction.actor_id)
        used = reactor.skill_map().get(str(reaction.payload.get("action_code") or "")) if reactor else None
        if used is not None and used.timing == "passive":
            reactor.add_status(SoulBurstLock(battle.turn_number), source=self.owner)


class SkeletonIsolationStealth(StatusEffect):
    def __init__(self) -> None:
        super().__init__("隐身", "周围5×5没有非己方单位时隐身。")


class SkeletonIsolationObserver(BattleFieldEffect):
    """Refresh isolation immediately when any unit is summoned or enters."""

    def __init__(self, source_unit_id: str) -> None:
        super().__init__("孤立白骨观察", "观察单位入场以刷新隐身条件。")
        self.source_unit_id = source_unit_id

    def on_unit_entered(self, battle: Battle, unit: Unit) -> None:
        self._refresh(battle)

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        self._refresh(battle)

    def _refresh(self, battle: Battle) -> None:
        owner = battle.units.get(self.source_unit_id)
        if owner is not None:
            for trait in owner.traits:
                if isinstance(trait, SkeletonIsolationTrait):
                    trait.refresh_stealth(battle)
                    break


class SkeletonIsolationTrait(Trait):
    def __init__(self) -> None:
        super().__init__("孤立白骨", "周围5×5没有非己方单位时速+1、隐身并自然回血回魔。")
        self.observer: SkeletonIsolationObserver | None = None

    def isolated(self, battle: Battle) -> bool:
        owner = self.owner
        if not _present(owner) or owner.innate_traits_suppressed():
            return False
        cells = set(square_around_cells(battle, battle.unit_cells(owner), 2))
        return not any(unit.player_id != owner.player_id and _present(unit)
                       and cells.intersection(battle.unit_cells(unit))
                       for unit in battle.all_units())

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = ref() if ref is not None else None
        return value + 1 if stat_name == "speed" and battle is not None and self.isolated(battle) else value

    def refresh_stealth(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        status = next((item for item in owner.statuses if isinstance(item, SkeletonIsolationStealth)), None)
        if self.isolated(battle):
            if status is None and not owner.is_stealthed():
                owner.add_status(SkeletonIsolationStealth(), source=owner)
                battle.clear_all_stealth_if_all_heroes_stealthed()
        elif status is not None:
            owner.remove_status(status, battle)

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is not None and self.observer not in battle.field_effects:
            self.observer = SkeletonIsolationObserver(self.owner.unit_id)
            battle.add_field_effect(self.observer, source=self.owner)
        self.refresh_stealth(battle)

    def on_restored_by_apocalypse(self, battle: Battle) -> None:
        self.on_enter_battle(battle)

    def on_restored_body(self, battle: Battle) -> None:
        self.on_enter_battle(battle)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.observer in battle.field_effects:
            battle.remove_field_effect(self.observer)
        self.observer = None

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        self.refresh_stealth(battle)

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        self.refresh_stealth(battle)

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        self.refresh_stealth(battle)

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.refresh_stealth(battle)
        owner = self.owner
        if owner is None or not self.isolated(battle):
            return
        gained = owner.gain_mana(1)
        battle.heal(HealContext(source=owner, target=owner, amount=0.25,
                                action_name="孤立白骨自然回血"))
        if gained:
            battle.log_public_event(f"{owner.name} 自然回魔 +{gained:g}。", source=owner)
