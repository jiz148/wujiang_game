"""R268 Naga: broad archery, delayed binding, and reserve health."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, Skill,
    StatusEffect, TargetContext, Trait, Unit, direct_scoring,
)
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.mechanics.dragon_breath import RemoteDragonBreathSkill


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


class NagaWaterWaveSkill(RemoteDragonBreathSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_area_bonus_codes = frozenset({"naga_water_wave"})

    def __init__(self) -> None:
        super().__init__()
        self.code = "naga_water_wave"
        self.name = "水波"
        self.description = "远程龙吸：沿通用远程龙息结算。"

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = -25.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if not _present(target):
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            if target.magic_immunity or target.total_shields():
                damage = 0.0
            value += damage * (115.0 if target.player_id != actor.player_id else -135.0)
        return value

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class NagaNextTurnLock(StatusEffect):
    """A declared attack cannot retroactively freeze its actor's current turn."""

    def __init__(self, name: str, applied_turn: int, *, full: bool) -> None:
        super().__init__(name, "下一完整本人进攻回合不能移动" + ("、普攻或使用主动技能。" if full else "。"))
        self.applied_turn = applied_turn
        self.full = full
        self.active = False

    @property
    def prevents_movement(self) -> bool:
        return self.active

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner is not None and battle.turn_number > self.applied_turn:
            self.active = True
            if self.full:
                self.owner.cannot_attack = True

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if self.active and self.full and actor is self.owner:
            return True, "娜迦反制封锁了本轮技能。"
        return False, ""

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.active and self.owner is not None:
            self.owner.remove_status(self, battle)

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None and self.full:
            self.owner.cannot_attack = self.owner.is_clone or any(
                status is not self and getattr(status, "flag_name", "") in {"cannot_attack", "cannot_act"}
                or (status is not self and isinstance(status, NagaNextTurnLock)
                    and status.full and status.active)
                for status in self.owner.statuses)


class NagaForkManaDebt(StatusEffect):
    def __init__(self, source_unit_id: str, applied_turn: int) -> None:
        super().__init__("人鱼之叉吸魔", "娜迦下一本人进攻轮初从本单位吸取1魔。")
        self.source_unit_id = source_unit_id
        self.applied_turn = applied_turn

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        source = battle.units.get(self.source_unit_id)
        if (self.owner is None or not _present(self.owner) or not _present(source)
                or active_unit is not source or battle.turn_number <= self.applied_turn):
            return
        drained = self.owner.spend_mana(1)
        if drained:
            gained = source.gain_mana(drained)
            battle.log_public_event(f"{source.name} 的人鱼之叉从 {self.owner.name} 吸取{drained:g}魔，回复{gained:g}魔。",
                                    source=source, target=self.owner)
        self.owner.remove_status(self, battle)


class MermaidForkSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("mermaid_fork", "人鱼之叉",
                         "每本人轮一次；破魔伤害并封目标下一完整进攻轮移动，娜迦下次本人轮初吸其1魔。",
                         max_uses_per_turn=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if unit is not actor and _present(unit)
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def target(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError("人鱼之叉目标不合法。")
        return target

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("target_unit_id"):
            try:
                self.target(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return (True, "") if self.targets(battle, actor) else (False, "范内没有合法目标。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for target in targets for cell in battle.unit_cells(target)),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.target(battle, actor, payload)]

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)
                if target.player_id != actor.player_id]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target = self.target(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        if target.player_id == actor.player_id or target.magic_immunity:
            return -1000.0
        return 48.0 + 13.0 * min(target.stat("speed"), 5.0) + 8.0 * min(target.current_mana, 3.0)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or ""))
        if target is None or not _present(target):
            return
        ctx = battle.resolve_damage(DamageContext(source=actor, target=target,
            attack_power=actor.stat("attack"), is_skill=True, ignore_shield=True,
            action_name=self.name, tags={"skill", self.code, "piercing"}))
        recipient = ctx.target
        if ctx.cancelled or not _present(recipient) or recipient.skill_non_damage_effects_blocked():
            return
        for status in list(recipient.statuses):
            if isinstance(status, (NagaNextTurnLock, NagaForkManaDebt)) and (
                    not isinstance(status, NagaNextTurnLock) or not status.full):
                recipient.remove_status(status, battle)
        recipient.add_status(NagaNextTurnLock("人鱼之叉封步", battle.turn_number, full=False), source=actor)
        recipient.add_status(NagaForkManaDebt(actor.unit_id, battle.turn_number), source=actor)


class NagaReserveHealth(StatusEffect):
    def __init__(self, cast_turn: int) -> None:
        super().__init__("魔法盾备用血", "至下个本人轮末，有2点备用血量优先承受最终生命伤。")
        self.cast_turn = cast_turn
        self.extra_health = 2.0

    def on_final_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is not self.owner or ctx.raw_damage is None or ctx.raw_damage <= 0 or self.extra_health <= 0:
            return
        blocked = min(self.extra_health, ctx.raw_damage)
        self.extra_health = round(self.extra_health - blocked, 4)
        ctx.raw_damage = round(max(0.0, ctx.raw_damage - blocked), 4)
        battle.log_public_event(f"{self.owner.name} 的魔法盾备用血承受{blocked:g}伤，剩余{self.extra_health:g}。",
                                source=ctx.source, target=self.owner)

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.owner is not None and battle.turn_number > self.cast_turn:
            self.owner.remove_status(self, battle)


class NagaMagicShieldSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("naga_magic_shield", "魔法盾", "费1魔，每本人轮一次；至下个本人轮末获得2点备用血。",
                         mana_cost=1, max_uses_per_turn=1, target_mode="self")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        existing = actor.get_status("魔法盾备用血")
        reserve = float(getattr(existing, "extra_health", 0.0))
        enemies = [unit for unit in battle.all_units() if _present(unit) and unit.player_id != actor.player_id]
        threat = max((max(0.0, unit.stat("attack") - actor.stat("defense"))
                      for unit in enemies if battle.distance_between_units(unit, actor) <=
                      unit.normal_move_distance() + unit.targeting_range()), default=0.0)
        nearby = any(battle.distance_between_units(unit, actor) <=
                     unit.normal_move_distance() + max(unit.targeting_range(), 3)
                     for unit in enemies)
        missing = max(0.0, 2.0 - reserve)
        return (35.0 + min(missing, max(1.0, threat)) * 48.0
                if nearby and missing > 0 else -1000.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        existing = actor.get_status("魔法盾备用血")
        if existing is not None:
            actor.remove_status(existing, battle)
        actor.add_status(NagaReserveHealth(battle.turn_number), source=actor)
        battle.log_public_event(f"{actor.name} 获得2点魔法盾备用血。", source=actor, target=actor)


class NagaCounterSealTrait(Trait):
    def __init__(self) -> None:
        super().__init__("娜迦反制", "攻击或技能正式影响本体的其他单位下一完整进攻轮不能移动、普攻或使用技能。")

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if (ctx.target is not self.owner or ctx.actor is self.owner or ctx.actor is None
                or direct_scoring() or getattr(battle, "_ai_probe_active", False)
                or (not ctx.is_skill and "attack" not in ctx.tags)):
            return
        attacker = ctx.actor
        for status in list(attacker.statuses):
            if isinstance(status, NagaNextTurnLock) and status.full:
                attacker.remove_status(status, battle)
        attacker.add_status(NagaNextTurnLock("娜迦反制封锁", battle.turn_number, full=True), source=self.owner)


class NagaAreaAttackTrait(Trait):
    def __init__(self) -> None:
        super().__init__("七格广射", "一次普攻打击本人周围7×7内所有合法敌方单位。")

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        if actor is not self.owner or not _present(actor) or (payload or {}).get("reaction_attack"):
            return None
        return square_around_cells(battle, battle.unit_cells(actor), radius=3)

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        cells = self.basic_attack_area_cells(battle, actor, payload)
        return {"area_attack": True, "single_hit_per_recipient": True,
                "attack_cells": positions_to_dict(cells)} if cells else {}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        cells = self.basic_attack_area_cells(battle, actor, payload)
        if cells is None:
            return None
        enemies = [unit for unit in battle.effect_units_at_cells(cells)
                   if unit.player_id != actor.player_id and battle.unit_can_be_selected(unit, actor=actor)[0]]
        return {"cells": positions_to_dict(cells), "secondary_cells": [],
                "target_unit_ids": [unit.unit_id for unit in enemies], "requires_target": True,
                "selection": {"mode": "pattern_cells", "patterns": [positions_to_dict(cells)]}}


class NagaQuietTurnManaTrait(Trait):
    def __init__(self) -> None:
        super().__init__("息叉回魔", "本人进攻轮没有使用人鱼之叉时，轮末魔+1。")

    def on_owner_turn_end(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None:
            fork = next((skill for skill in owner.skills
                         if skill.code == "mermaid_fork"), None)
        else:
            fork = None
        if owner is not None and (fork is None or fork.uses_this_turn == 0):
            gained = owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{owner.name} 未用人鱼之叉，轮末回复{gained:g}魔。", source=owner)


class NagaSeaRecoveryTrait(Trait):
    def __init__(self) -> None:
        super().__init__("海中恢复", "在大海天气中守+1，并于本人进攻轮初自然回血1/4。")

    def _at_sea(self) -> bool:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = ref() if ref is not None else None
        return bool(owner is not None and battle is not None and battle.unit_in_weather("大海", owner))

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name == "defense" and self._at_sea() else value

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner is not None and battle.unit_in_weather("大海", self.owner):
            battle.heal(HealContext(source=self.owner, target=self.owner, amount=0.25,
                                    action_name="海中自然回血"))
