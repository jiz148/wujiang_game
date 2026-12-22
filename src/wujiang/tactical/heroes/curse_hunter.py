"""R382 诅咒猎手: debt-fed attacks and local mana reclamation."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.common import FlagStatus, is_mana_drain_immune, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _surrounding(battle: Battle, actor: Unit) -> list[Position]:
    occupied = set(battle.unit_cells(actor))
    return [cell for cell in square_around_cells(battle, occupied, 3) if cell not in occupied]


class CurseHunterDebtTrait(Trait):
    def __init__(self) -> None:
        super().__init__("魔之负债", "魔可为负；负魔时四维降低、普攻破魔吸魔，周围耗魔替本体回魔。")

    def on_enter_battle(self, battle: Battle) -> None:
        battle._has_mana_spend_observers = True

    def allows_negative_mana(self) -> bool:
        return True

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        if owner is not None and stat_name in {"attack", "defense", "speed", "attack_range"}:
            return max(1.0, value + min(0.0, owner.current_mana))
        return value

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any]) -> dict[str, Any]:
        return {"ignore_shield": True} if actor is self.owner and actor.current_mana < 0 else {}

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or owner.current_mana >= 0 or ctx.source is not owner
                or ctx.is_skill or "attack" not in ctx.tags or ctx.cancelled
                or ctx.actual_damage <= 0 or ctx.target.player_id == owner.player_id
                or is_mana_drain_immune(ctx.target)):
            return
        stolen = ctx.target.drain_mana(1.0)
        if stolen > 0:
            owner.gain_mana(stolen)
            battle.log_public_event(f"{owner.name} 的负魔普攻吸取 {ctx.target.name} {stolen:g} 魔。",
                                    source=owner, target=ctx.target)

    def on_any_mana_spent(self, battle: Battle, spender: Unit, amount: float) -> None:
        owner = self.owner
        if (not _present(owner) or owner.current_mana >= 0 or spender is owner
                or not _present(spender) or amount <= 0):
            return
        if any(cell in _surrounding(battle, owner) for cell in battle.unit_cells(spender)):
            owner.gain_mana(amount)


class SilverBulletSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("silver_bullet", "银质子弹",
                         "费1.5魔；每本人轮一次；范3单格技能伤，实际命中后目标一轮内不能用技能。",
                         mana_cost=1.5, max_uses_per_turn=1, target_mode="enemy")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 3

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.skill_can_select_rider(actor, self, unit)
                and battle.unit_target_in_range_and_line(actor, unit, 3)
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        target_ids = {unit.unit_id for unit in self.targets(battle, actor)}
        if not target_ids:
            return False, "范3内没有合法敌方目标。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in target_ids:
            return False, "银质子弹目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for target in targets for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.magic_immunity:
            return -1000.0
        damage = 0.0 if target.total_shields() else min(target.current_hp, battle.damage_rule.calculate_damage(
            actor.stat("attack"), target.stat("defense")))
        return damage * 100.0 + (45.0 if damage > 0 and not target.cannot_use_skills else 0.0) - 18.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                                  targets: list[Unit] | None = None, shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if not _present(target) or target.player_id == actor.player_id:
            return
        ctx = battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"),
            is_skill=True, action_name=self.name, tags={"skill", "silver_bullet"},
        ))
        if ctx.actual_damage > 0 and ctx.target.alive:
            ctx.target.add_status(FlagStatus("银质封技", "cannot_use_skills", duration=1,
                                         description="下一个本人进攻轮结束前不能使用技能。"), source=actor)


class NightmareHowlSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("nightmare_howl", "噩梦嚎哭",
                         "负魔时每本人轮一次；周围7×7其他单位受到等于魔欠绝对值威力的技能伤，无视魔免。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (False, "只有负魔时才能使用噩梦嚎哭。") if ok and actor.current_mana >= 0 else (ok, reason)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return _surrounding(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(_surrounding(battle, actor), ignore=actor)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.get_target_units_for_payload(battle, actor, {})
        return {"cells": positions_to_dict(_surrounding(battle, actor)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False,
                "power": max(0.0, -actor.current_mana)}

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_howl_power": max(0.0, -actor.current_mana)}

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}] if actor.current_mana < 0 else []

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.current_mana >= 0:
            return -1000.0
        power = -actor.current_mana
        total = -8.0
        for target in self.get_target_units_for_payload(battle, actor, payload):
            damage = 0.0 if target.total_shields() else min(target.current_hp,
                battle.damage_rule.calculate_damage(power, target.stat("defense")))
            total += damage * (110.0 if target.player_id != actor.player_id else -140.0)
        return total

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                                  targets: list[Unit] | None = None, shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        power = float(payload.get("declared_howl_power", max(0.0, -actor.current_mana)))
        if power <= 0:
            return
        for target in list(self.get_target_units_for_payload(battle, actor, payload)):
            if _present(target):
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=power, is_skill=True,
                    action_name=self.name, ignore_magic_immunity=True,
                    tags={"skill", "nightmare_howl"},
                ))
