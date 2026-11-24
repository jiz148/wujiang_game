"""R285: persistent snake points from a spray and an interrupting fang."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Position, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.ai_policy import AIReactionScoreContext
from wujiang.tactical.heroes.common import match_payload_pattern, positions_to_dict
from wujiang.tactical.heroes.mechanics.area_helpers import (
    area_patterns_preview, combined_remote_rectangle_patterns,
)
from wujiang.tactical.heroes.snake_king import (
    SnakeAttackCadence, SnakeCounterStatus, present, snake_counters,
)


class RattlesnakeSpray(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("venom_spray", "毒液喷射",
                         "每本人轮一次；范内选完整2×2，无伤害，实际命中者获得永久毒蛇计数点。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [cells for cells in combined_remote_rectangle_patterns(battle, actor, [(2, 2)])
                if len(cells) == 4]

    def cells(self, battle: Battle, actor: Unit,
              payload: dict[str, Any]) -> list[Position]:
        return (battle.payload_positions(payload, "declared_venom_cells")
                or match_payload_pattern(payload, self.patterns(battle, actor)))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and (payload.get("cells") or payload.get("x") is not None):
            if not self.cells(battle, actor, payload):
                return False, "请选择范内完整合法的2×2毒液区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return list(battle.effect_units_at_cells(self.cells(battle, actor, payload)))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_venom_cells": positions_to_dict(self.cells(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        if not cells:
            return -1000.0
        value = 0.0
        for target in battle.effect_units_at_cells(cells):
            if not present(target) or target.skill_non_damage_effects_blocked():
                continue
            if target.player_id != actor.player_id:
                if target.magic_immunity or not battle.unit_can_be_selected(target, actor=actor)[0]:
                    continue
                if target.total_shields():
                    value += 12.0
                else:
                    direct = battle.damage_rule.calculate_damage(
                        actor.stat("attack"), target.stat("defense"))
                    # This setup action leaves the ordinary attack available.
                    # Give it ordering priority only against a surviving foe.
                    value += (600.0 if target.current_hp > direct else 8.0)
                    value += min(3, snake_counters(target)) * 4.0
            else:
                value -= 10.0 if target is actor else 24.0
        return value - 8.0 if value > 8.0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.cells(battle, actor, payload)
        if not cells:
            raise ActionError("毒液区域已失效。")
        for target in battle.effect_units_at_cells(cells):
            if not present(target):
                continue
            target = battle.effect_recipient(target)
            ctx = battle.validate_target(
                actor, target, action_name=self.name, is_skill=True,
                is_hostile=target.player_id != actor.player_id,
                tags={"skill", self.code, "snake_counter"})
            if ctx.cancelled:
                battle.log_public_event(ctx.reason, source=actor, target=target)
                continue
            target.add_status(SnakeCounterStatus(), source=actor)
            battle.log_public_event(f"{target.name} 获得1个毒蛇计数点。", source=actor, target=target)


class CounterFangCancelledAction(StatusEffect):
    def __init__(self, declaration_id: str) -> None:
        super().__init__("反击毒牙取消本次攻技", "本次已声明的普攻或主动技能无效。")
        self.declaration_id = declaration_id
        self.expires_after_declaration_id = declaration_id

    def declared_action_failure_reason(self, battle: Battle, queued_action: Any) -> str | None:
        if (queued_action.action_type in {"attack", "skill"}
                and queued_action.payload.get("declaration_id") == self.declaration_id):
            return "反击的毒牙"
        return None


class CounterFang(Skill):
    ai_reaction_score_phase = "after_hidden_source"
    ai_reaction_simulation_bonus = 12.0

    def __init__(self) -> None:
        super().__init__("counter_fang", "反击的毒牙",
                         "每两本人轮一次；随时取消敌方一次普攻或主动技能，并给来源单位放毒蛇点。",
                         cooldown_turns=2, timing="instant", target_mode="enemy")

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: Any) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        source = battle.units.get(queued_action.actor_id)
        if (queued_action.source_player_id == actor.player_id
                or queued_action.action_type not in {"attack", "skill"}
                or not present(source)):
            return False, "反击的毒牙只能取消敌方已声明的普攻或主动技能。"
        if not battle.unit_target_in_range_and_line(actor, source, actor.targeting_range()):
            return False, "敌方行动来源不在9×9技能范围内。"
        return True, ""

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: Any) -> dict[str, Any]:
        source = battle.units.get(queued_action.actor_id)
        return {"cells": positions_to_dict(battle.unit_cells(source)) if source else [],
                "target_unit_ids": [source.unit_id] if source else [],
                "secondary_cells": [], "requires_target": False}

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: Any, option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id,
                 "action_code": self.code}]

    def ai_lightweight_reaction_candidates(
            self, battle: Battle, actor: Unit,
            queued_action: Any) -> list[tuple[float, dict[str, Any]]]:
        if not self.can_react_to(battle, actor, queued_action)[0]:
            return []
        affected = [unit for unit in battle.player_units(actor.player_id)
                    if present(unit) and (unit.unit_id in queued_action.target_unit_ids
                                          or set(battle.unit_cells(unit)).intersection(
                                              queued_action.target_cells))]
        if not affected:
            return []
        source = battle.units.get(queued_action.actor_id)
        power = float(queued_action.payload.get("declared_source_attack")
                      or (source.stat("attack") if source is not None else 0))
        lethal = (queued_action.action_type == "attack"
                  and any(battle.damage_rule.calculate_damage(power, unit.stat("defense"))
                          >= unit.current_hp for unit in affected))
        score = 210.0 if lethal else 75.0 if queued_action.action_type == "skill" else 55.0
        return [(score, self.ai_reaction_payloads(battle, actor, queued_action, {})[0])]

    def ai_reaction_score(self, context: AIReactionScoreContext) -> float:
        return context.simulated_reaction(self, 12.0)

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: Any) -> None:
        source = battle.units.get(queued_action.actor_id)
        declaration_id = str(queued_action.payload.get("declaration_id") or "")
        if source is not None and declaration_id:
            source.add_status(CounterFangCancelledAction(declaration_id), source=actor)
        battle.log_public_event(f"{actor.name} 用反击的毒牙取消{queued_action.display_name}。",
                                source=actor, target=source)
        if not present(source):
            return
        ctx = battle.validate_target(
            actor, source, action_name=self.name, is_skill=True,
            is_hostile=True, tags={"skill", self.code, "snake_counter"})
        if ctx.cancelled:
            battle.log_public_event(ctx.reason, source=actor, target=source)
            return
        source.add_status(SnakeCounterStatus(), source=actor)
        battle.log_public_event(f"{source.name} 被反击的毒牙放置1个毒蛇计数点。",
                                source=actor, target=source)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("反击的毒牙只能在敌方攻技的连锁窗口使用。")


class RattlesnakeManaTrade(Trait):
    requires_initial_turn_choice = True
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("蛇点换魔", "每己方英雄轮开始时可消耗本人一个毒蛇计数点回复1魔。")

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        owner = self.owner
        if (not present(owner) or active_unit.player_id != owner.player_id
                or not snake_counters(owner) or owner.current_mana >= owner.max_mana()
                or getattr(owner, "_snake_trade_prompt_turn", None) == battle.turn_number):
            return
        owner._snake_trade_prompt_turn = battle.turn_number
        choice = battle.optional_position_choice(
            owner, ["use"], action_name="消耗一个毒蛇计数点回复1魔？",
            kind="optional_skill_use",
            choice_context={"snake_trade": True, "source_unit_id": owner.unit_id})
        if choice != "use":
            return
        point = next((status for status in owner.statuses
                      if status.name == "毒蛇计数点"), None)
        if point is None:
            return
        owner.remove_status(point, battle)
        gained = owner.gain_mana(1)
        battle.log_public_event(f"{owner.name} 消耗1个毒蛇计数点，魔+{gained:g}。",
                                source=owner, target=owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (actor is not self.owner or choice != "use"
                or not (prompt.get("choice_context") or {}).get("snake_trade")):
            return None
        return 24.0 if actor.current_mana < actor.max_mana() and snake_counters(actor) > 0 else -1000.0


class RattlesnakeSkillReach(Trait):
    def __init__(self) -> None:
        super().__init__("九宫技能射程", "所有技能均在本人9×9射程内施放；基础范4正好覆盖。")


__all__ = ["RattlesnakeSpray", "CounterFang", "RattlesnakeManaTrade",
           "RattlesnakeSkillReach", "SnakeAttackCadence"]
