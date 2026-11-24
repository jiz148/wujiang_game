"""R089 古代机甲: fortress toggle and piercing basic attack guard exchange."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, Skill, StatusEffect, Trait, Unit


class AncientFortressStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("古代机甲堡垒化", "守+3、范+3，速变为0；再次在本人轮开头使用可关闭。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name in {"defense", "attack_range"}:
            return value + 3
        if stat_name == "speed":
            return 0.0
        return value


class AncientFortressSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("fortress_form", "堡垒化",
                         "每本人轮最多一次、仅轮初可开关；开启守+3、范+3，速为0。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.move_used or actor.attacks_used or actor.performed_active_skill:
            return False, "堡垒化只能在本人回合开始时开关。"
        return True, ""

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        if not enemies or actor.position is None:
            return -1000.0
        nearest = min(battle.distance_between_units(actor, unit) for unit in enemies)
        if actor.has_status("古代机甲堡垒化"):
            return 20.0 + min(3.0, nearest - 3.0) * 10.0 if nearest > actor.targeting_range() else -1000.0
        threat = any(battle.distance_between_units(actor, unit) <= unit.targeting_range() + 1
                     for unit in enemies)
        can_attack_with_long_range = 1 < nearest <= actor.targeting_range() + 3
        if not threat and not can_attack_with_long_range:
            return -1000.0
        return 25.0 + (25.0 if threat else 0.0) + (35.0 if can_attack_with_long_range else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        active = actor.get_status("古代机甲堡垒化")
        if active is not None:
            actor.remove_status(active, battle)
            battle.log_public_event(f"{actor.name} 解除堡垒化。", source=actor)
        else:
            actor.add_status(AncientFortressStatus(), source=actor)
            battle.log_public_event(f"{actor.name} 进入堡垒化，守与范+3、速变为0。", source=actor)


class AncientGuardExchangeTrait(Trait):
    def __init__(self) -> None:
        super().__init__("古代机甲破魔守差", "普攻有效击中敌方后破魔附效：敌守-2，本体守+2。")

    def _apply_exchange(self, battle: Battle, ctx: DamageContext) -> None:
        actor = self.owner
        target = ctx.target
        if (actor is None or ctx.source is not actor or ctx.is_skill or "attack" not in ctx.tags
                or target.player_id == actor.player_id or not target.alive
                or (ctx.actual_damage <= 0 and not ctx.shield_consumed)
                or target.basic_attack_non_damage_effects_blocked()):
            return
        target.base_stats.defense -= 2
        actor.base_stats.defense += 2
        battle.log_public_event(f"{actor.name} 的普攻守差破魔：{target.name} 守-2，自己守+2。",
                                source=actor, target=target)

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        self._apply_exchange(battle, ctx)

    def on_damage_cancelled(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.shield_consumed:
            self._apply_exchange(battle, ctx)
