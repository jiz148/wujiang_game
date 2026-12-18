"""R145 Raider: two-cell claw strike and a victim-declared future-mana wager."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Unit,
)
from wujiang.tactical.heroes.ai_candidate_plan import DAMAGE_DEDUPED_RANKED_CANDIDATES
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import StealthSkill, pattern_signature, positions_to_dict
from wujiang.tactical.heroes.mechanics.area_helpers import area_patterns_preview, resolve_area_damage
from wujiang.tactical.heroes.mechanics.declared_area import DeclaredAreaSkillMixin
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


class RaiderStealthSkill(StealthSkill):
    ai_can_hide_before_passing = StealthSkill.next_enemy_basic_attack_is_lethal


class RaiderTargetSkill(Skill):
    ai_payload_value_owned = True

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, f"{self.name}范内没有合法敌人。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                unit.unit_id for unit in targets}:
            return False, f"{self.name}目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class RaiderDustClawSkill(DeclaredAreaSkillMixin, Skill):
    ai_candidate_plan = DAMAGE_DEDUPED_RANKED_CANDIDATES
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("raider_dust_claw", "尘埃之爪",
                         "每本人轮一次；选择至少一格在范内的连续直线两格，按当前攻造成技能伤害。出界部分忽略。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        patterns: dict[tuple[tuple[int, int], ...], list[Position]] = {}
        for start in battle.cells_within_distance(actor, actor.targeting_range()):
            for dx, dy in ALL_DIRECTIONS:
                end = start.offset(dx, dy)
                cells = [start, end] if battle.in_bounds(end) else [start]
                patterns.setdefault(pattern_signature(cells), cells)
        return list(patterns.values())

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and ("cells" in payload or "target_unit_id" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择至少一格在范内的连续直线两格，出界部分忽略。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def directly_damages_on_use(self) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        enemies = {cell for unit in battle.enemy_units(actor.player_id)
                   if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                   for cell in battle.unit_cells(unit)}
        if not enemies:
            return []
        body = set(battle.unit_cells(actor))
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)
                if not enemies.isdisjoint(cells) and body.isdisjoint(cells)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = battle.payload_positions(payload, "cells")
        value = 0.0
        for unit in battle.effect_units_at_cells(cells):
            if unit.magic_immunity:
                continue
            hits = battle.unit_hit_count_for_cells(unit, cells)
            power = actor.stat("attack") + max(0, hits - 1)
            amount = battle.damage_rule.calculate_damage(power, unit.stat("defense"))
            damage = min(unit.current_hp, unit.damage_fraction_after_limits(amount))
            impact = 8.0 if unit.total_shields() else damage * 100.0 + (60.0 if damage >= unit.current_hp else 0.0)
            value += impact if unit.player_id != actor.player_id else -impact * 1.35
        return value

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return context.area_damage_value(self, context.effect_cells(self))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        resolve_area_damage(battle, actor, action_name=self.name, cells=self.chosen_cells(battle, actor, payload),
                            attack_power=actor.stat("attack"), tags={"skill", self.code})


def _mana_guesses(actor: Unit) -> list[str]:
    """Use public half-mana resolution and keep the exact current value available."""
    maximum = max(0, int(min(20.0, float(actor.max_mana())) * 2 + 0.999999))
    values = {round(index / 2, 4) for index in range(maximum + 1)}
    values.add(round(float(actor.current_mana), 4))
    return [f"{value:g}" for value in sorted(values)]


class SphinxPrediction(StatusEffect):
    def __init__(self, target_id: str, guess: float, applied_turn: int,
                 source_destructions: int) -> None:
        super().__init__("斯芬克斯之爪预言", f"下个本人进攻回合结束魔若不为{guess:g}，标记者受到按攻5结算的破魔伤害并失5魔。",
                         duration=None)
        self.target_id = target_id
        self.guess = guess
        self.applied_turn = applied_turn
        self.source_destructions = source_destructions

    def on_owner_turn_end(self, battle: Battle) -> None:
        source = self.owner
        if source is None or battle.turn_number <= self.applied_turn:
            return
        source.remove_status(self, battle)
        if not _present(source) or getattr(source, "destruction_count", 0) != self.source_destructions:
            return
        target = battle.units.get(self.target_id)
        if not _present(target):
            return
        actual = round(float(source.current_mana), 4)
        battle.log_public_event(
            f"{source.name} 的斯芬克斯之爪核对魔量：宣言{self.guess:g}，实际{actual:g}。",
            source=source, target=target,
        )
        if abs(actual - self.guess) <= 1e-6:
            return
        battle.queue_skill_effect_action(
            actor=source, display_name="斯芬克斯之爪惩戒",
            effect_code="raider_sphinx_punishment", effect_resolver=_resolve_sphinx_punishment,
            payload={"attack_power": 5, "ignore_shield": True, "ignore_magic_immunity": True,
                     "target_must_occupy_declared_cell": True},
            target_units=[target], target_cells=battle.unit_cells(target),
            include_cell_units=False, hostile=True,
        )


def _resolve_sphinx_punishment(battle: Battle, source: Unit, queued: QueuedAction) -> None:
    cells = set(queued.target_cells)
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if not _present(target) or cells.isdisjoint(battle.unit_cells(target)):
            continue
        hit = battle.resolve_damage(DamageContext(
            source=source, target=target, attack_power=5, is_skill=True,
            action_name="斯芬克斯之爪惩戒",
            ignore_shield=True, ignore_magic_immunity=True,
            tags={"skill", "raider_sphinx_punishment"},
        ))
        if not hit.cancelled and _present(hit.target) and not hit.target.skill_non_damage_effects_blocked():
            lost = hit.target.drain_mana(5)
            battle.log_public_event(f"{hit.target.name} 因预言不符失去{lost:g}魔。",
                                    source=source, target=hit.target)


class RaiderSphinxClawSkill(RaiderTargetSkill):
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("raider_sphinx_claw", "斯芬克斯之爪",
                         "2轮一次；破魔且无视魔免命中后，受体猜下个本人的轮末魔，猜错受到按攻5结算的破魔伤害并失5魔。",
                         cooldown_turns=2, target_mode="enemy")

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return target in self.targets(battle, actor) and not target.skill_non_damage_effects_blocked()

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.skill_non_damage_effects_blocked():
            return -100.0
        can_change = actor.current_mana > 0 or any(
            skill is not self and skill.timing == "active" and skill.mana_cost > 0
            for skill in actor.skills
        )
        if not can_change:
            return -25.0
        amount = battle.damage_rule.calculate_damage(5, target.stat("defense"))
        potential = min(target.current_hp, target.damage_fraction_after_limits(amount)) * 100.0
        return potential * 0.32 + min(5.0, target.current_mana) * 9.0 - 14.0

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (prompt.get("kind") != "required_option_selection" or actor.unit_id != context.get("target_unit_id")
                or self.owner is None or self.owner.unit_id != context.get("source_unit_id")):
            return None
        try:
            guessed = float(choice)
        except ValueError:
            return None
        # A target without private knowledge predicts the visible current value.
        return -abs(guessed - float(self.owner.current_mana)) * 10.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        if target not in self.targets(battle, actor):
            return
        checked = battle.validate_target(
            actor, target, action_name=self.name, is_skill=True, is_hostile=True,
            ignore_shield=True, ignore_magic_immunity=True, damage_target=False,
            tags={"skill", self.code},
        )
        if checked.cancelled or not _present(checked.target) or checked.target.skill_non_damage_effects_blocked():
            return
        recipient = checked.target
        guesses = _mana_guesses(actor)
        guess = battle.optional_position_choice(
            recipient, guesses, action_name="斯芬克斯之爪：猜突袭者下轮末魔量",
            kind="required_option_selection",
            choice_context={"source_unit_id": actor.unit_id, "target_unit_id": recipient.unit_id,
                            "option_labels": {number: f"预测 {number} 魔" for number in guesses}},
        )
        try:
            predicted = float(guess)
        except (TypeError, ValueError):
            return
        actor.add_status(SphinxPrediction(recipient.unit_id, predicted, battle.turn_number,
                                          getattr(actor, "destruction_count", 0)), source=actor)
        battle.log_public_event(f"{recipient.name} 宣言 {actor.name} 下个本人轮末魔为{predicted:g}。",
                                source=actor, target=recipient)
