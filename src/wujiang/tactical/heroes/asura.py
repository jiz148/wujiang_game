"""R100 Asura: four-way attacks, defensive immobility, and retaliation."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    Battle, DamageContext, MoveContext, Position, QueuedAction, Skill,
    StatusEffect, Trait, Unit, direct_scoring,
)
from wujiang.tactical.heroes.common import positions_to_dict


_CARDINAL = ((-1, 0), (1, 0), (0, -1), (0, 1))
_DIAGONAL = ((-1, -1), (-1, 1), (1, -1), (1, 1))


def _rays(battle: Battle, actor: Unit, directions: tuple[tuple[int, int], ...]) -> list[Position]:
    occupied = set(battle.unit_cells(actor))
    cells: set[Position] = set()
    for origin in occupied:
        for dx, dy in directions:
            for distance in range(1, max(1, actor.targeting_range()) + 1):
                cell = origin.offset(dx * distance, dy * distance)
                if battle.in_bounds(cell) and cell not in occupied:
                    cells.add(cell)
    return sorted(cells, key=lambda cell: (cell.y, cell.x))


class AsuraFourWayAttackTrait(Trait):
    def __init__(self) -> None:
        super().__init__("四方向攻击", "一次普攻同时攻击自身上下左右四方向范内的合法敌人。")

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return _rays(battle, actor, _CARDINAL) if actor is self.owner else None

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if actor is not self.owner or (payload or {}).get("reaction_attack"):
            return {}
        return {"area_attack": True, "single_hit_per_recipient": True,
                "attack_cells": positions_to_dict(_rays(battle, actor, _CARDINAL))}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        if actor is not self.owner:
            return None
        cells = _rays(battle, actor, _CARDINAL)
        enemies = [unit for unit in battle.effect_units_at_cells(cells)
                   if actor.is_enemy_of(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in enemies],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "pattern_cells", "patterns": [positions_to_dict(cells)]}}


class AsuraSkillDamageImmunityTrait(Trait):
    def __init__(self) -> None:
        super().__init__("技能免伤", "不受到技能伤害；技能的非伤害效果仍可生效。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and ctx.is_skill:
            ctx.raw_damage = 0.0
            ctx.attack_power = 0.0


class AsuraManaCoinTrait(Trait):
    def __init__(self) -> None:
        super().__init__("魔费硬币", "每次正式使用正魔费技能时独立公开掷币，有1/2概率不费魔。")

    def modify_committed_skill_mana_cost(self, battle: Battle, actor: Unit,
                                         skill: Skill, cost: float) -> float:
        if actor is not self.owner or cost <= 0:
            return cost
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            return cost / 2
        free = battle.roll_chance(0.5, action_name="阿修罗魔费硬币",
                                  beneficiary_player_id=actor.player_id)
        battle.log_public_event(f"{actor.name} 使用【{skill.name}】掷魔费硬币：{'免费' if free else '照常付费'}。",
                                source=actor, target=actor)
        return 0.0 if free else cost


class AsuraRetaliationTrait(Trait):
    def __init__(self) -> None:
        super().__init__("受伤后增攻次", "每次实际失去生命，下个本人回合普通攻击次数+1。")
        self.pending = 0
        self.current = 0

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and ctx.actual_damage > 0:
            self.pending += 1
            battle.log_public_event(f"{self.owner.name} 受伤；下个本人回合额外普攻次数+1（待生效{self.pending}）。",
                                    source=ctx.source, target=self.owner)

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.current, self.pending = self.pending, 0
        if self.current and self.owner is not None:
            battle.log_public_event(f"{self.owner.name} 本人回合额外普攻次数+{self.current}。",
                                    source=self.owner, target=self.owner)

    def on_owner_turn_end(self, battle: Battle) -> None:
        self.current = 0

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + self.current


class AsuraFormStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("修罗形态", "守-1、攻+1；每次普攻后追加斜向四方向攻击。",
                         duration=2, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name == "attack":
            return value + 1
        if stat_name == "defense":
            return value - 1
        return value

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or not actor.alive or actor.position is None:
            return
        cells = _rays(battle, actor, _DIAGONAL)
        targets = [unit for unit in battle.effect_units_at_cells(cells)
                   if actor.is_enemy_of(unit)]
        if not targets:
            return
        battle.queue_skill_effect_action(
            actor=actor, display_name="修罗形态追击", effect_code="asura_diagonal_followup",
            target_units=targets, target_cells=cells, include_cell_units=False,
            payload={"attack_power": actor.stat("attack")},
            effect_resolver=self._resolve_followup,
        )

    @staticmethod
    def _resolve_followup(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        for target_id in queued.target_unit_ids:
            target = battle.units.get(target_id)
            if target is not None and target.alive and actor.is_enemy_of(target):
                battle.resolve_damage(DamageContext(
                    source=actor, target=target,
                    attack_power=float(queued.payload["attack_power"]), is_skill=False,
                    action_name="修罗形态追击", tags={"attack", "asura_diagonal_followup"},
                ))


class AsuraFormSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("asura_form", "修罗形态", "2轮一次，持续2本人轮；守-1、攻+1，普攻后追加斜向四方向攻击。",
                         cooldown_turns=2, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (ok, reason) if not ok or not actor.has_status("修罗形态") else (False, "修罗形态尚未结束。")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(AsuraFormStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 进入修罗形态。", source=actor, target=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.has_status("修罗形态"):
            return -100.0
        nearby = [unit for unit in battle.enemy_units(actor.player_id)
                  if unit.position is not None and battle.distance_between_units(actor, unit) <= 2]
        if not nearby:
            return -15.0
        return 26.0 + len(nearby) * 23.0 - (12.0 if actor.current_hp < 0.5 else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class AsuraImmovableStatus(StatusEffect):
    def __init__(self, cast_turn_number: int) -> None:
        super().__init__("不动", "到下个本人回合结束前血量不低于1/4，不能移动或使用位移技能。")
        self.cast_turn_number = cast_turn_number

    @property
    def prevents_movement(self) -> bool:
        return True

    def can_use_normal_move(self, battle: Battle, actor: Unit,
                            destination: Position | None = None) -> tuple[bool, str]:
        return False, "不动期间不能移动。"

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (True, "不动期间不能使用位移技能。") if skill.is_displacement_skill else (False, "")

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is self.owner:
            ctx.cancelled = True
            ctx.reason = "不动期间不能移动。"

    def on_final_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner:
            ctx.raw_damage = min(ctx.raw_damage,
                                 max(0.0, ctx.target.current_hp - ctx.target.max_health / 4))

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.owner is not None and battle.turn_number != self.cast_turn_number:
            self.owner.remove_status(self, battle)


class AsuraImmovableSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("asura_immovable", "不动",
                         "本场一次，可随时发动；到下个本人回合结束前血不低于1/4，不能移动或用位移技能。",
                         max_uses_per_battle=1, target_mode="self", timing="instant")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (ok, reason) if not ok or not actor.has_status("不动") else (False, "不动已生效。")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(AsuraImmovableStatus(battle.turn_number), source=actor)
        battle.log_public_event(f"{actor.name} 发动【不动】，血量下限为1/4。", source=actor, target=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.current_hp <= actor.max_health / 4 + 1e-9 or actor.has_status("不动"):
            return -100.0
        nearby = [unit for unit in battle.enemy_units(actor.player_id)
                  if unit.position is not None and battle.distance_between_units(actor, unit) <= max(2, unit.targeting_range())]
        if not nearby:
            return -80.0
        threat = max((unit.stat("attack") - actor.stat("defense") for unit in nearby), default=0)
        return 95.0 if actor.current_hp <= 0.5 and threat > 0 else -40.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
