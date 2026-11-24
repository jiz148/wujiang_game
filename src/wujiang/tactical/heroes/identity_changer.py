"""R080 ID变更者: side-changing assassin and involuntary allied attacks."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.common import DrainManaSkill, StatModifierStatus, positions_to_dict


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


class FixedRangeDrainManaSkill(DrainManaSkill):
    """The source explicitly gives 范3 even though this hero's own range is unlimited."""

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 3


class RecoilSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("recoil", "反噬", "费2魔，每本人轮一次，本轮攻+2。",
                         mana_cost=2, max_uses_per_turn=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        if actor.attacks_used >= actor.attack_actions_per_turn():
            return -25.0
        gain = 0.0
        for target in battle.enemy_units(actor.player_id):
            if not _present(target) or target.physical_immunity or not battle.unit_target_in_range_and_line(
                    actor, target, actor.targeting_range()):
                continue
            defense = target.stat("defense")
            before = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack") + 1, defense))
            after = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack") + 3, defense))
            gain = max(gain, after - before)
        # The buff can precede a normal attack in the same turn. Prioritize that
        # sequence only when it changes the expected hit by a meaningful amount.
        return 600.0 + gain * 100.0 - 14.0 if gain >= 0.5 else -14.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(StatModifierStatus(
            "反噬", attack_delta=2, duration=1, tick_scope="owner_turn_end",
            description="本轮攻+2。"), source=actor)
        battle.log_public_event(f"{actor.name} 发动反噬，本轮攻+2。", source=actor)


class CampTransferSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("camp_transfer", "阵营转移", "费5魔，把本人的控制权交给对手；原回合槽位保留。",
                         mana_cost=5, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        allowed, reason = super().can_use(battle, actor, payload)
        if not allowed:
            return allowed, reason
        opponent = 2 if actor.player_id == 1 else 1
        if not any(_present(unit) and not unit.is_summon
                   for unit in battle.player_units(opponent)):
            return False, "对方没有可接管此武将的英雄。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        old_player = actor.player_id
        new_owner = next((unit for unit in battle.player_units(2 if old_player == 1 else 1)
                          if _present(unit) and not unit.is_summon), None)
        if new_owner is None:
            raise ActionError("对方没有可接管此武将的英雄。")
        battle.transfer_unit_control(actor, new_owner)
        battle.log_public_event(f"{actor.name} 的控制权从玩家{old_player}转给玩家{actor.player_id}。",
                                source=actor)


class UnlimitedRangeTrait(Trait):
    def __init__(self) -> None:
        super().__init__("无限范围", "不限制直接瞄准距离，仍需普通目标形状及直线。")

    def modify_targeting_range(self, value: int) -> int:
        owner = self.owner
        reference = getattr(owner, "_battle_ref", None)
        battle = reference() if reference is not None else None
        return max(value, battle.width, battle.height) if battle is not None else value


class ExtraBasicAttackPowerTrait(Trait):
    def __init__(self) -> None:
        super().__init__("普攻伤害+1", "本人的普通攻击威力+1。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and not ctx.is_skill and "attack" in ctx.tags:
            ctx.attack_power += 1


class AlliedDamageImmunityTrait(Trait):
    def __init__(self) -> None:
        super().__init__("己方伤害免疫", "不承受当前同方来源的伤害。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if owner is not None and ctx.target is owner and ctx.source is not None \
                and ctx.source.player_id == owner.player_id:
            ctx.cancelled = True
            ctx.reason = "己方伤害免疫"


def _resolve_involuntary_attack(battle: Battle, actor: Unit, queued: Any) -> None:
    target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
    if not _present(actor) or not _present(target) or target.player_id != actor.player_id:
        battle.log_public_event(f"{actor.name} 的强制友军普攻失去目标。", source=actor)
        return
    payload = {"type": "attack", "unit_id": actor.unit_id,
               "target_unit_id": target.unit_id, "attack_cost": 0,
               "forced_allied_attack_target_id": target.unit_id,
               "movement_followup_attack": True}
    damage = battle.resolve_attack_damage(actor, target, action_name="失控普攻",
                                          tags={"id_involuntary_attack"}, payload=payload)
    actor.notify_basic_attack_finished(battle, payload,
                                       [damage] if damage is not None else [],
                                       missed=damage is None)
    battle.log_public_event(f"{actor.name} 强制普攻 {target.name}。", source=actor, target=target)


class InvoluntaryAttackTrait(Trait):
    ai_optional_choice_owned = True
    requires_damage_choice = True

    def __init__(self) -> None:
        super().__init__("失控友军普攻", "除整场第一英雄轮外，每轮初强制普攻最近的其他己方单位。")

    def can_attack_target(self, battle: Battle, actor: Unit, target: Unit) -> tuple[bool, str]:
        if actor is self.owner and target.player_id == actor.player_id:
            return False, "只有轮初失控普攻可以指向己方单位。"
        return True, ""

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        actor = self.owner
        if not _present(actor) or battle.turn_number <= 1:
            return
        if actor.cannot_attack:
            battle.log_public_event(f"{actor.name} 当前不能攻击，轮初强制普攻失败。", source=actor)
            return
        allies = [unit for unit in battle.player_units(actor.player_id)
                  if _present(unit) and unit is not actor]
        if not allies:
            return
        nearest = min(battle.distance_between_units(actor, unit) for unit in allies)
        closest = [unit for unit in allies
                   if battle.distance_between_units(actor, unit) == nearest]
        legal = [unit for unit in closest if battle.unit_target_in_range_and_line(
            actor, unit, actor.targeting_range())]
        if not legal:
            battle.log_public_event(f"{actor.name} 的最近己方单位不可合法瞄准，强制普攻失败。", source=actor)
            return
        if len(legal) == 1:
            target = legal[0]
        else:
            chosen_id = battle.optional_position_choice(
                actor, [unit.unit_id for unit in legal], action_name="选择最近己方单位接受强制普攻",
                kind="required_unit_selection",
                choice_context={"source_unit_id": actor.unit_id, "involuntary_attack": True,
                                "option_labels": {unit.unit_id: unit.name for unit in legal}})
            target = next((unit for unit in legal if unit.unit_id == chosen_id), None)
            if target is None:
                raise ActionError("请选择同距的合法己方单位。")
        queued = battle.build_skill_effect_action(
            actor=actor, display_name="失控普攻", effect_code="id_involuntary_attack",
            payload={"type": "attack", "unit_id": actor.unit_id,
                     "target_unit_id": target.unit_id, "attack_cost": 0,
                     "movement_followup_attack": True},
            target_units=[target], target_cells=battle.unit_cells(target),
            include_cell_units=False, effect_resolver=_resolve_involuntary_attack,
            hostile=True)
        queued.action_type = "attack"
        battle.queue_followup_action(queued)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if actor is not self.owner or not context.get("involuntary_attack"):
            return None
        target = battle.units.get(choice)
        if target is None or target.player_id != actor.player_id:
            return -1000.0
        return (target.stat("defense") * 3.0 + target.total_shields() * 8.0
                + target.current_hp * 2.0 - target.stat("attack") * 0.5)


