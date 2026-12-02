"""R276 goblin greed, personal spell dismissal, and defense reactions."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, QueuedAction, Skill, StatusEffect,
    TargetContext, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.skill_magic_immunity import AllSkillsIgnoreMagicImmunityTrait
from wujiang.tactical.heroes.mechanics.goblin_beg import GoblinBegSkill


class GoblinUnstoppableSkillsTrait(AllSkillsIgnoreMagicImmunityTrait):
    def __init__(self) -> None:
        super().__init__("哥布林技能无视魔免")


class GoblinGreedMoveBonus(StatusEffect):
    """Two extra normal moves only in the turn that declared greed."""

    def __init__(self) -> None:
        super().__init__("无谋的贪心加速", "本回合普通移动机会+2。")

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        return value + 2

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if owner is None or battle.current_turn_unit() is not owner:
            return
        owner.remove_status(self, battle)
        owner.add_status(GoblinGreedMoveLock(), source=owner)
        battle.log_public_event(f"{owner.name} 的贪心加速结束，之后两个己方回合不能移动。",
                                source=owner, target=owner)


class GoblinGreedMoveLock(StatusEffect):
    prevents_movement = True

    def __init__(self) -> None:
        super().__init__("无谋的贪心禁移", "之后两个此武将自己的回合不能移动。")
        self.remaining_allied_turns = 2

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if owner is None or battle.current_turn_unit() is not owner:
            return
        self.remaining_allied_turns -= 1
        if self.remaining_allied_turns <= 0:
            owner.remove_status(self, battle)
            battle.log_public_event(f"{owner.name} 的贪心禁移结束。", source=owner, target=owner)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["remaining_allied_turns"] = self.remaining_allied_turns
        return data


class GoblinGreedSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("goblin_greed", "无谋的贪心",
                         "每2本人轮一次；本回合普通移动机会+2，之后两个己方英雄回合不能移动。",
                         cooldown_turns=2, max_uses_per_turn=1, target_mode="self")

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
        if actor.cannot_move or actor.cannot_normal_move:
            return -1000.0
        if not any(unit.alive and not unit.banished for unit in battle.enemy_units(actor.player_id)):
            return -1000.0
        landings = battle.reachable_positions(
            actor, max_distance=actor.normal_move_distance(), use_movement_cost=True)
        if not any(all(component.normal_move_destination_allowed(battle, actor, cell)
                       for component in actor.iter_components()) for cell in landings):
            return -1000.0
        return 17.0 if actor.normal_move_actions_used else -12.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(GoblinGreedMoveBonus(), source=actor)
        battle.log_public_event(f"{actor.name} 使用无谋的贪心，本回合普通移动机会+2。",
                                source=actor, target=actor)


class GoblinDismissGuard(StatusEffect):
    expire_after_followup_tree = True

    def __init__(self, declaration_id: str, source_id: str) -> None:
        super().__init__("敷衍了事：本次无效", "本次敌方技能对哥布林的效果无效。")
        self.declaration_id = declaration_id
        self.source_id = source_id

    def blocks_declared_action_effect(self, battle: Battle,
                                      queued_action: QueuedAction) -> bool:
        return (queued_action.actor_id == self.source_id
                and queued_action.payload.get("declaration_id") == self.declaration_id)

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        queued = battle.resolving_action
        if (ctx.target is self.owner and queued is not None
                and self.blocks_declared_action_effect(battle, queued)):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 敷衍了事，本次技能对其无效。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        queued = battle.resolving_action
        if (ctx.target is self.owner and queued is not None
                and self.blocks_declared_action_effect(battle, queued)):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 敷衍了事，本次伤害无效。"


class GoblinDismissSkill(Skill):
    ai_owned_reaction_only = True

    def __init__(self) -> None:
        super().__init__("goblin_dismiss", "敷衍了事",
                         "每2本人轮一次；响应范3内敌人的技能，使本次技能对本人无效，并使施术者魔+2。",
                         cooldown_turns=2, timing="instant", target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        return False, "敷衍了事须响应敌方技能。"

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        source = battle.units.get(queued_action.actor_id)
        if (queued_action.action_type != "skill" or source is None
                or source.player_id == actor.player_id
                or battle.distance_between_units(actor, source) > 3):
            return False, "只能响应范3内敌人使用的技能。"
        if (actor.unit_id not in queued_action.reaction_target_unit_ids
                and not set(battle.unit_cells(actor)).intersection(queued_action.reaction_target_cells)):
            return False, "本次技能没有影响哥布林。"
        return True, ""

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: QueuedAction) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id],
                "secondary_cells": [], "requires_target": False}

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id,
                 "action_code": self.code}]

    def ai_reaction_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_reaction_payloads(context.battle, context.actor,
                                         context.queued_action, context.option)

    def ai_lightweight_reaction_score(self, battle: Battle, actor: Unit,
                                      queued_action: QueuedAction,
                                      payload: dict[str, Any]) -> float:
        if not self.can_react_to(battle, actor, queued_action)[0]:
            return -1000.0
        return 130.0 if battle.queued_action_would_damage_unit(queued_action, actor) else 35.0

    def ai_reaction_score(self, context: Any) -> float:
        return self.ai_lightweight_reaction_score(context.battle, context.actor,
                                                  context.queued_action, context.payload)

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        original = getattr(battle, "_reaction_trait_suppression_action", None)
        if (original is None or original.actor_id != queued_action.actor_id
                or original.payload.get("declaration_id") != queued_action.payload.get("declaration_id")):
            raise ActionError("敷衍了事找不到原技能声明。")
        source = battle.units.get(queued_action.actor_id)
        if source is None:
            return
        actor.add_status(GoblinDismissGuard(
            str(original.payload.get("declaration_id") or ""), source.unit_id), source=actor)
        gained = source.gain_mana(2)
        battle.log_public_event(f"{actor.name} 敷衍 {source.name} 的技能，仅本人免受本次效果；"
                                f"{source.name} 魔+{gained:g}。", source=actor, target=source)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("敷衍了事只能在敌方技能连锁窗使用。")


class GoblinBeggingSkill(GoblinBegSkill):
    def __init__(self) -> None:
        super().__init__("goblin_beg", protection_turn_ends=2,
                         all_enemy_damage=True, source_in_range=True)
