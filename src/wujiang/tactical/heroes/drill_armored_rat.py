"""R043 Steel Drill Rat: two buried turns and a third-turn assault."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, MoveContext, Position, QueuedAction,
    Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext, HeroAIPolicy
from wujiang.tactical.heroes.common import MagicImmunityStatus


def _available(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


def _assault_targets(battle: Battle, owner: Unit) -> list[Unit]:
    return [unit for unit in battle.all_units()
            if unit is not owner and _available(unit)
            and battle.unit_can_be_selected(unit, actor=owner)[0]
            and battle.distance_between_units(owner, unit) <= 3]


def _burrow_routes(battle: Battle, owner: Unit) -> dict[Position, tuple[Position, ...]]:
    if owner.position is None:
        return {}
    through_units = battle.unit_passes_through_units(owner)
    routes: dict[Position, tuple[Position, ...]] = {owner.position: ()}
    for step in range(1, 6):
        next_routes: dict[Position, tuple[Position, ...]] = {}
        for current, route in routes.items():
            for destination in battle.neighbors(current):
                if (destination not in next_routes
                        and battle.terrain_step_allowed(owner, current, destination, skill_displacement=True)
                        and battle.can_traverse_position(owner, destination, ignore_units=through_units and step < 5)):
                    next_routes[destination] = (*route, destination)
        routes = next_routes
    return {cell: route for cell, route in routes.items()
            if battle.can_place_unit(owner, cell, ignore=owner, mover=owner)}


class DrillBurrowStatus(StatusEffect):
    requires_damage_choice = True
    ai_optional_choice_owned = True
    movement_text = ("潜伏期间不能普通移动或使用位移技能。自身前两次回合结束时各钻行 5 步，"
                     "可重复经过同一格，无合法路径则原地停留。自身第 3 回合开始时发动破魔突袭。")

    def __init__(self) -> None:
        super().__init__("钢钻甲潜伏", "无敌 2 轮（物免和魔免）。" + self.movement_text)
        self.turns_ended = 0

    @property
    def public_status_description(self) -> str:
        # Weather and other statuses can suppress either half of the protection.
        if self.owner is None:
            return self.description
        physical, magic = self.owner.physical_immunity, self.owner.magic_immunity
        if physical and magic:
            return "无敌 2 轮（物理免疫和魔法免疫）。" + self.movement_text
        protection = "仅物理免疫" if physical else "仅魔法免疫" if magic else "物免和魔免均已失效"
        return f"当前{protection}。" + self.movement_text

    def on_removed(self, battle: Battle) -> None:
        # Older saved battles stored the drill's immunity as a base flag.
        if self.owner is not None and hasattr(self, "prior_magic_immunity"):
            self.owner.magic_immunity = self.prior_magic_immunity or any(
                status is not self and ("magic_immunity" in getattr(status, "provided_flags", ())
                                        or isinstance(status, MagicImmunityStatus))
                for status in self.owner.statuses)

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return self.owner is unit

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return self.owner is unit

    def can_use_normal_move(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        return False, "钻地潜伏期间不能普通移动。"

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.is_displacement_skill:
            return True, "钻地潜伏期间不能使用位移技能。"
        return False, ""

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is self.owner and not {"drill_burrow_step", "drill_assault_step"} & ctx.tags:
            ctx.cancelled = True
            ctx.reason = "钢钻甲潜伏期间不能移动。"

    def on_before_owner_turn_end(self, battle: Battle) -> bool:
        owner = self.owner
        if owner is None or not _available(owner) or self.turns_ended >= 2:
            return False
        routes = {f"{cell.x},{cell.y}": route for cell, route in _burrow_routes(battle, owner).items()}
        if routes:
            options = list(routes)
            choice = battle.optional_position_choice(
                owner, options, action_name="钢钻甲钻地：选择轮末合法落点",
                kind="required_placement", choice_context={"drill_burrow": True})
            if choice not in options:
                choice = options[0]
            route = routes[choice]
            destination = route[-1]
            try:
                movement = battle.move_unit(owner, destination, via_skill=True, forced=True,
                                            max_distance=5, exact_distance=5, path=list(route),
                                            tags={"drill_burrow_step"})
            except ActionError:
                pass
            else:
                if not movement.cancelled:
                    battle.log_public_event(f"{owner.name} 在地底钻行至 ({destination.x},{destination.y})。", source=owner)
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
                target_cells=battle.unit_cells(target), include_cell_units=False,
                hostile=target.player_id != owner.player_id,
                payload={"ignore_shield": True, "suppress_target_traits_during_chain": True,
                         "requires_choice_replay": True, "assault_origin": owner.position.to_dict()},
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
            options = prompt.get("options")
            if options is not None and choice not in options:
                return -1000.0
            if options is None and cell not in _burrow_routes(battle, actor):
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
    if queued.target_cells and not set(battle.unit_cells(target)).intersection(queued.target_cells):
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
                         "费1魔。无敌 2 轮（物免和魔免）。" + DrillBurrowStatus.movement_text
                         + "突袭范围为周围 7×7，攻击后可落在目标身边的合法格。",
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
                      for cell in _burrow_routes(battle, actor)), default=0)
        return 10.0 + immediate_threat * 14.0 + future * 8.0 - (18.0 if actor.current_mana <= 1 else 0.0)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(DrillBurrowStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 钻入地底，钢钻甲进入潜伏。", source=actor)


class DrillRatAIPolicy(HeroAIPolicy):
    def move_skill_score_bonus(self, context: AISkillScoreContext, destination: Position) -> float:
        battle, actor = context.battle, context.actor
        if (context.code != "fly_leap" or actor.cannot_attack
                or actor.attacks_used >= actor.attack_actions_per_turn()
                or not any(_available(enemy) and not enemy.is_stealthed()
                           and battle.unit_distance_to_cell(enemy, destination) <= actor.targeting_range()
                           for enemy in battle.enemy_units(actor.player_id))):
            return 0.0
        before = context.best_attack_score()
        leap = actor.get_skill("fly_leap")
        with context.probe_rollback():
            try:
                leap.prepay_resources(battle, actor, context.payload)
                leap.execute(battle, actor, context.payload)
            except ActionError:
                return 0.0
            return max(0.0, context.best_attack_score() - before)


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
