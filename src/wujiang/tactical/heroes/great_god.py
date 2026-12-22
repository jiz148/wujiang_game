"""R147 大神：四格穿击、持续神化与短暂降临。"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.hot_blood_trident import FlameChargeSkill


GOD_FOOTPRINT = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]


def _form_fits(battle: Battle, actor: Unit) -> bool:
    if actor.position is None:
        return False
    original = list(actor.footprint_offsets)
    try:
        actor.set_footprint_offsets(GOD_FOOTPRINT)
        return battle.can_place_unit(actor, actor.position, ignore=actor, mover=actor)
    finally:
        actor.set_footprint_offsets(original)


class PiercingStrikeSkill(FlameChargeSkill):
    attack_length = 3
    landing_distance = 4

    def __init__(self) -> None:
        super().__init__()
        self.code, self.name = "piercing_strike", "穿击"
        self.description = "费1.5魔；向选定方向攻击前3格，然后尽量移动到第4格。"
        self.mana_cost = 1.5

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = super().ai_payload_value(battle, actor, payload)
        if value <= -1000:
            return value
        cells, _ = self.selected(battle, actor, payload)
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.player_id == actor.player_id or target.magic_immunity or target.total_shields():
                continue
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
            if damage >= target.current_hp:
                value += 70.0 if not target.is_summon else 25.0
        return value


class GodDescendStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("降临", "本轮速+4；神化禁移及位移技能封锁暂时解除。",
                         duration=1, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 4 if stat_name == "speed" else value


class GodFormStatus(StatusEffect):
    public_skill_block_reason = "神化期间不能使用位移技能。"

    @property
    def public_status_flags(self) -> tuple[str, ...]:
        if self.owner is not None and self.owner.has_status("降临"):
            return ()
        return ("cannot_normal_move", "movement_skill_lock")

    @property
    def public_status_description(self) -> str:
        form = "3×3，攻 8、守 8、范 4。本人回合开始回魔 1，可使用神化前击。"
        return form + ("不能普通移动或使用位移技能。" if self.public_status_flags else "降临期间解除神化的移动限制。")

    def __init__(self, previous_footprint: list[tuple[int, int]]) -> None:
        super().__init__("神化", "3×3、攻8守8范4；不能移动或使用位移技能；自然回魔并可使用身前4×4。")
        self.previous_footprint = previous_footprint
        self.front = GodFrontSkill()

    def bind(self, owner: Unit) -> GodFormStatus:
        super().bind(owner)
        self.front.bind(owner)
        return self

    def provided_components(self) -> tuple[Skill, ...]:
        return (self.front,)

    def modify_stat(self, stat_name: str, value: float) -> float:
        return float({"attack": 8, "defense": 8}.get(stat_name, value))

    def finalize_stat(self, stat_name: str, value: float) -> float:
        return float({"attack": 8, "defense": 8}.get(stat_name, value))

    def modify_targeting_range(self, value: int) -> int:
        return 4

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner is not None and self.owner.alive:
            self.owner.gain_mana(1)

    def can_use_normal_move(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        return ((True, "") if actor.has_status("降临")
                else (False, "神化期间不能普通移动。"))

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if not actor.has_status("降临") and (
            skill.is_displacement_skill or skill.code == "shensu"
        ):
            return True, self.public_skill_block_reason
        return False, ""

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.set_footprint_offsets(self.previous_footprint)


class GodFormSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("god_form", "神化",
                         "本场一次；变3×3、攻8守8范4，禁移，逐本人轮回魔并获得身前4×4技能。",
                         max_uses_per_battle=1, target_mode="self")

    def can_transform(self, battle: Battle, actor: Unit) -> bool:
        return not actor.has_status("神化") and _form_fits(battle, actor)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return ((True, "") if self.can_transform(battle, actor)
                else (False, "周围没有合法的神化3×3身体位置。"))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not self.can_transform(battle, actor):
            battle.log_public_event(f"{actor.name} 周围没有合法神化空间。", source=actor)
            return
        previous = list(actor.footprint_offsets)
        actor.set_footprint_offsets(GOD_FOOTPRINT)
        actor.add_status(GodFormStatus(previous), source=actor, source_component=self)
        battle.log_public_event(f"{actor.name} 神化为3×3形态。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return ([{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]
                if self.can_use(battle, actor)[0] else [])

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_transform(battle, actor):
            return -1000.0
        nearby = sum(battle.distance_between_units(actor, enemy) <= 5
                     for enemy in battle.enemy_units(actor.player_id)
                     if enemy.alive and enemy.position is not None)
        return 45.0 + 25.0 * nearby + 50.0 * (actor.current_hp <= 0.5)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class GodFrontSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("god_front", "神化前击", "神化期间每本人轮一次，选择身前4×4，按当前攻伤害命中单位。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None or not actor.has_status("神化"):
            return []
        occupied = battle.unit_cells(actor)
        left, right = min(cell.x for cell in occupied), max(cell.x for cell in occupied)
        top, bottom = min(cell.y for cell in occupied), max(cell.y for cell in occupied)
        center_x, center_y = (left + right) // 2, (top + bottom) // 2
        regions = [
            [Position(x, y) for x in range(right + 1, right + 5)
             for y in range(center_y - 1, center_y + 3)],
            [Position(x, y) for x in range(left - 4, left)
             for y in range(center_y - 1, center_y + 3)],
            [Position(x, y) for y in range(bottom + 1, bottom + 5)
             for x in range(center_x - 1, center_x + 3)],
            [Position(x, y) for y in range(top - 4, top)
             for x in range(center_x - 1, center_x + 3)],
        ]
        return [region for region in regions if all(battle.in_bounds(cell) for cell in region)]

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        if payload.get("queued_resolution") and payload.get("god_front_cells"):
            return [Position(**cell) for cell in payload["god_front_cells"]]
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not actor.has_status("神化") or not self.patterns(battle, actor):
            return False, "没有合法的身前4×4区域。"
        if payload and payload.get("cells"):
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        cells = {cell for pattern in patterns for cell in pattern}
        return {**pattern_selection_preview(patterns),
                "target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells, ignore=actor)],
                "secondary_cells": [], "requires_target": True}

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"god_front_cells": positions_to_dict(self.chosen(battle, actor, payload))}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen(battle, actor, payload), ignore=actor)

    def directly_damages_on_use(self) -> bool:
        return True

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen(battle, actor, payload)
        targets = battle.effect_units_at_cells(cells, ignore=actor)
        if battle.is_declared_resolution(actor, payload, {"skill"}):
            declared = set(battle.resolving_action.target_unit_ids)
            targets = [target for target in targets if target.unit_id in declared]
        for target in targets:
            if target.alive and target.position is not None:
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=actor.stat("attack"),
                    is_skill=True, action_name="神化前击",
                    area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                    tags={"skill", "area", "god_front"},
                ))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.can_use(battle, actor)[0]:
            return []
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: Any = None,
                                  shared: Any = None, action: Any = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = -10.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            if target.total_shields() > 0:
                impact = 20.0
            else:
                damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                    actor.stat("attack"), target.stat("defense")))
                if damage <= 0:
                    continue
                impact = 30.0 + 100.0 * damage
                if damage >= target.current_hp:
                    impact += 25.0 if target.is_summon else 70.0
            value += impact if target.player_id != actor.player_id else -1.5 * impact
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


    @staticmethod
    def resolve_front(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        # Older battle checkpoints serialize this callback by name.
        cells = [Position(**cell) for cell in queued.payload["god_front_cells"]]
        for target in list(battle.effect_units_at_cells(cells, ignore=actor)):
            if target.alive and target.position is not None:
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=actor.stat("attack"),
                    is_skill=True, action_name="神化前击",
                    area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                    tags={"skill", "area", "god_front"},
                ))


class GodDescendSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("god_descend", "降临", "每2本人轮一次；本轮速+4，解除神化禁移与位移技能封锁。",
                         cooldown_turns=2, target_mode="self")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for status in list(actor.statuses):
            if isinstance(status, GodDescendStatus):
                actor.remove_status(status, battle)
        actor.add_status(GodDescendStatus(), source=actor, source_component=self)
        battle.log_public_event(f"{actor.name} 降临，本轮速+4并可移动。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return ([{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]
                if self.can_use(battle, actor)[0] else [])

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.has_status("降临"):
            return -100.0
        if actor.has_status("神化"):
            enemies = [unit for unit in battle.enemy_units(actor.player_id)
                       if unit.alive and unit.position is not None]
            return 35.0 if enemies and min(battle.distance_between_units(actor, unit)
                                           for unit in enemies) > actor.targeting_range() else -5.0
        return -5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class GodFatalTransformationTrait(Trait):
    def __init__(self) -> None:
        super().__init__("濒死神化", "受到将造成致命扣血的伤害前，自动使用尚未用过的神化。")

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if owner is None or ctx.target is not owner or ctx.raw_damage is None:
            return
        if ctx.raw_damage < owner.current_hp or owner.has_status("神化"):
            return
        skill = owner.get_skill("god_form")
        if skill is None or skill.uses_this_battle >= 1 or not skill.can_transform(battle, owner):
            return
        old_defense = owner.stat("defense")
        old_expected = battle.damage_rule.calculate_damage(ctx.attack_power, old_defense)
        skill.uses_this_battle += 1
        skill.execute(battle, owner, {})
        if not ctx.raw_damage_was_explicit and abs(ctx.raw_damage - old_expected) <= 1e-8:
            ctx.raw_damage = min(ctx.raw_damage, battle.damage_rule.calculate_damage(
                ctx.attack_power, owner.stat("defense")))
        battle.log_public_event(f"{owner.name} 在致命扣血前自动神化。", source=owner, target=owner)
