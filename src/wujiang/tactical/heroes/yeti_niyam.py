"""R386 尼亚姆: three-marker execution and team-wide ice sage support."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    Battle, DamageContext, HealContext, QueuedAction, Skill, StatusEffect, Trait, Unit,
    direct_scoring,
)
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.common import LightWallSkill
from wujiang.tactical.heroes.mechanics.hell_dog_hunter import HellTeleportSkill


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _eligible_allies(battle: Battle, actor: Unit) -> list[Unit]:
    return [unit for unit in battle.player_units(actor.player_id)
            if _present(unit) and not unit.skill_non_damage_effects_blocked()]


class NiyamMarkers(StatusEffect):
    def __init__(self, count: int = 1) -> None:
        super().__init__("尼亚姆指示物", "积累三枚后才可普攻；每次普攻后清空。")
        self.count = max(0, min(3, count))

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["count"] = self.count
        return data


def marker_count(actor: Unit) -> int:
    status = actor.get_status("尼亚姆指示物")
    return status.count if isinstance(status, NiyamMarkers) else 0


class NiyamGlobalTargeting(Trait):
    def __init__(self) -> None:
        super().__init__("全场指定", "可以攻击或以技能选择场上任意格的合法目标。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(value, 99.0) if stat_name == "attack_range" else value

    def ignores_direct_unit_target_line(self, battle: Battle, actor: Unit) -> bool:
        return actor is self.owner


class NiyamAttackGate(Trait):
    def __init__(self) -> None:
        super().__init__("三枚指示物攻击资格", "不足三枚尼亚姆指示物时不能普攻。")

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> tuple[bool, str]:
        if actor is self.owner and marker_count(actor) < 3:
            return False, "需要三枚尼亚姆指示物才能攻击。"
        return True, ""


class NiyamAttackConsumesMarkers(Trait):
    def __init__(self) -> None:
        super().__init__("攻击消耗三枚指示物", "每次普通攻击完成后移除三枚尼亚姆指示物。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or payload.get("basic_attack_cancelled"):
            return
        status = actor.get_status("尼亚姆指示物")
        if isinstance(status, NiyamMarkers):
            actor.remove_status(status, battle)
            battle.log_public_event(f"{actor.name} 攻击后移除三枚尼亚姆指示物。", source=actor)


class NiyamAttackPenetration(Trait):
    def __init__(self) -> None:
        super().__init__("尼亚姆破灭普攻", "普攻无视物免、破魔且无法被回避。")

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if actor is not self.owner:
            return {}
        return {"ignore_physical_immunity": True,
                "ignore_shield": True, "cannot_evade": True}


class NiyamDamageDestroys(Trait):
    def __init__(self) -> None:
        super().__init__("实损即击毁", "受到本单位任何实际伤害的单位直接被破坏。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.source is not self.owner or ctx.actual_damage <= 0
                or not ctx.target.alive or direct_scoring()):
            return
        ctx.target.current_hp = 0.0
        ctx.target.alive = False
        battle.log_public_event(f"{ctx.target.name} 因尼亚姆造成实际伤害而直接被破坏。",
                                source=self.owner, target=ctx.target)


class NiyamPassivePierceGuard(StatusEffect):
    ignores_incoming_piercing = True
    expire_with_chain = True

    def __init__(self) -> None:
        super().__init__("尼亚姆光墙抗破魔", "本次连锁的光墙盾无视破魔。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and self.owner.temporary_shields > 0:
            ctx.ignore_shield = False
            ctx.half_ignore_shield = False
            ctx.forecast_shield_pierce_probability = 0.0


class NiyamLightWallSkill(LightWallSkill):
    def apply_shields(self, battle: Battle, actor: Unit, targets: list[Unit]) -> None:
        previous = {unit.unit_id: unit.temporary_shields for unit in targets}
        super().apply_shields(battle, actor, targets)
        for unit in targets:
            if unit.alive and unit.temporary_shields > previous[unit.unit_id]:
                unit.add_status(NiyamPassivePierceGuard(), source=actor)


class NiyamTeleportSkill(HellTeleportSkill):
    def __init__(self) -> None:
        super().__init__()
        self.description = "本战一次；瞬移到全场任意完整合法落格。"


class NiyamCoinSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        raise NotImplementedError

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if direct_scoring() or getattr(battle, "_ai_probe_active", False) or getattr(battle, "_forecasting_action", False):
            return
        success = battle.roll_chance(0.5, action_name=self.name,
                                     beneficiary_player_id=actor.player_id)
        battle.log_public_event(f"{actor.name} 的【{self.name}】{'成功' if success else '失败'}。",
                                source=actor)
        if success:
            self.apply_success(battle, actor)

    def apply_success(self, battle: Battle, actor: Unit) -> None:
        raise NotImplementedError


class NiyamMeditateSkill(NiyamCoinSkill):
    def __init__(self) -> None:
        super().__init__("niyam_meditate", "静坐", "每本人轮一次；1/2成功后放一枚指示物，最多三枚。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        allowed, reason = super().can_use(battle, actor, payload)
        if allowed and actor.skill_non_damage_effects_blocked():
            return False, "寒霜中本体不受静坐的非伤害效果。"
        if allowed and marker_count(actor) >= 3:
            return False, "尼亚姆指示物已达三枚。"
        return allowed, reason

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.skill_non_damage_effects_blocked() or marker_count(actor) >= 3:
            return -100.0
        return (25.0, 39.0, 57.0)[marker_count(actor)]

    def apply_success(self, battle: Battle, actor: Unit) -> None:
        old = actor.get_status("尼亚姆指示物")
        if isinstance(old, NiyamMarkers):
            old.count = min(3, old.count + 1)
            count = old.count
        else:
            new = NiyamMarkers()
            actor.add_status(new, source=actor)
            count = marker_count(actor)
        battle.log_public_event(f"{actor.name} 获得一枚尼亚姆指示物，现有{count}枚。",
                                source=actor, target=actor)


class NiyamNatureSkill(NiyamCoinSkill):
    def __init__(self) -> None:
        super().__init__("niyam_nature", "自然", "每本人轮一次；1/2成功后所有己方单位血魔全满。",
                         max_uses_per_turn=1, target_mode="self")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        value = sum(max(0.0, unit.max_health - unit.current_hp) * 75.0
                    + max(0.0, unit.max_mana() - unit.current_mana) * 17.0
                    for unit in _eligible_allies(battle, actor))
        return value * 0.5 - 3.0

    def apply_success(self, battle: Battle, actor: Unit) -> None:
        for unit in _eligible_allies(battle, actor):
            battle.heal(HealContext(source=actor, target=unit,
                                    amount=max(0.0, unit.max_health - unit.current_hp),
                                    action_name=self.name))
            unit.gain_mana(max(0.0, unit.max_mana() - unit.current_mana))


class NiyamTranscendStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("尼亚姆超越", "攻守各+2，持续一轮。", duration=2,
                         tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 2 if stat_name in {"attack", "defense"} else value


class NiyamTranscendSkill(NiyamCoinSkill):
    def __init__(self) -> None:
        super().__init__("niyam_transcend", "超越", "每本人轮一次；1/2成功后所有己方单位攻守各+2一轮。",
                         max_uses_per_turn=1, target_mode="self")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        value = sum(30.0 if unit.can_take_turn_actions(battle) else 20.0
                    for unit in _eligible_allies(battle, actor)
                    if not unit.has_status("尼亚姆超越"))
        return value * 0.5 - 3.0

    def apply_success(self, battle: Battle, actor: Unit) -> None:
        for unit in _eligible_allies(battle, actor):
            status = unit.get_status("尼亚姆超越")
            if isinstance(status, NiyamTranscendStatus):
                status.duration = 2
            else:
                unit.add_status(NiyamTranscendStatus(), source=actor)
            battle.log_public_event(f"{unit.name} 因尼亚姆超越攻守各+2。", source=actor, target=unit)


class NiyamAIPolicy(HeroAIPolicy):
    def single_attack_score(self, battle: Battle, actor: Unit, target: Unit | None,
                            payload: dict[str, Any], profile: Any, shared: Any) -> float | None:
        if target is None or target.player_id == actor.player_id:
            return None
        estimated = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
        if estimated <= 0:
            return -50.0
        return target.current_hp * 100.0 + shared.hostile_unit_value(target) + 80.0
