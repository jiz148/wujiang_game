"""R043 Steel Drill Rat: two buried turns and a third-turn assault."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, MoveContext, Position, QueuedAction,
    Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import MagicImmunityStatus


def _available(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


def _assault_targets(battle: Battle, owner: Unit) -> list[Unit]:
    return [unit for unit in battle.all_units()
            if unit is not owner and _available(unit)
            and battle.unit_can_be_selected(unit, actor=owner)[0]
            and battle.distance_between_units(owner, unit) <= 3]


class DrillBurrowStatus(StatusEffect):
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("钢钻甲潜伏", "前两次本人轮末有五格落点时必须钻行五格。第三次本人轮初破魔突袭。")
        self.turns_ended = 0
        self.prior_magic_immunity = False

    def bind(self, owner: Unit) -> "DrillBurrowStatus":
        super().bind(owner)
        self.prior_magic_immunity = bool(getattr(owner, "_base_magic_immunity", False))
        owner.magic_immunity = True
        return self

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.magic_immunity = self.prior_magic_immunity or any(
                status is not self and ("magic_immunity" in getattr(status, "provided_flags", ())
                                        or isinstance(status, MagicImmunityStatus))
                for status in self.owner.statuses)

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return self.owner is unit and self.turns_ended < 2

    def can_use_normal_move(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        return False, "钻地潜伏期间不能普通移动。"

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.is_displacement_skill:
            return True, "钻地潜伏期间不能使用位移技能。"
        return False, ""

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if (ctx.unit is self.owner and self.turns_ended < 2
                and not {"drill_burrow_step", "drill_assault_step"} & ctx.tags):
            ctx.cancelled = True
            ctx.reason = "钢钻甲潜伏期间不能移动。"

    def landings(self, battle: Battle) -> list[Position]:
        owner = self.owner
        if owner is None or owner.position is None:
            return []
        full_steps = battle.reachable_positions(owner, max_distance=5, exact_distance=5)
        return full_steps or battle.reachable_positions(owner, max_distance=5)

    def on_before_owner_turn_end(self, battle: Battle) -> bool:
        owner = self.owner
        if owner is None or not _available(owner) or self.turns_ended >= 2:
            return False
        landings = self.landings(battle)
        if landings:
            options = [f"{cell.x},{cell.y}" for cell in landings]
            choice = battle.optional_position_choice(
                owner, options, action_name="钢钻甲钻地：选择轮末合法落点",
                kind="required_placement", choice_context={"drill_burrow": True})
            if choice not in options:
                choice = options[0]
            x, y = (int(part) for part in choice.split(",", 1))
            try:
                battle.move_unit(owner, Position(x, y), via_skill=True, forced=True,
                                 max_distance=5, tags={"drill_burrow_step"})
            except ActionError:
                pass
            else:
                battle.log_public_event(f"{owner.name} 在地底钻行至 ({x},{y})。", source=owner)
        self.turns_ended += 1
        return False

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or not _available(owner) or self.turns_ended < 2:
            return
        targets = _assault_targets(battle, owner)
        if targets:
            options = [unit.unit_id for unit in targets]
            choice = battle.optional_position_choice(
                owner, options, action_name="钢钻甲钻地：选择第三轮破魔突袭目标",
                kind="required_unit_selection", choice_context={"drill_assault": True})
            target = next((unit for unit in targets if unit.unit_id == choice), targets[0])
            battle.queue_skill_effect_action(
                actor=owner, display_name="钢钻甲破魔突袭", effect_code="drill_assault",
                effect_resolver=_resolve_drill_assault, target_units=[target],
                include_cell_units=False, hostile=target.player_id != owner.player_id,
                payload={"ignore_shield": True, "suppress_target_traits_during_chain": True,
                         "assault_origin": owner.position.to_dict()},
            )
        owner.remove_status(self, battle)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if context.get("drill_burrow"):
            try:
                x, y = (int(part) for part in choice.split(",", 1))
            except ValueError:
                return -1000.0
            cell = Position(x, y)
            if cell not in self.landings(battle):
                return -1000.0
            enemies = [unit for unit in battle.enemy_units(actor.player_id) if _available(unit)]
            if not enemies:
                return 0.0
            near = min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies)
            assaultable = sum(battle.unit_distance_to_cell(enemy, cell) <= 3 for enemy in enemies)
            threats = sum(battle.unit_distance_to_cell(enemy, cell) <= enemy.targeting_range()
                          for enemy in enemies)
            return assaultable * 18.0 - max(0, near - 3) * 3.0 - threats * 5.0
        if context.get("drill_assault"):
            target = battle.units.get(choice)
            if target not in _assault_targets(battle, actor):
                return -1000.0
            damage = max(0.0, actor.stat("attack") - target.stat("defense"))
            return (damage * 60.0 + (18.0 if target.total_shields() else 0.0)
                    if target.player_id != actor.player_id else -damage * 100.0)
        return None


def _resolve_drill_assault(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    if not _available(actor) or not queued.target_unit_ids:
        return
    target = battle.units.get(queued.target_unit_ids[0])
    origin = queued.payload.get("assault_origin") or {}
    if (target is None or not _available(target)
            or actor.position != Position(int(origin.get("x", -1)), int(origin.get("y", -1)))
            or target not in _assault_targets(battle, actor)):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"),
        is_skill=False, ignore_shield=True, action_name="钢钻甲破魔突袭",
        tags={"drill_assault", "attack"},
    ))
    if not _available(actor) or not _available(target):
        return
    landings = [cell for cell in battle.neighbors(target.position)
                if battle.can_place_unit(actor, cell, ignore=actor, mover=actor)]
    if not landings:
        return
    options = [f"{cell.x},{cell.y}" for cell in landings]
    choice = battle.optional_position_choice(
        actor, options, action_name="钢钻甲突袭：选择目标身边落格",
        kind="required_placement", choice_context={"drill_assault_landing": True,
                                                   "target_unit_id": target.unit_id})
    if choice not in options:
        choice = options[0]
    x, y = (int(part) for part in choice.split(",", 1))
    try:
        battle.move_unit(actor, Position(x, y), via_skill=True, forced=True,
                         allow_anywhere=True, tags={"drill_assault_step"})
    except ActionError:
        return


class DrillUndergroundSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("drill_underground", "钻地",
                         "费1魔。潜伏的两次本人轮末，有五格落点时必须钻行五格。第三轮初破魔袭击并近身。",
                         mana_cost=1, max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (False, "已经在钻地潜伏中。") if actor.has_status("钢钻甲潜伏") else (True, "")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _available(unit)]
        if not enemies or actor.position is None:
            return -1000.0
        immediate_threat = sum(battle.distance_between_units(actor, enemy) <= enemy.targeting_range()
                               for enemy in enemies)
        future = max((sum(battle.unit_distance_to_cell(enemy, cell) <= 3 for enemy in enemies)
                      for cell in battle.reachable_positions(actor, max_distance=5)), default=0)
        return 10.0 + immediate_threat * 14.0 + future * 8.0 - (18.0 if actor.current_mana <= 1 else 0.0)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(DrillBurrowStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 钻入地底，钢钻甲进入潜伏。", source=actor)


class RatChainTrait(Trait):
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("钢钻甲破绽", "本体普攻受体仅在该次连锁计算中忽略自身固有特性。")

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any]) -> dict[str, Any]:
        return {"suppress_target_traits_during_chain": True}

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if not context.get("drill_assault_landing"):
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except ValueError:
            return -1000.0
        cell = Position(x, y)
        target = battle.units.get(str(context.get("target_unit_id") or ""))
        if (target is None or target.position is None
                or cell not in battle.neighbors(target.position)
                or not battle.can_place_unit(actor, cell, ignore=actor, mover=actor)):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _available(unit)]
        threat = sum(battle.unit_distance_to_cell(enemy, cell) <= enemy.targeting_range()
                     for enemy in enemies)
        return 12.0 - threat * 8.0
