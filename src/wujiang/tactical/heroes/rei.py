"""雷伊 (R117): distance marks, crossing reset, and path-born clones."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, MoveContext, Position, Skill,
    StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon, maybe_swap_new_clones
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


def _in_square(battle: Battle, unit: Unit, center: Unit) -> bool:
    return any(abs(a.x - b.x) <= 2 and abs(a.y - b.y) <= 2
               for a in battle.unit_cells(unit) for b in battle.unit_cells(center))


class ReiWhirlSkill(Skill):
    ai_payload_value_owned = True
    ai_area_bonus_codes = frozenset({"rei_whirl"})

    def __init__(self) -> None:
        super().__init__("rei_whirl", "回旋", "费2魔；对完整身体周围所有敌方单位造成当前攻的技能伤害。",
                         mana_cost=2, target_mode="self")

    def directly_damages_on_use(self) -> bool:
        return True

    def area_cells(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        if "declared_area_cells" in payload:
            return battle.payload_positions(payload, "declared_area_cells")
        body = battle.unit_cells(actor)
        return [cell for cell in square_around_cells(battle, body, radius=1) if cell not in body]

    def queued_payload_metadata(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_area_cells": positions_to_dict(self.area_cells(battle, actor, payload))}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return self.area_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(self.area_cells(battle, actor, payload))
                if unit.player_id != actor.player_id]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.area_cells(battle, actor, {})
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in self.get_target_units_for_payload(battle, actor, {})],
                "secondary_cells": positions_to_dict(battle.unit_cells(actor)), "requires_target": False}

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = -45.0  # Two mana and an active action must beat cheaper narrow attacks.
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target.magic_immunity or target.total_shields():
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            value += damage * 150.0
            if damage >= target.current_hp:
                value += 110.0
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if _present(target) and actor.alive:
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
                    action_name=self.name, tags={"skill", self.code},
                ))


class ReiDistanceTurnStatus(StatusEffect):
    """Freeze the chosen 5×5 condition on each recipient's own turn start."""

    def __init__(self, name: str, description: str, reference_id: str, delta: int) -> None:
        super().__init__(name, description, duration=None)
        self.reference_id = reference_id
        self.delta = delta
        self.starts_left = 2
        self.active_this_turn = False

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        reference = battle.units.get(self.reference_id)
        self.active_this_turn = bool(owner is not None and _present(reference)
                                     and not _in_square(battle, owner, reference))
        self.starts_left -= 1
        if owner is not None and self.active_this_turn:
            battle.log_public_event(f"{owner.name} 的{self.name}本轮生效，速{self.delta:+d}。",
                                    source=reference, target=owner)

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value + self.delta) if stat_name == "speed" and self.active_this_turn else value

    def on_owner_turn_end(self, battle: Battle) -> None:
        self.active_this_turn = False
        if self.starts_left <= 0 and self.owner is not None:
            self.owner.remove_status(self, battle)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        result = super().to_public_dict(battle)
        result["duration"] = self.starts_left
        return result


class ReiEvilGazeStatus(ReiDistanceTurnStatus):
    def __init__(self, source_id: str) -> None:
        super().__init__("邪恶视线降速", "接下来两次本人轮初在施术者5×5外，当轮速-1，最低1。", source_id, -1)


class ReiKillerPowerStatus(ReiDistanceTurnStatus):
    def __init__(self, enemy_id: str) -> None:
        super().__init__("杀人鬼之力加速", "接下来两次本人轮初在指定敌人5×5外，当轮速+1。", enemy_id, 1)


class ReiTargetSkill(Skill):
    ai_payload_value_owned = True
    requires_direct_unit_target_line = False

    def directly_damages_on_use(self) -> bool:
        return False

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def target(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        unit = battle.units.get(str(payload.get("target_unit_id") or ""))
        if unit not in self.targets(battle, actor):
            raise ActionError(f"{self.name}必须选择场上的合法单位。")
        return unit

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "场上没有合法对象。"
        if payload and payload.get("target_unit_id"):
            try:
                self.target(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for target in targets for cell in battle.unit_cells(target)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.target(battle, actor, payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class ReiEvilGazeSkill(ReiTargetSkill):
    def __init__(self) -> None:
        super().__init__("rei_evil_gaze", "邪恶视线",
                         "2轮一次；选择场上任意单位，破魔，没有伤害。目标接下来2个本人回合开始时，若在雷伊周围5×5外，则当回合速-1，最低为1。",
                         cooldown_turns=2, target_mode="unit")

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target = self.target(battle, actor, payload)
        except ActionError:
            return -1000.0
        target = battle.effect_recipient(target)
        if (target.player_id == actor.player_id or target.magic_immunity or target.stat("speed") <= 1
                or target.direct_effects_blocked() or target.skill_non_damage_effects_blocked()):
            return -1000.0
        return (35.0 if _in_square(battle, target, actor) else 55.0) + 9.0 * min(5.0, target.stat("speed"))

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or ""))
        if target is not None and _present(target):
            apply_piercing_status_effect(
                battle, actor, target, action_name=self.name,
                status=ReiEvilGazeStatus(actor.unit_id), is_skill=True,
                tags={"skill", self.code}, cannot_evade=False,
            )


class ReiReferenceSkill(ReiTargetSkill):
    """An enemy is a distance reference, not a recipient of the self buff."""

    ai_enemy_impact_requirement = False
    target_unit_is_anchor = True

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in super().targets(battle, actor) if unit.player_id != actor.player_id]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return []


class ReiKillerPowerSkill(ReiReferenceSkill):
    def __init__(self) -> None:
        super().__init__("rei_killer_power", "杀人鬼之力",
                         "2轮一次；选择场上一名敌人，没有伤害。雷伊接下来2个本人回合开始时，若在该敌人周围5×5外，则当回合速+1。",
                         cooldown_turns=2, target_mode="enemy")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target = self.target(battle, actor, payload)
        except ActionError:
            return -1000.0
        if actor.has_status("杀人鬼之力加速"):
            return -15.0
        return 36.0 if not _in_square(battle, actor, target) else 3.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if not _present(target):
            return
        actor.add_status(ReiKillerPowerStatus(target.unit_id), source=actor)
        battle.log_public_event(f"{actor.name} 以{target.name}为杀人鬼之力的距离参照。",
                                source=actor, target=target)


class ReiMurderStepStatus(StatusEffect):
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self, enemy_id: str) -> None:
        super().__init__("杀人微步", "当前和下一本人轮，每次真实位移经过指定敌人5×5可在轨迹合法格制造一只真假分身。",
                         duration=2, tick_scope="owner_turn_end")
        self.enemy_id = enemy_id

    def legal_cells(self, battle: Battle, actor: Unit,
                    target: Unit, path: list[Position]) -> list[Position]:
        target_cells = battle.unit_cells(target)
        probe = StandardCloneSummon(actor.player_id, actor)
        return list(dict.fromkeys(cell for cell in path[:-1]
                                  if any(abs(cell.x - body.x) <= 2 and abs(cell.y - body.y) <= 2
                                         for body in target_cells)
                                  and battle.can_place_unit(probe, cell)))

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        actor = self.owner
        target = battle.units.get(self.enemy_id)
        if actor is None or ctx.unit is not actor or len(ctx.path) < 2 or not _present(target):
            return
        cells = self.legal_cells(battle, actor, target, list(ctx.path))
        if not cells:
            return
        options = [f"{cell.x},{cell.y}" for cell in cells]
        choice = battle.optional_position_choice(
            actor, options, action_name="杀人微步选择分身落格", kind="optional_placement",
            choice_context={"source_unit_id": actor.unit_id,
                            "option_labels": {key: f"在轨迹 {key} 放置一只分身" for key in options}},
        )
        if choice not in options:
            return
        cell = cells[options.index(choice)]
        clone = StandardCloneSummon(actor.player_id, actor)
        if not battle.can_place_unit(clone, cell):
            return
        battle.summon_unit(clone, cell, summoner=actor)
        swapped = maybe_swap_new_clones(battle, actor, [clone])
        battle.log_public_event(f"{actor.name} 的杀人微步在轨迹留下分身" + ("并真假换位。" if swapped else "。"),
                                source=actor, target=clone)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("kind") != "optional_placement" or actor is not self.owner
                or (prompt.get("choice_context") or {}).get("source_unit_id") != actor.unit_id):
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return None
        cell = Position(x, y)
        enemies = [unit for unit in battle.all_units() if _present(unit) and unit.player_id != actor.player_id
                   and battle.unit_can_be_selected(unit, actor=actor)[0]]
        return 30.0 + (min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=5) * -2.0)


class ReiMurderStepSkill(ReiReferenceSkill):
    def __init__(self) -> None:
        super().__init__("rei_murder_step", "杀人微步",
                         "2轮一次；选择一名敌人，没有伤害。当前和下个本人回合，雷伊每次位移经过该敌人周围5×5时，可在范围内的轨迹合法格召唤一个分身。",
                         cooldown_turns=2, target_mode="enemy")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target = self.target(battle, actor, payload)
        except ActionError:
            return -1000.0
        if actor.has_status("杀人微步") or actor.position is None:
            return -50.0
        near = any(battle.unit_distance_to_cell(target, cell) <= 2
                   for cell in battle.cells_within_distance(actor, max(1, actor.normal_move_distance())))
        has_space = any(battle.can_place_unit(StandardCloneSummon(actor.player_id, actor), cell)
                        for cell in battle.neighbors(actor.position))
        return 43.0 if near and has_space else -40.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if not _present(target):
            return
        for status in list(actor.statuses):
            if isinstance(status, ReiMurderStepStatus):
                actor.remove_status(status, battle)
        actor.add_status(ReiMurderStepStatus(target.unit_id), source=actor)
        battle.log_public_event(f"{actor.name} 以{target.name}为杀人微步的距离参照。",
                                source=actor, target=target)


class ReiCrossingResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("穿敌重置撕裂", "真正穿过敌方单位后重置已使用的撕裂。")

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if owner is None or ctx.unit is not owner or len(ctx.path) < 2:
            return
        if not any(target.player_id != owner.player_id
                   for target, _ in battle.path_crossing_events(owner, ctx.path)):
            return
        rending = owner.skill_map().get("rending")
        if rending is not None and rending.uses_this_battle:
            rending.uses_this_battle = 0
            battle.log_public_event(f"{owner.name} 穿过敌人，撕裂次数重置。", source=owner, target=owner)


class ReiWoundedPierceTrait(Trait):
    def __init__(self) -> None:
        super().__init__("半血普攻破魔", "对当前生命不高于一半的敌方单位，普通攻击破魔。")

    def _applies(self, source: Unit | None, target: Unit, is_skill: bool) -> bool:
        return bool(source is self.owner and not is_skill and target.player_id != source.player_id
                    and target.current_hp <= target.max_health / 2)

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self._applies(ctx.actor, ctx.target, ctx.is_skill):
            ctx.ignore_shield = True

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self._applies(ctx.source, ctx.target, ctx.is_skill):
            ctx.ignore_shield = True
