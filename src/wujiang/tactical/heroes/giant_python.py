"""R284: the Giant Python's venom counters and short local marsh."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.snake_king import (
    PoisonMarsh, SnakeAttackCadence, VenomCounterStatus, present, snake_counters,
    snake_named, venom_counters,
)


class PythonVenomArmor(Trait):
    def __init__(self) -> None:
        super().__init__("巨蟒剧毒护甲", "自身每个剧毒计数点使守+1。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        return value + venom_counters(owner) if stat_name == "defense" and owner is not None else value


class PythonVenomLoss(Trait):
    def __init__(self) -> None:
        super().__init__("受伤耗毒", "每次真正受伤后自身失去至多一个剧毒计数点。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if owner is None or ctx.target is not owner or ctx.actual_damage <= 0:
            return
        point = next((status for status in owner.statuses if isinstance(status, VenomCounterStatus)
                      or status.name == "剧毒计数点"), None)
        if point is not None:
            owner.remove_status(point, battle)
            battle.log_public_event(f"{owner.name} 受伤后消耗一个剧毒计数点。", source=ctx.source, target=owner)


class PythonDamageMana(Trait):
    def __init__(self) -> None:
        super().__init__("受伤回魔", "每次真正受伤后回魔1，上限不变。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if owner is not None and ctx.target is owner and ctx.actual_damage > 0:
            gained = owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{owner.name} 受伤后回魔{gained:g}。",
                                        source=ctx.source, target=owner)


class PythonBigFang(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("python_big_fang", "大牙",
                         "每本人轮一次；破魔且不能回避，命中者得到2个剧毒计数点；本人本轮不能普攻。",
                         max_uses_per_turn=1, target_mode="enemy")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if present(unit)
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                unit.unit_id for unit in targets}:
            return False, "大牙目标不在范内。"
        return (True, "") if targets else (False, "没有合法的大牙目标。")

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> tuple[bool, str]:
        if actor is self.owner and self.uses_this_turn > 0:
            return False, "本轮使用大牙后不能普攻。"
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

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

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
        direct = min(target.current_hp, battle.damage_rule.calculate_damage(
            actor.stat("attack"), target.stat("defense")))
        weather = 14.0 if snake_named(target) else 24.0
        available_attack = max(0, actor.attack_actions_per_turn() - actor.attacks_used)
        attack_cost = 27.0 * min(1, available_attack)
        return direct * 100.0 + weather - attack_cost

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError("大牙目标已失效。")
        ctx = battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"),
            is_skill=True, ignore_shield=True, cannot_evade=True,
            action_name=self.name, tags={"skill", self.code},
        ))
        recipient = ctx.target
        if not ctx.cancelled and present(recipient) and not recipient.skill_non_damage_effects_blocked():
            recipient.add_status(VenomCounterStatus(), source=actor)
            recipient.add_status(VenomCounterStatus(), source=actor)
            battle.record_skill_effect(recipient)
            battle.log_public_event(f"{recipient.name} 被大牙命中，获得2个剧毒计数点。",
                                    source=actor, target=recipient)


class PythonLocalMarsh(PoisonMarsh):
    global_weather = False

    def __init__(self, cells: list[Position]) -> None:
        super().__init__()
        self.name = "毒性扩散。剧毒沼泽"
        self.description = "固定5×5的剧毒沼泽，持续至下一全局英雄轮末。"
        self.duration = 2
        self.cells = cells

    def affected_cells(self, battle: Battle) -> list[Position]:
        return self.cells

    def merge_into_existing(self, battle: Battle, existing_effects: list[Any]) -> bool:
        return False


class PythonPoisonSpread(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("python_poison_spread", "毒性扩散",
                         "每本人轮一次；自身周围5×5固定格成为剧毒沼泽，直到下一全局英雄轮末。",
                         max_uses_per_turn=1, target_mode="self")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), radius=2)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.cells(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": False}

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = set(self.cells(battle, actor))
        value = 0.0
        for unit in battle.all_units():
            if not present(unit) or not any(cell in cells for cell in battle.unit_cells(unit)):
                continue
            if battle.unit_in_weather("剧毒沼泽", unit):
                continue
            weather_gain = (12.0 + min(3, venom_counters(unit)) * 9.0
                            if snake_named(unit) else -snake_counters(unit) * 12.0)
            value += weather_gain if unit.player_id == actor.player_id else -weather_gain
        return value - 4.0 if value > 4.0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.cells(battle, actor)
        battle.add_field_effect(PythonLocalMarsh(cells), source=actor)
        battle.log_public_event(f"{actor.name} 在周围5×5制造局部剧毒沼泽。", source=actor)
