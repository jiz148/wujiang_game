"""R232 hard shell dragon: dragon dance, armor recovery and action trade."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, Skill, Trait, Unit
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _dragon_heroes(battle: Battle, actor: Unit) -> list[Unit]:
    area = set(square_around_cells(battle, battle.unit_cells(actor), 2))
    return [unit for unit in battle.all_units()
            if unit.alive and not unit.banished and unit.position is not None
            and not unit.is_summon and not unit.is_clone
            and (unit is actor or unit.race in {"古龙", "飞龙"})
            and any(cell in area for cell in battle.unit_cells(unit))]


class DragonDanceStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("龙之舞", attack_delta=1, speed_delta=1, duration=3,
                         tick_scope="owner_turn_end", description="攻、速各+1，持续3次本人轮末；不可叠加。")


class DragonDanceSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("dragon_dance", "龙之舞",
                         "费1魔，每3本人轮一次；本人及周围5×5古龙/飞龙武将攻、速各+1，持续3轮，不可叠加。",
                         mana_cost=1, cooldown_turns=3, target_mode="self")

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Any]:
        return square_around_cells(battle, battle.unit_cells(actor), 2)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return _dragon_heroes(battle, actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"dragon_dance_targets": [unit.unit_id for unit in _dragon_heroes(battle, actor)]}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        units = _dragon_heroes(battle, actor)
        return {"cells": positions_to_dict(self.get_target_cells_for_payload(battle, actor, {})),
                "target_unit_ids": [unit.unit_id for unit in units],
                "secondary_cells": [], "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        declared = set(payload.get("dragon_dance_targets") or [unit.unit_id for unit in _dragon_heroes(battle, actor)])
        for target in _dragon_heroes(battle, actor):
            if target.unit_id not in declared or target.has_status("龙之舞"):
                continue
            if target is not actor:
                ctx = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                             is_hostile=target.player_id != actor.player_id)
                if ctx.cancelled:
                    continue
            target.add_status(DragonDanceStatus(), source=actor)
            battle.record_skill_effect(target)
            battle.log_public_event(f"{target.name} 获得龙之舞：攻、速各+1。", source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = -30.0
        for unit in _dragon_heroes(battle, actor):
            if unit.has_status("龙之舞"):
                continue
            gain = 38.0 + (12.0 if unit is actor else 0.0)
            value += gain if unit.player_id == actor.player_id else -gain
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class EarthDragonRageTrait(Trait):
    def __init__(self) -> None:
        super().__init__("地龙之怒", "开启时每个敌方武将轮末令本体当时最终守恰为5。")
        self.enabled = False

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if (not self.enabled or owner is None or not owner.alive or owner.banished
                or owner.position is None or battle.is_army_turn()
                or ended_player_id == owner.player_id):
            return
        before = owner.stat("defense")
        # R232-2=B fixes the displayed defense after all currently active
        # modifiers. Preserve each modifier's normal expiry and future effect.
        owner.base_stats.defense += 5 - before
        if before != 5:
            battle.log_public_event(f"{owner.name} 的地龙之怒使守变为5。", source=owner)


def _rage(actor: Unit) -> EarthDragonRageTrait:
    trait = next((item for item in actor.traits if isinstance(item, EarthDragonRageTrait)), None)
    if trait is None:
        raise ValueError("地龙之怒特性未装配。")
    return trait


class EarthDragonRageSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("earth_dragon_rage", "地龙之怒",
                         "开关技能，每本人轮开始最多切换一次；开启期间敌方武将轮末最终守变为5。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.move_used or actor.attacks_used or actor.performed_active_skill:
            return False, "地龙之怒仅可在本人回合开始时切换。"
        return True, ""

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        trait = _rage(actor)
        trait.enabled = not trait.enabled
        battle.log_public_event(f"{actor.name} {'开启' if trait.enabled else '关闭'}地龙之怒。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if _rage(actor).enabled:
            return -1000.0
        if not any(unit.alive and not unit.banished for unit in battle.enemy_units(actor.player_id)):
            return -1000.0
        # It can only be switched on before other actions. Enable it now so a
        # later armor trade can be recovered at the enemy turn end.
        return 180.0 + max(0.0, 5.0 - actor.stat("defense")) * 20.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class ArmorTradeTrait(Trait):
    def __init__(self) -> None:
        super().__init__("守换行动", "每次可被能力重置的基础守-1；同轮可重复，每次普通移动和普攻额度各+1。")
        self.extra_actions = 0

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.extra_actions = 0

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + self.extra_actions

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        return value + self.extra_actions


def _armor_trade(actor: Unit) -> ArmorTradeTrait:
    trait = next((item for item in actor.traits if isinstance(item, ArmorTradeTrait)), None)
    if trait is None:
        raise ValueError("守换行动特性未装配。")
    return trait


class ArmorTradeSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("armor_trade_action", "守换行动",
                         "基础守永久-1（可被能力重置）；同轮可重复，当前本人轮普通移动和普攻额度各+1；基础守最低1。", target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if actor.base_stats.defense > 1 else (False, "当前基础守必须大于1。")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.base_stats.defense <= 1:
            return
        actor.base_stats.defense -= 1
        _armor_trade(actor).extra_actions += 1
        battle.log_public_event(f"{actor.name} 守-1，当前轮普通移动和普攻次数各+1。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.base_stats.defense <= 1:
            return -1000.0
        attack_needed = actor.attacks_used >= actor.attack_actions_per_turn()
        move_needed = actor.normal_move_actions_used >= actor.normal_move_actions_per_turn()
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished and unit.position is not None]
        if not enemies or not (attack_needed or move_needed):
            return -1000.0
        near = min(battle.distance_between_units(actor, unit) for unit in enemies)
        if attack_needed and near <= actor.stat("attack_range"):
            return 70.0
        if move_needed and near <= actor.normal_move_distance() + actor.stat("attack_range"):
            return 32.0
        return -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
