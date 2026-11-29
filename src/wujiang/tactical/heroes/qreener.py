"""R098 Qreener: two-step flash assault and probabilistic attack/escape traits."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, ActionMiss, Battle, DamageContext, Position, QueuedAction, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.ai_candidate_plan import SkillCandidatePlan, TargetDestinationCandidates
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext, HeroAIPolicy
from wujiang.tactical.heroes.common import payload_position, payload_target_unit, positions_to_dict
from wujiang.tactical.prediction import direct_scoring


def _assault_attack(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    """One ordinary attack segment, with its own preceding chain window."""
    target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
    original = battle.payload_positions(queued.payload, "flash_target_cells")
    if (target is None or not target.alive or target.banished or actor.cannot_attack
            or not set(original).intersection(battle.unit_cells(target))
            or not battle.attack_target_allowed(actor, target, payload=queued.payload)[0]):
        battle.log_public_event(f"{actor.name} 的闪烁突袭普攻目标已离开原格，本段落空。", source=actor)
        actor.notify_basic_attack_finished(battle, queued.payload, [], missed=True)
        return
    combo = next((trait for trait in actor.traits if isinstance(trait, QreenerComboTrait)), None)
    if combo is not None and combo.empowered_next:
        queued.payload["qreener_empowered"] = True
    ctx = battle.resolve_attack_damage(actor, target, action_name="闪烁突袭普攻",
                                       tags={"attack", "flash_assault"}, payload=queued.payload)
    actor.notify_basic_attack_finished(battle, queued.payload,
                                       [ctx] if ctx is not None else [], missed=ctx is None)


class FlashAssaultSkill(TargetDestinationCandidates, Skill):
    is_displacement_skill = True
    resolves_from_current_position = True
    requires_direct_unit_target_line = False
    target_unit_is_anchor = True
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    ai_candidate_plan = SkillCandidatePlan(prefilter_limit=20, prefilter_positive=True)

    def __init__(self) -> None:
        super().__init__("flash_assault", "闪烁突袭",
                         "每个全局武将回合最多两次，可在己敌回合使用；选11×11内单位及其相邻落格瞬移，敌方锚点再受两次独立普通攻击。",
                         max_uses_per_turn=2, target_mode="unit", timing="instant")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        if actor.position is None or actor.cannot_move:
            return []
        return [unit for unit in battle.all_units()
                if unit.alive and not unit.banished and unit.position is not None
                and battle.distance_between_units(actor, unit) <= 5
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and self.legal_destinations(battle, actor, unit)]

    def legal_destinations(self, battle: Battle, actor: Unit, target: Unit) -> list[Position]:
        if actor.position is None or actor.cannot_move:
            return []
        cells = {cell for body_cell in battle.unit_cells(target)
                 for cell in battle.neighbors(body_cell)}
        return [cell for cell in sorted(cells, key=lambda item: (item.y, item.x))
                if cell != actor.position
                and battle.can_place_unit(actor, cell, ignore=actor, mover=actor)]

    def selection(self, battle: Battle, actor: Unit,
                  payload: dict[str, Any]) -> tuple[Unit, Position]:
        target = payload_target_unit(battle, payload)
        if target not in self.targets(battle, actor):
            raise ActionError("闪烁突袭目标须在周围11×11内并有合法相邻落格。")
        destination = payload_position(payload)
        if destination not in self.legal_destinations(battle, actor, target):
            raise ActionError("请选择目标相邻的完整合法落格。")
        return target, destination

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "周围没有可供闪烁突袭的单位与落格。"
        if payload and any(key in payload for key in ("target_unit_id", "x", "y", "cells")):
            try:
                self.selection(battle, actor, payload)
            except (ActionError, ValueError, TypeError, KeyError) as exc:
                return False, str(exc)
        return True, ""

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        self.selection(battle, actor, payload or {})
        super().prepay_resources(battle, actor, payload)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        target, destination = self.selection(battle, actor, payload)
        return {"flash_destination": destination.to_dict(),
                "flash_target_id": target.unit_id,
                "flash_target_cells": positions_to_dict(battle.unit_cells(target))}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("flash_target_id") or payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return battle.payload_positions(payload, "flash_target_cells") or [
            cell for target in self.get_target_units_for_payload(battle, actor, payload)
            for cell in battle.unit_cells(target)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("flash_target_id") or payload.get("target_unit_id") or ""))
        destination = payload_position(payload.get("flash_destination") or payload)
        declared_cells = battle.payload_positions(payload, "flash_target_cells")
        if (target is None or not target.alive or target.banished
                or not set(declared_cells).intersection(battle.unit_cells(target))
                or destination not in self.legal_destinations(battle, actor, target)):
            raise ActionMiss("闪烁突袭的目标或落格已失效。")
        battle.move_unit(actor, destination, via_skill=True, allow_anywhere=True,
                         max_distance=max(battle.width, battle.height), tags={self.code})
        battle.log_public_event(f"{actor.name} 闪烁到 {target.name} 周围。", source=actor, target=target)
        if target.player_id == actor.player_id:
            return
        for segment in range(2):
            queued = battle.build_skill_effect_action(
                actor=actor, display_name=f"闪烁突袭普攻{segment + 1}",
                effect_code=f"flash_assault_attack_{segment + 1}",
                payload={"type": "attack", "unit_id": actor.unit_id,
                         "target_unit_id": target.unit_id,
                         "flash_target_cells": positions_to_dict(battle.unit_cells(target)),
                         "flash_assault_segment": segment + 1,
                         "movement_followup_attack": True, "attack_cost": 0},
                 target_units=[target], target_cells=battle.unit_cells(target),
                 include_cell_units=False, effect_resolver=_assault_attack,
                segment_index=segment, segment_count=2,
            )
            queued.action_type = "attack"
            battle.queue_followup_action(queued)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        destinations = {target.unit_id: positions_to_dict(self.legal_destinations(battle, actor, target))
                        for target in targets}
        return {"cells": positions_to_dict([cell for target in targets for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "destinations_by_target": destinations,
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "x": cell.x, "y": cell.y}
                for target in self.targets(battle, actor)
                for cell in self.legal_destinations(battle, actor, target)]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target, destination = self.selection(battle, actor, payload)
        except (ActionError, ValueError, TypeError, KeyError):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished and unit.position is not None]
        danger = sum(max(0.0, enemy.stat("attack") - actor.stat("defense") + 1.0) * 8.0
                     for enemy in enemies if battle.unit_distance_to_cell(enemy, destination)
                     <= enemy.targeting_range() + enemy.normal_move_distance())
        if target.player_id != actor.player_id:
            if target.physical_immunity:
                return -22.0 - danger
            shields = min(2, target.total_shields())
            stopped = min(2, shields + max(0, target.dodge_charges))
            per_hit = battle.damage_rule.calculate_damage(actor.stat("attack"),
                                                          target.stat("defense"))
            damage = min(target.current_hp, per_hit * max(0, 2 - stopped))
            kill_bonus = 90.0 if damage > 0 and damage >= target.current_hp else 0.0
            return damage * 150.0 + kill_bonus + shields * 22.0 + (18.0 if damage > 0 else 0.0) - 22.0 - danger
        if actor.position is None:
            return -1000.0
        old_danger = sum(max(0.0, enemy.stat("attack") - actor.stat("defense") + 1.0) * 8.0
                         for enemy in enemies if battle.unit_distance_to_cell(enemy, actor.position)
                         <= enemy.targeting_range() + enemy.normal_move_distance())
        return old_danger - danger - 12.0

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class QreenerComboTrait(Trait):
    def __init__(self) -> None:
        super().__init__("追击连击", "每次普攻后1/3概率本轮额外一次普攻，下一次普攻攻+1且半破魔。")
        self.extra_attacks_this_turn = 0
        self.empowered_next = False

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + self.extra_attacks_this_turn

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if actor is self.owner and self.empowered_next:
            return {"qreener_empowered": True, "half_ignore_shield": True,
                    "declared_source_attack": actor.stat("attack") + 1}
        return {}

    def on_targeted(self, battle: Battle, ctx: Any) -> None:
        if ctx.actor is self.owner and not ctx.is_skill and self._empowered(battle):
            ctx.half_ignore_shield = True

    def _empowered(self, battle: Battle) -> bool:
        action = battle.resolving_action
        return bool(action is not None and action.payload.get("qreener_empowered"))

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and not ctx.is_skill and self._empowered(battle):
            ctx.attack_power += 1
            ctx.half_ignore_shield = True

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner:
            return
        if payload.get("qreener_empowered"):
            self.empowered_next = False
        if payload.get("basic_attack_cancelled"):
            return
        if getattr(battle, "_ai_probe_active", False) or direct_scoring():
            # Direct AI scores the 1/3 continuation in QreenerAIPolicy; probes
            # must never draw or grant a live attack from a future coin.
            return
        if battle.roll_chance(1 / 3, action_name="Qreener连击判定",
                              beneficiary_player_id=actor.player_id):
            self.extra_attacks_this_turn += 1
            self.empowered_next = True
            battle.log_public_event(f"{actor.name} 连击成功：本轮额外一击，下次普攻攻+1且半破魔。",
                                    source=actor)

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        self.extra_attacks_this_turn = 0


class QreenerAIPolicy(HeroAIPolicy):
    def attack_followup_bonus(self, battle: Battle, actor: Unit, target: Unit,
                              payload: dict[str, Any], expected_damage: float) -> float:
        if expected_damage <= 0 or payload.get("basic_attack_cancelled"):
            return 0.0
        return 18.0  # One-in-three extra attack plus next-hit power and half pierce.


class QreenerDamageEscapeTrait(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True
    _prompt = "Qreener伤害闪离：选择两格落点"

    def __init__(self) -> None:
        super().__init__("伤害闪离", "每次可能损血时1/3概率使本次伤害无效，并移动恰两格。")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None or actor.cannot_move:
            return []
        return [cell for cell in battle.reachable_positions(actor, max_distance=2,
                                                             exact_distance=2)
                if cell != actor.position]

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        actor = self.owner
        if actor is None or ctx.target is not actor or ctx.raw_damage is None or ctx.raw_damage <= 0:
            return
        cells = self.destinations(battle, actor)
        if not cells:
            return
        if direct_scoring():
            ctx.complete_block_chance = 1.0 - (1.0 - ctx.complete_block_chance) * (2 / 3)
            ctx.complete_block_label = "Qreener伤害闪离"
            return
        if not battle.roll_chance(1 / 3, action_name=self.name,
                                  beneficiary_player_id=actor.player_id):
            return
        options = [f"{cell.x},{cell.y}" for cell in cells]
        choice = battle.optional_position_choice(
            actor, options, action_name=self._prompt, kind="required_placement",
            choice_context={"placement_cells": positions_to_dict(cells)},
        )
        if choice not in options:
            return
        destination = cells[options.index(choice)]
        if destination not in self.destinations(battle, actor):
            return
        battle.move_unit(actor, destination, via_skill=True, max_distance=2,
                         tags={"qreener_damage_escape"})
        ctx.raw_damage = 0.0
        ctx.modifier_receipts.add("qreener_damage_escape")
        battle.log_public_event(f"{actor.name} 闪离两格并使本次伤害无效。", source=actor, target=actor)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if actor is not self.owner or prompt.get("action_name") != self._prompt:
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return -1000.0
        destination = Position(x, y)
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        if not enemies:
            return 0.0
        return min(battle.unit_distance_to_cell(unit, destination) for unit in enemies) * 10.0
