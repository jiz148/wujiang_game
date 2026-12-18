"""R189 Quick Strawman: sacrificed range, delayed turn stop, and corn control."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.ai_candidate_plan import SkillCandidatePlan
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import (
    FlagStatus, SelfBuffSkill, StatModifierStatus, match_payload_pattern, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.area_helpers import area_patterns_preview, combined_remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect
from wujiang.tactical.prediction import direct_scoring


class AutumnHarvestStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("丰收之秋", attack_delta=1, speed_delta=1,
                         description="攻+1、速+1、范-2，范最低1；永久。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name == "attack_range":
            return max(1.0, value - 2.0)
        return super().modify_stat(stat_name, value)


class AutumnHarvestSkill(SelfBuffSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("harvest_autumn", "丰收之秋",
                         "本场一次，永久攻+1、速+1、范-2，最低范1。", max_uses_per_battle=1)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.has_status("丰收之秋"):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None
                   and battle.unit_can_be_selected(unit, actor=actor)[0]]
        if not enemies:
            return -1000.0
        distances = [battle.distance_between_units(actor, enemy) for enemy in enemies]
        nearest = min(distances)
        if nearest > actor.stat("speed") + 1:
            return -10.0
        current_range = actor.targeting_range()
        harvest_range = max(1, current_range - 2)
        if (actor.cannot_move or actor.cannot_normal_move) and nearest > harvest_range:
            return -10.0
        attack_window = any(distance <= harvest_range and enemy.stat("defense") < actor.stat("attack") + 1
                            for distance, enemy in zip(distances, enemies))
        return (24.0 if attack_window else 12.0) + max(0.0, 3.0 - nearest) * 6.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        actor, battle = context.actor, context.battle
        value = self.ai_payload_value(battle, actor, context.payload)
        if value <= 0 or actor.attacks_used >= actor.attack_actions_per_turn():
            return value
        before = context.best_attack_score()
        with context.probe_rollback():
            self.apply_to_self(battle, actor)
            actor.performed_active_skill = True
            after = context.best_attack_score()
        if after > before + 1.0:
            return max(value, after + 1.0)
        if before > after + 1.0:
            return -10.0
        return value

    def apply_to_self(self, battle: Battle, actor: Unit) -> None:
        actor.add_status(AutumnHarvestStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 发动【丰收之秋】，永久攻速+1、范-2。", source=actor)


class CornBombLock(FlagStatus):
    def __init__(self, turns: int) -> None:
        super().__init__("玉米炸弹禁移", "cannot_normal_move", duration=turns,
                         tick_scope="owner_turn_end", description=f"{turns}个本人进攻轮不能普通移动。")


class CornBombSkill(Skill):
    ai_candidate_plan = SkillCandidatePlan(prefilter_limit=24, prefilter_positive=True, score_shortlist=True)
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("corn_bomb", "玉米炸弹",
                         "每3本人轮一次；范内选择2×2，无伤破魔；命中者不能普通移动公开d6×2个本人轮。",
                         cooldown_turns=3, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return combined_remote_rectangle_patterns(battle, actor, [(2, 2)])

    def cells(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return (battle.payload_positions(payload, "declared_corn_cells")
                or match_payload_pattern(payload, self.patterns(battle, actor)))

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
        return {"declared_corn_cells": positions_to_dict(self.cells(battle, actor, payload))}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    @staticmethod
    def _ai_effective_target(battle: Battle, actor: Unit, target: Unit) -> bool:
        return bool(target.alive and not target.magic_immunity
                    and not target.direct_effects_blocked()
                    and not target.skill_non_damage_effects_blocked()
                    and not (target.cannot_move or target.cannot_normal_move)
                    and (target.player_id == actor.player_id
                         or battle.unit_can_be_selected(target, actor=actor)[0]))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = 0.0
        for target in battle.effect_units_at_cells(cells):
            if not self._ai_effective_target(battle, actor, target):
                continue
            gain = 22.0 + min(6.0, target.stat("speed")) * 4.0
            value += gain if target.player_id != actor.player_id else -1.4 * gain
        return value - 12.0 if value > 0 else -1000.0

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        try:
            cells = self.cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return False
        return any(target.player_id != actor.player_id
                   and self._ai_effective_target(battle, actor, target)
                   for target in battle.effect_units_at_cells(cells))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.cells(battle, actor, payload)
        targets = battle.effect_units_at_cells(cells)
        if battle.is_declared_resolution(actor, payload, {"skill"}):
            declared = set(battle.resolving_action.target_unit_ids)
            targets = [target for target in targets if target.unit_id in declared]
        sides = 6
        if direct_scoring():
            # Every face applies the same lock. E[2 × dN] = N + 1.
            turns = sides + 1
        else:
            roll = battle.roll_die(sides, action_name="玉米炸弹六面骰", beneficiary_player_id=actor.player_id)
            turns = roll * 2
            battle.log_public_event(f"{actor.name} 的【玉米炸弹】公开掷得{roll}，禁移持续{turns}轮。", source=actor)
        for target in targets:
            if target.skill_non_damage_effects_blocked():
                continue
            applied = apply_piercing_status_effect(
                battle, actor, target, action_name=self.name, status=CornBombLock(turns),
                is_skill=True, tags={self.code}, consume_shield=True,
            )
            if applied:
                battle.record_skill_effect(target)


class QuickStrawmanTurnTrait(Trait):
    def __init__(self) -> None:
        super().__init__("受伤止轮", "本体受到实际生命伤害后，本次连锁树完成时结束当前行动武将的回合。")

    def on_battle_damage(self, battle: Battle, ctx: DamageContext) -> None:
        self._request_turn_end(battle, ctx)

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if not ctx.target.alive:
            self._request_turn_end(battle, ctx)

    def _request_turn_end(self, battle: Battle, ctx: DamageContext) -> None:
        receipt = "quick_strawman_turn_stop"
        if (ctx.target is self.owner and ctx.actual_damage > 0
                and receipt not in ctx.modifier_receipts
                and getattr(battle, "_resolving_turn_end_player_id", None) is None):
            ctx.modifier_receipts.add(receipt)
            battle.request_turn_end_after_resolution()
            battle.log_public_event("速攻稻草人受伤，当前回合将在本次连锁结算后结束。", target=self.owner)


class QuickStrawmanManaTrait(Trait):
    def __init__(self) -> None:
        super().__init__("实伤回魔", "本体每次真正造成生命伤害后魔+1。")

    def on_battle_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and ctx.actual_damage > 0:
            gained = self.owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"速攻稻草人造成伤害，魔+{gained:g}。", source=self.owner)
