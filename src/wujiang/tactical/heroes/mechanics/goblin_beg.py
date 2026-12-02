"""Shared goblin pleading reaction: local protection and one committed refund."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect,
    TargetContext, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict


class GoblinBegGuard(StatusEffect):
    def __init__(self, owner_id: str, source_declaration_id: str,
                 *, turn_ends: int, all_enemy_damage: bool) -> None:
        super().__init__("求饶保护", "本次敌攻或技能对本人无效，保护持续到指定英雄回合结束。")
        self.protected_unit_id = owner_id
        self.source_declaration_id = source_declaration_id
        self.turn_ends = turn_ends
        self.all_enemy_damage = all_enemy_damage

    def can_be_selected_by(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        owner = self.owner
        if owner is not None and actor.player_id != owner.player_id:
            return False, f"{owner.name} 正受求饶保护，敌方不能对其声明攻击或技能。"
        return True, ""

    def blocks_declared_action_effect(self, battle: Battle,
                                      queued_action: QueuedAction) -> bool:
        owner = self.owner
        return bool(owner is not None and queued_action.source_player_id != owner.player_id
                    and (queued_action.action_type in {"attack", "skill", "skill_effect"}
                         or queued_action.payload.get("declaration_id") == self.source_declaration_id))

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        queued = battle.resolving_action
        if ctx.target is self.owner and queued is not None and self.blocks_declared_action_effect(battle, queued):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 受到求饶保护，本次效果无效。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        queued = battle.resolving_action
        if (ctx.target is owner and ctx.source is not None
                and ctx.source.player_id != owner.player_id
                and ((queued is not None and self.blocks_declared_action_effect(battle, queued))
                     or self.all_enemy_damage)):
            ctx.cancelled = True
            ctx.reason = f"{owner.name} 受到求饶保护，本次伤害无效。"

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        self.turn_ends -= 1
        if self.turn_ends <= 0 and self.owner is not None:
            self.owner.remove_status(self, battle)


class GoblinBegSkill(Skill):
    """The source action continues for other recipients; its committed cost is refunded."""

    ai_owned_reaction_only = True
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self, code: str, *, protection_turn_ends: int,
                 all_enemy_damage: bool, source_in_range: bool = False) -> None:
        super().__init__(code, "求饶",
                         "敌方攻或技能影响本人时连锁；本次对本人无效，退还敌方已付资源，并获得额外移动机会。",
                         cooldown_turns=2, timing="instant", target_mode="self")
        self.protection_turn_ends = protection_turn_ends
        self.all_enemy_damage = all_enemy_damage
        self.source_in_range = source_in_range
        self.reacts_to_unaffected_enemy_action = source_in_range

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        return False, "求饶须响应敌方攻或技能。"

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if (queued_action.source_player_id == actor.player_id
                or queued_action.action_type not in {"attack", "skill"}):
            return False, "求饶只能响应敌方攻击或技能。"
        if self.source_in_range:
            source = battle.units.get(queued_action.actor_id)
            if (source is None or source.position is None
                    or battle.distance_between_units(actor, source) > actor.targeting_range()):
                return False, "敌方攻技使用者不在哥布林当前范内。"
        elif (actor.unit_id not in queued_action.reaction_target_unit_ids
              and not set(battle.unit_cells(actor)).intersection(queued_action.reaction_target_cells)):
            return False, "本次攻击或技能没有影响哥布林。"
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
        source = battle.units.get(queued_action.actor_id)
        if source is None or not self.can_react_to(battle, actor, queued_action)[0]:
            return -1000.0
        would_hurt = battle.queued_action_would_damage_unit(queued_action, actor)
        power = float(queued_action.payload.get("declared_source_attack") or source.stat("attack"))
        expected = battle.damage_rule.calculate_damage(power, actor.stat("defense")) if would_hurt else 0.0
        return (200.0 if would_hurt and expected >= actor.current_hp else
                45.0 + expected * 80.0 if would_hurt else 20.0)

    def ai_reaction_score(self, context: Any) -> float:
        return self.ai_lightweight_reaction_score(context.battle, context.actor,
                                                  context.queued_action, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (actor is not self.owner or prompt.get("kind") != "optional_placement"
                or context.get("goblin_beg_move") != self.code):
            return None
        if choice == "decline":
            return -10.0
        try:
            x, y = (int(part) for part in choice.split(","))
        except (ValueError, TypeError):
            return -1000.0
        destination = Position(x, y)
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None and not unit.banished]
        if not enemies:
            return 0.0
        old = min(battle.distance_between_units(actor, unit) for unit in enemies)
        new = min(battle.unit_distance_to_cell(unit, destination) for unit in enemies)
        return 15.0 + (new - old) * (20.0 if actor.current_hp < actor.max_health else 5.0)

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        original = getattr(battle, "_reaction_trait_suppression_action", None)
        if (original is None or original.actor_id != queued_action.actor_id
                or original.payload.get("declaration_id") != queued_action.payload.get("declaration_id")):
            raise ActionError("求饶找不到正在结算的原行动。")
        declaration_id = str(original.payload.get("declaration_id") or "")
        actor.add_status(GoblinBegGuard(actor.unit_id, declaration_id,
                                        turn_ends=self.protection_turn_ends,
                                        all_enemy_damage=self.all_enemy_damage), source=actor)
        refunded = battle.refund_queued_action_resources(original)
        battle.log_public_event(
            f"{actor.name} 求饶，本次敌方动作对其无效"
            + ("，敌方费用、次数和冷却已退还。" if refunded else "。"),
            source=actor)
        if actor.position is None or actor.cannot_move or actor.cannot_normal_move:
            return
        destinations = [cell for cell in battle.reachable_positions(
            actor, max_distance=actor.normal_move_distance(), use_movement_cost=True)
            if cell != actor.position and all(
                component.normal_move_destination_allowed(battle, actor, cell)
                for component in actor.iter_components())]
        if not destinations:
            return
        options = [f"{cell.x},{cell.y}" for cell in destinations]
        chosen = battle.optional_position_choice(
            actor, options, action_name="求饶：本次额外移动机会（可放弃）",
            kind="optional_placement",
            choice_context={"source_unit_id": actor.unit_id,
                            "goblin_beg_move": self.code,
                            "placement_cells": positions_to_dict(destinations)},
        )
        if chosen in options:
            destination = destinations[options.index(chosen)]
            moved = battle.move_unit(
                actor, destination, max_distance=actor.normal_move_distance(),
                triggered_by_reaction=True, tags={self.code, "bonus_normal_move"},
            )
            if not moved.cancelled:
                battle.log_public_event(f"{actor.name} 利用求饶在对方回合额外移动一次。",
                                        source=actor)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("求饶只能在敌方攻或技能的连锁窗使用。")
