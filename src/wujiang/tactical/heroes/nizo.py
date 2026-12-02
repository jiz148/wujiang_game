"""R183 Nizo: clan tactics, weather tempo, and optional lethal substitution."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, HealContext, Skill, StatusEffect, Unit
from wujiang.tactical.heroes.mechanics.clan_guard import ClanGuardTraitBase, clan_neighbors


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


def _in_purple_weather(battle: Battle, owner: Unit) -> bool:
    return battle.unit_in_weather("紫炎的霞城", owner)


class NizoBurstStatus(StatusEffect):
    def __init__(self, applied_turn: int, player_id: int) -> None:
        super().__init__("六武冢的爆发", "攻守速各+1，至下个敌方英雄回合结束。", duration=None)
        self.applied_turn = applied_turn
        self.player_id = player_id

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in {"attack", "defense", "speed"} else value

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if (self.owner is not None and ended_player_id != self.player_id
                and battle.current_turn_unit() is not None and battle.turn_number > self.applied_turn):
            self.owner.remove_status(self, battle)


class NizoJusticeStatus(StatusEffect):
    extra_attack_actions = 2

    def __init__(self, turn_number: int) -> None:
        super().__init__("六武冢的正义执行", "本实际回合普攻次数+2；普攻被实际回避后最多恢复一次普通移动。")
        self.turn_number = turn_number
        self.extra_move_actions = 0

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + self.extra_attack_actions

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        return value + self.extra_move_actions

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or battle.turn_number != self.turn_number:
            return
        evaded = set(payload.get("completed_evasion_unit_ids") or ())
        if not evaded:
            return
        landed = {ctx.target.unit_id for ctx in damage_contexts if not ctx.cancelled}
        if not (evaded - landed):
            return
        if actor.normal_move_actions_used >= actor.normal_move_actions_per_turn():
            self.extra_move_actions += 1
            battle.log_public_event(f"{actor.name} 的普攻被回避，恢复一次普通移动。",
                                    source=actor, target=actor)

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if self.owner is not None and battle.turn_number == self.turn_number:
            self.owner.remove_status(self, battle)


class NizoWeatherSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def allows_additional_use_during_cooldown(self, battle: Battle, actor: Unit) -> bool:
        return _in_purple_weather(battle, actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        raise NotImplementedError

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class NizoBurstSkill(NizoWeatherSkill):
    def __init__(self) -> None:
        super().__init__("nizo_burst", "六武冢的爆发",
                         "3轮一次；紫炎天气改为每轮一次。攻守速+1至下个敌方英雄回合结束。",
                         cooldown_turns=3, max_uses_per_turn=1, target_mode="self")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for status in list(actor.statuses):
            if isinstance(status, NizoBurstStatus):
                actor.remove_status(status, battle)
        actor.add_status(NizoBurstStatus(battle.turn_number, actor.player_id), source=actor)
        battle.log_public_event(f"{actor.name} 爆发，攻守速各+1至下个敌方英雄回合末。",
                                source=actor, target=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.has_status("六武冢的爆发"):
            return -100.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearest = min((battle.distance_between_units(actor, enemy) for enemy in enemies), default=99)
        return 36.0 if nearest <= 5 else (18.0 if nearest <= 8 else -10.0)


class NizoJusticeSkill(NizoWeatherSkill):
    def __init__(self) -> None:
        super().__init__("nizo_justice", "六武冢的正义执行",
                         "3轮一次；紫炎天气改为每轮一次。本回合普攻+2次，真正被回避后最多补一次普通移动。",
                         cooldown_turns=3, max_uses_per_turn=1, target_mode="self")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for status in list(actor.statuses):
            if isinstance(status, NizoJusticeStatus):
                actor.remove_status(status, battle)
        actor.add_status(NizoJusticeStatus(battle.turn_number), source=actor)
        battle.log_public_event(f"{actor.name} 正义执行，本回合普攻次数+2。",
                                source=actor, target=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.has_status("六武冢的正义执行"):
            return -100.0
        remaining = actor.attack_actions_per_turn() + NizoJusticeStatus.extra_attack_actions - actor.attacks_used
        if actor.cannot_attack or remaining <= 0:
            return -30.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearest = min((battle.distance_between_units(actor, enemy) for enemy in enemies), default=99)
        if nearest <= actor.targeting_range():
            return 95.0
        if nearest <= actor.targeting_range() + actor.remaining_normal_move_distance(battle):
            return 55.0
        return -25.0


class NizoClanGuardTrait(ClanGuardTraitBase):
    def __init__(self) -> None:
        super().__init__("六武冢护卫", "紫炎天气自然回血且两战技每轮可用；11×11内有其他六武冢/紫炎单位时守+1，并可代受其致命伤。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        if stat_name != "defense" or not _present(owner):
            return value
        battle_ref = getattr(owner, "_battle_ref", None)
        battle = battle_ref() if battle_ref is not None else None
        return value + 1 if battle is not None and clan_neighbors(battle, owner) else value

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner is not None and _in_purple_weather(battle, self.owner):
            battle.heal(HealContext(source=self.owner, target=self.owner,
                                    amount=0.25, action_name="紫炎的霞城自然回血"))

