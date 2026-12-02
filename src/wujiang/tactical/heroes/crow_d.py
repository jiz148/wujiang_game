"""R074 Crow's one-recipient action cut and whole-move interruption."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, HeroUnit, QueuedAction, Skill, StatusEffect,
    TargetContext, Unit, battle_state_rollback,
)


class CrowCutTargetStatus(StatusEffect):
    expire_after_followup_tree = True

    def __init__(self, declaration_id: str, source_id: str) -> None:
        super().__init__("切：本次无效", "本次敌方动作对该单位的伤害及其他效果无效。")
        self.declaration_id = declaration_id
        self.source_id = source_id

    def blocks_declared_action_effect(self, battle: Battle, queued: QueuedAction) -> bool:
        return (queued.actor_id == self.source_id
                and queued.payload.get("declaration_id") == self.declaration_id)

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        action = battle.resolving_action
        if (ctx.target is self.owner and action is not None
                and self.blocks_declared_action_effect(battle, action)):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 被【切】保护，本次效果无效。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        action = battle.resolving_action
        if (ctx.target is self.owner and action is not None
                and self.blocks_declared_action_effect(battle, action)):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 被【切】保护，本次伤害无效。"

    def on_before_heal(self, battle: Battle, ctx: HealContext) -> None:
        action = battle.resolving_action
        if (ctx.target is self.owner and action is not None
                and self.blocks_declared_action_effect(battle, action)):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 被【切】保护，本次回复无效。"

    def on_before_move(self, battle: Battle, ctx: Any) -> None:
        action = battle.resolving_action
        if (ctx.unit is self.owner and action is not None
                and self.blocks_declared_action_effect(battle, action)):
            ctx.cancelled = True
            ctx.reason = f"{ctx.unit.name} 被【切】保护，本次位移无效。"

class CrowCutMoveStatus(StatusEffect):
    expire_with_chain = True

    def __init__(self, declaration_id: str) -> None:
        super().__init__("切：移动无效", "本次已声明普通移动被取消。")
        self.declaration_id = declaration_id

    def on_before_normal_move(self, battle: Battle, ctx: Any) -> None:
        action = battle.resolving_action
        if (ctx.unit is self.owner and action is not None and action.action_type == "move"
                and action.payload.get("declaration_id") == self.declaration_id):
            ctx.cancelled = True
            ctx.reason = f"{ctx.unit.name} 的本次移动被【切】取消，留在原格。"


class CrowCutPassiveStatus(StatusEffect):
    expire_with_chain = True

    def __init__(self, declaration_id: str, skill_code: str) -> None:
        super().__init__("切：被动无效", "本次已声明的敌方被动技能整次无效。")
        self.declaration_id = declaration_id
        self.skill_code = skill_code

    def blocks_reaction_resolution(self, battle: Battle, queued_action: QueuedAction) -> bool:
        return (queued_action.action_type == "reaction_skill"
                and queued_action.payload.get("action_code") == self.skill_code
                and queued_action.payload.get("source_payload", {}).get("declaration_id") == self.declaration_id)


class CrowCutSkill(Skill):
    reacts_to_enemy_move = True
    reacts_to_enemy_passive_reaction = True
    ai_reaction_score_phase = "after_hidden_source"

    def __init__(self) -> None:
        super().__init__("crow_cut", "切",
                         "随时使用，3本人轮一次：令敌方一次已声明被动技能整次无效；或选敌方一次攻击/技能的一个受影响友军，使该动作对其无效；或取消敌方一次移动。",
                         cooldown_turns=3, timing="instant", target_mode="ally")

    @staticmethod
    def passive_reactions(battle: Battle, actor: Unit) -> list[QueuedAction]:
        window = battle.pending_chain
        if window is None or not window.passive_counter_phase:
            return []
        already_cut = {(reaction.payload.get("target_unit_id"), reaction.payload.get("crow_cut_passive_code"))
                       for reaction in window.chosen_reactions
                       if reaction.action_type == "reaction_skill"
                       and reaction.payload.get("action_code") == "crow_cut"}
        return [reaction for reaction in window.chosen_reactions
                if reaction.action_type == "reaction_skill" and reaction.source_player_id != actor.player_id
                and (reaction.actor_id, reaction.payload.get("action_code")) not in already_cut
                and (reactor := battle.units.get(reaction.actor_id)) is not None
                and (skill := reactor.skill_map().get(str(reaction.payload.get("action_code") or ""))) is not None
                and skill.timing == "passive" and reactor.alive and not reactor.banished]

    @staticmethod
    def in_passive_phase(battle: Battle) -> bool:
        return bool(battle.pending_chain is not None and battle.pending_chain.passive_counter_phase)

    @staticmethod
    def protected_allies(battle: Battle, actor: Unit, queued: QueuedAction) -> list[Unit]:
        return [battle.units[unit_id] for unit_id in dict.fromkeys(queued.reaction_target_unit_ids)
                if unit_id in battle.units and battle.units[unit_id].player_id == actor.player_id
                and battle.units[unit_id].alive and not battle.units[unit_id].banished]

    def can_react_to(self, battle: Battle, actor: Unit, queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if self.in_passive_phase(battle):
            if not self.passive_reactions(battle, actor):
                return False, "没有可切断的敌方被动技能。"
            return True, ""
        if queued_action.source_player_id == actor.player_id:
            return False, "只能切断敌方动作。"
        if queued_action.action_type == "move":
            return True, ""
        if queued_action.action_type not in {"attack", "skill"}:
            return False, "只能切断攻击、技能或移动。"
        if not self.protected_allies(battle, actor, queued_action):
            return False, "该动作未影响己方单位。"
        return True, ""

    def can_react_with_payload(self, battle: Battle, actor: Unit, queued_action: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok or queued_action.action_type == "move":
            return ok, reason
        if self.in_passive_phase(battle):
            passive_ids = {reaction.actor_id for reaction in self.passive_reactions(battle, actor)}
            if str((payload or {}).get("target_unit_id") or "") not in passive_ids:
                return False, "请选择本次连锁中已声明被动技能的敌方单位。"
            return True, ""
        target_id = str((payload or {}).get("target_unit_id") or "")
        if not target_id and len(self.protected_allies(battle, actor, queued_action)) == 1:
            return True, ""
        if target_id not in {unit.unit_id for unit in self.protected_allies(battle, actor, queued_action)}:
            return False, "请选择本次动作实际影响的一个己方单位。"
        return True, ""

    def reaction_preview(self, battle: Battle, actor: Unit, queued_action: QueuedAction) -> dict[str, Any]:
        if self.in_passive_phase(battle):
            targets = [battle.units[reaction.actor_id] for reaction in self.passive_reactions(battle, actor)]
            return {"cells": [cell.to_dict() for unit in targets for cell in battle.unit_cells(unit)],
                    "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [],
                    "requires_target": True}
        allies = [] if queued_action.action_type == "move" else self.protected_allies(battle, actor, queued_action)
        return {"cells": [cell.to_dict() for unit in allies for cell in battle.unit_cells(unit)],
                "target_unit_ids": [unit.unit_id for unit in allies], "secondary_cells": [],
                "requires_target": bool(allies)}

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any], queued_action: QueuedAction) -> None:
        declaration_id = str(queued_action.payload.get("declaration_id") or "")
        if payload.get("crow_cut_passive_code"):
            target = battle.units.get(str(payload["target_unit_id"]))
            if target is not None and target.alive:
                target.add_status(CrowCutPassiveStatus(
                    declaration_id, str(payload["crow_cut_passive_code"])), source=actor)
                battle.log_public_event(f"{actor.name} 用【切】无效化 {target.name} 的本次被动技能。",
                                        source=actor, target=target)
            return
        if queued_action.action_type == "move":
            mover = battle.units.get(queued_action.actor_id)
            if mover is not None and mover.alive:
                mover.add_status(CrowCutMoveStatus(declaration_id), source=actor)
                battle.log_public_event(f"{actor.name} 用【切】截停 {mover.name} 的本次移动。", source=actor, target=mover)
            return
        allies = self.protected_allies(battle, actor, queued_action)
        target_id = str(payload.get("target_unit_id") or (allies[0].unit_id if len(allies) == 1 else ""))
        target = next((unit for unit in allies if unit.unit_id == target_id), None)
        if target is None:
            battle.log_public_event(f"{actor.name} 的【切】因目标已离场而落空。", source=actor)
            return
        target.add_status(CrowCutTargetStatus(declaration_id, queued_action.actor_id), source=actor)
        battle.log_public_event(f"{actor.name} 用【切】保护 {target.name}，本次敌方动作只对其无效。",
                                source=actor, target=target)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("切只能在敌方动作的连锁窗口使用。")

    def queued_reaction_payload_metadata(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any]) -> dict[str, Any]:
        if not self.in_passive_phase(battle):
            return {"crow_cut_passive_code": ""}
        target_id = str(payload.get("target_unit_id") or "")
        reaction = next((item for item in self.passive_reactions(battle, actor)
                         if item.actor_id == target_id), None)
        return {"crow_cut_passive_code": reaction.payload["action_code"]} if reaction is not None else {}

    def ai_reaction_payloads(self, battle: Battle, actor: Unit, queued_action: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        if self.in_passive_phase(battle):
            return [{"type": "chain_react", "unit_id": actor.unit_id,
                     "action_code": self.code, "target_unit_id": reaction.actor_id}
                    for reaction in self.passive_reactions(battle, actor)]
        if queued_action.action_type == "move":
            return [{"type": "chain_react", "unit_id": actor.unit_id, "action_code": self.code}]
        return [{"type": "chain_react", "unit_id": actor.unit_id, "action_code": self.code,
                 "target_unit_id": unit.unit_id}
                for unit in self.protected_allies(battle, actor, queued_action)]

    def ai_lightweight_reaction_candidates(
        self, battle: Battle, actor: Unit, queued_action: QueuedAction,
    ) -> list[tuple[float, dict[str, Any]]]:
        payloads = self.ai_reaction_payloads(battle, actor, queued_action, {})
        if self.in_passive_phase(battle):
            return [(160.0, payload) for payload in payloads]
        if queued_action.action_type == "move":
            mover = battle.units.get(queued_action.actor_id)
            if mover is None or mover.position is None:
                return []
            from wujiang.tactical.engine.core import Position
            destination = Position(int(queued_action.payload["x"]), int(queued_action.payload["y"]))
            allies = [unit for unit in battle.player_units(actor.player_id)
                      if unit.alive and unit.position is not None]
            before = min((battle.distance_between_units(mover, unit) for unit in allies), default=99)
            after = min((destination.distance_to(unit.position) for unit in allies), default=99)
            threat = 85.0 if after <= 1 and after < before else 0.0
            return [(threat, payloads[0])] if threat else []
        source = battle.units.get(queued_action.actor_id)
        if source is None:
            return []
        ranked = []
        for payload in payloads:
            target = battle.units.get(payload["target_unit_id"])
            if target is None:
                continue
            power = float(queued_action.payload.get("declared_source_attack") or source.stat("attack"))
            damage = battle.damage_rule.calculate_damage(power, target.stat("defense"))
            if target.total_shields() and not (queued_action.payload.get("ignore_shield")
                                               or queued_action.payload.get("half_ignore_shield")):
                damage = 0
            if queued_action.action_type == "skill" and damage > 0 and not battle.queued_action_would_damage_unit(
                    queued_action, target):
                damage = 0
            score = (260.0 if target is actor and self.would_kill_actor(battle, actor, queued_action)
                     else 70.0 if damage >= target.current_hp and damage > 0
                     else 45.0 if damage > 0 else 0.0)
            if score:
                ranked.append((score, payload))
        return ranked

    def ai_reaction_score(self, context: Any) -> float:
        queued = context.queued_action
        if self.in_passive_phase(context.battle):
            return 160.0
        if queued.action_type == "move":
            mover = context.battle.units.get(queued.actor_id)
            if mover is None or mover.position is None:
                return -1000.0
            destination = context.battle.payload_positions(queued.payload, "path")
            endpoint = destination[-1] if destination else None
            if endpoint is None:
                from wujiang.tactical.engine.core import Position
                endpoint = Position(int(queued.payload["x"]), int(queued.payload["y"]))
            allies = [unit for unit in context.battle.player_units(context.actor.player_id)
                      if unit.alive and unit.position is not None]
            before = min((context.battle.distance_between_units(mover, unit) for unit in allies), default=99)
            after = min((endpoint.distance_to(unit.position) for unit in allies), default=99)
            return 85.0 if after <= 1 and after < before else -1000.0
        target = context.battle.units.get(str(context.payload.get("target_unit_id") or ""))
        if target is None:
            return -1000.0
        if target is context.actor and self.would_kill_actor(context.battle, target, queued):
            return 260.0
        loss = context.remaining_loss(target)
        return min(85.0, loss * 0.35) if loss > 0 else -1000.0

    @staticmethod
    def would_kill_actor(battle: Battle, actor: Unit, queued_action: QueuedAction) -> bool:
        if queued_action.action_type not in {"attack", "skill"} or actor.unit_id not in queued_action.reaction_target_unit_ids:
            return False
        with battle_state_rollback(battle), battle.suppress_logs():
            try:
                for reaction in reversed(battle.pending_chain.chosen_reactions if battle.pending_chain else []):
                    battle.resolve_queued_action(deepcopy(reaction))
                battle.resolve_queued_action(deepcopy(queued_action))
            except (ActionError, KeyError, TypeError, ValueError):
                return False
            return not actor.alive or actor.unit_id not in battle.units
