"""R079 式: two branches of 心眼, delayed ultimate reset, and 视死之眼."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.army import is_army_soldier
from wujiang.tactical.engine.core import (
    ActionError, ActionMiss, Battle, HeroUnit, MoveContext, Position, QueuedAction, Skill,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import payload_position, payload_target_unit, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


class ShikiTrueSightTrait(Trait):
    def __init__(self) -> None:
        super().__init__("反隐", "己方可以选择隐身的敌方单位。")

    def reveals_stealth_to(self, battle: Battle, player_id: int, target: Unit) -> bool:
        return (_present(self.owner) and self.owner.player_id == player_id
                and target.player_id != player_id and _present(target))


class ShikiUltimateResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("第二己方回合重置大招", "真正击破敌方单位后，在此武将自己的第二个回合开始时重置所有已用大招。")
        self.pending_ally_turns: list[int] = []

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        owner = self.owner
        if (_present(owner) and source_unit_id == owner.unit_id
                and destroyed_unit.player_id != owner.player_id):
            self.pending_ally_turns.append(2)
            battle.log_public_event(f"{owner.name} 击破 {destroyed_unit.name}，第二个己方回合开始时重置大招。",
                                    source=owner, target=destroyed_unit)

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        owner = self.owner
        if not _present(owner) or active_unit is not owner or not self.pending_ally_turns:
            return
        self.pending_ally_turns = [remaining - 1 for remaining in self.pending_ally_turns]
        if not any(remaining <= 0 for remaining in self.pending_ally_turns):
            return
        self.pending_ally_turns = [remaining for remaining in self.pending_ally_turns if remaining > 0]
        reset: list[str] = []
        for skill in owner.skills:
            if skill.is_ultimate and skill.uses_this_battle:
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0
                reset.append(skill.name)
        if reset:
            battle.log_public_event(f"{owner.name} 重置大招：{'、'.join(reset)}。", source=owner)


class ShikiEyeSealStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("心眼封锁", "本英雄回合结束前不能使用技能，也不能获得新护盾。",
                         duration=1, tick_scope="any_turn_end")

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (True, "心眼封锁期间不能使用技能。") if actor is self.owner else (False, "")

    def allows_new_shields(self) -> bool:
        return False


class ShikiDeathEyeStatus(StatusEffect):
    provided_flags = frozenset({"cannot_normal_move", "cannot_attack"})

    def __init__(self) -> None:
        super().__init__("视死之眼", "两个本人轮不能自主移动、普攻或使用主动技能。",
                         duration=2, tick_scope="owner_turn_end")

    def bind(self, owner: Unit) -> "ShikiDeathEyeStatus":
        super().bind(owner)
        owner.cannot_normal_move = True
        owner.cannot_attack = True
        return self

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and (skill.timing == "active" or skill.is_displacement_skill):
            return True, "视死之眼期间不能使用主动技能或自主位移。"
        return False, ""

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is self.owner and not ctx.forced:
            ctx.cancelled = True
            ctx.reason = "视死之眼期间不能自主移动。"

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        for flag in self.provided_flags:
            setattr(owner, flag, any(
                flag in getattr(component, "provided_flags", ())
                or (getattr(component, "flag_name", None) == flag
                    and getattr(component, "value", True)
                    and getattr(component, "flag_active", True))
                for component in owner.iter_components() if component is not self))


class ShikiHeartEyeBase(Skill):
    is_ultimate = True
    requires_direct_unit_target_line = False
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    tendency_priority_rank = 2
    tendency_before_intent = True

    def __init__(self, code: str, name: str, description: str) -> None:
        super().__init__(code, name, description, max_uses_per_battle=1, target_mode="unit")

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.distance_between_units(actor, unit) <= actor.targeting_range()]

    def target_from_payload(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        target = payload_target_unit(battle, payload)
        if target not in self.targets(battle, actor):
            raise ActionError("心眼只能选择当前范内的可见单位。")
        return target

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if any(isinstance(skill, ShikiHeartEyeBase) and skill is not self
               and skill.uses_this_battle for skill in actor.skills):
            return False, "心眼的另一种选择已经使用。"
        if not self.targets(battle, actor):
            return False, "范内没有可选的心眼受体。"
        if payload and payload.get("target_unit_id"):
            try:
                self.target_from_payload(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        self.target_from_payload(battle, actor, payload or {})
        super().prepay_resources(battle, actor, payload)
        for skill in actor.skills:
            if isinstance(skill, ShikiHeartEyeBase) and skill is not self:
                skill.uses_this_battle = max(skill.uses_this_battle, 1)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for target in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(target)]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        target = self.target_from_payload(battle, actor, payload)
        return {"shiki_target_cells": positions_to_dict(battle.unit_cells(target)),
                "cannot_evade": True}

    def still_hits(self, battle: Battle, target: Unit, payload: dict[str, Any]) -> bool:
        raw = payload.get("shiki_target_cells") or []
        cells = {Position(int(cell["x"]), int(cell["y"])) for cell in raw}
        return _present(target) and bool(cells.intersection(battle.unit_cells(target)))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    @staticmethod
    def ai_control_target(battle: Battle, target: Unit) -> bool:
        return (battle.effect_recipient(target) is target and not target.direct_effects_blocked()
                and not target.skill_non_damage_effects_blocked())

    @staticmethod
    def ai_enemy_hero(battle: Battle, actor: Unit, target: Unit) -> bool:
        return (_present(target) and target.player_id != actor.player_id
                and isinstance(target, HeroUnit) and not target.is_summon
                and not target.is_clone and not is_army_soldier(target)
                and battle.effect_recipient(target) is target)

    @staticmethod
    def ai_followup_attackers(battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.current_turn_bundle_units(include_banished=False)
                if unit.player_id == actor.player_id and unit.can_take_turn_actions(battle)
                and not unit.cannot_attack and battle.basic_attack_resource_allowed(unit, {})[0]]

    @staticmethod
    def ai_followup_damage(battle: Battle, attacker: Unit, target: Unit) -> float:
        if (target.physical_immunity or target.direct_effects_blocked() or target.dodge_charges
                or not battle.attack_target_allowed(attacker, target)[0]):
            return 0.0
        damage = battle.damage_rule.calculate_damage(
            battle.basic_attack_preview_power(attacker), target.stat("defense"))
        return target.damage_fraction_after_limits(damage)


class ShikiHeartEyeMove(ShikiHeartEyeBase):
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("shiki_heart_eye_move", "心眼·移位",
                         "心眼二选一：本场一次；无伤破魔、不可回避、无视魔免，强制将范内单位移恰一格。")

    def destinations(self, battle: Battle, target: Unit) -> list[Position]:
        if target.position is None:
            return []
        offsets = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))
        return [cell for dx, dy in offsets if (cell := target.position.offset(dx, dy))
                and battle.can_place_unit(target, cell, ignore=target, mover=target)]

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in super().targets(battle, actor) if self.destinations(battle, unit)]

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> tuple[Unit, Position]:
        target = self.target_from_payload(battle, actor, payload)
        destination = payload_position(payload)
        if destination not in self.destinations(battle, target):
            raise ActionError("请选择目标相邻的一个完整合法落格。")
        return target, destination

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("target_unit_id") and "x" in payload and "y" in payload:
            try:
                self.selected(battle, actor, payload)
            except (ActionError, ValueError, TypeError, KeyError) as exc:
                return False, str(exc)
        return True, ""

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        target, destination = self.selected(battle, actor, payload)
        return {"shiki_target_cells": positions_to_dict(battle.unit_cells(target)),
                "shiki_destination": destination.to_dict(), "cannot_evade": True}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        if not self.still_hits(battle, target, payload):
            raise ActionMiss("心眼位移的原受体已经离开受影响格。")
        destination = payload_position(payload.get("shiki_destination") or payload)
        result = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                        is_hostile=target.player_id != actor.player_id,
                                        ignore_shield=True, ignore_magic_immunity=True,
                                        cannot_evade=True, resolve_defenses=False)
        if result.cancelled:
            return
        if target.player_id != actor.player_id and target.total_shields() > 0:
            target.consume_one_shield()
        if destination not in self.destinations(battle, target):
            raise ActionMiss("心眼指定的一格落点已失效。")
        battle.move_unit(target, destination, via_skill=True, forced=True, ignore_magic_immunity=True,
                         max_distance=1, exact_distance=1, tags={self.code})
        battle.record_skill_effect(target)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["destinations_by_target"] = {
            unit.unit_id: positions_to_dict(self.destinations(battle, unit))
            for unit in self.targets(battle, actor)}
        return result

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        attackers = self.ai_followup_attackers(battle, actor)
        if not attackers:
            return []
        reach = actor.targeting_range()
        can_close = actor in attackers and any(
            self.ai_enemy_hero(battle, actor, enemy) and not enemy.total_shields()
            and battle.distance_between_units(actor, enemy) <= reach + 1
            and not battle.attack_target_allowed(actor, enemy)[0]
            for enemy in battle.enemy_units(actor.player_id))
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id, "x": cell.x, "y": cell.y}
                for unit in super().targets(battle, actor)
                if (can_close if unit is actor else self.ai_enemy_hero(battle, actor, unit))
                for cell in self.destinations(battle, unit)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    @staticmethod
    def _can_walk_instead(battle: Battle, actor: Unit, destination: Position) -> bool:
        remaining = actor.remaining_normal_move_distance(battle)
        if remaining <= 0 or actor.cannot_move or actor.cannot_normal_move:
            return False
        try:
            path = battle.explicit_path(actor, [destination], max_distance=remaining, use_movement_cost=True)
        except ActionError:
            return False
        return (all(effect.can_use_normal_move(battle, actor)[0] for effect in battle.field_effects)
                and all(component.can_use_normal_move(battle, actor)[0]
                        and component.normal_move_path_allowed(battle, actor, path)
                        and component.normal_move_destination_allowed(battle, actor, destination)
                        for component in actor.iter_components()))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target, destination = self.selected(battle, actor, payload)
        except (ActionError, ValueError, TypeError, KeyError):
            return -1000.0
        if not self.ai_control_target(battle, target):
            return -1000.0
        attackers = self.ai_followup_attackers(battle, actor)
        if target is actor:
            if actor not in attackers or self._can_walk_instead(battle, actor, destination):
                return -1000.0
            pairs = ((actor, enemy) for enemy in battle.enemy_units(actor.player_id))
        else:
            pairs = ((ally, target) for ally in attackers)
        best = -1000.0
        for ally, enemy in pairs:
            if not self.ai_enemy_hero(battle, actor, enemy):
                continue
            if battle.distance_between_units(ally, enemy) > ally.targeting_range() + 1:
                continue
            # Moving an enemy consumes one of its shields. Moving Shiki does not.
            breaks_shield = target is enemy and enemy.total_shields() == 1
            if enemy.total_shields() and not breaks_shield:
                continue
            if not breaks_shield and battle.attack_target_allowed(ally, enemy)[0]:
                continue
            origin = target.position
            try:
                target.position = destination
                damage = self.ai_followup_damage(battle, ally, enemy)
            finally:
                target.position = origin
            if damage > 0 and damage >= enemy.current_hp:
                best = max(best, 130.0 + 40.0 * enemy.current_hp)
        return best

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class ShikiHeartEyeSeal(ShikiHeartEyeBase):
    tendency_priority_rank = 1

    def __init__(self) -> None:
        super().__init__("shiki_heart_eye_seal", "心眼·封锁",
                         "心眼二选一：本场一次；无伤破魔、不可回避、无视魔免，到当前回合结束禁技能与新护盾。")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        if not self.still_hits(battle, target, payload):
            raise ActionMiss("心眼封锁的原受体已经离开受影响格。")
        apply_piercing_status_effect(battle, actor, target, action_name=self.name,
                                     status=ShikiEyeSealStatus(), is_skill=True,
                                     tags={"skill", self.code}, ignore_magic_immunity=True,
                                     cannot_evade=True)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.player_id == actor.player_id:
            return -1000.0
        if (not self.ai_control_target(battle, target) or target.has_status("心眼封锁")
                or target.physical_immunity or target.cannot_use_skills):
            return -1000.0
        best = -45.0
        for ally in self.ai_followup_attackers(battle, actor):
            damage = self.ai_followup_damage(battle, ally, target)
            if damage <= 0:
                continue
            # Evaluate the defense the next attack would face. Heart Eye itself cannot be evaded.
            attack = QueuedAction("attack", ally.unit_id, "普攻", 1, {},
                                  target_unit_ids=[target.unit_id], target_cells=battle.unit_cells(target),
                                  source_player_id=ally.player_id, hostile=True)
            defenses = any((getattr(skill, "ai_reaction_shield", False) or skill.is_displacement_skill)
                           and skill.can_react_to(battle, target, attack)[0]
                           for skill in target.action_skills() if skill.is_reaction)
            shields = target.total_shields()
            if shields == 1 or (defenses and not shields):
                value = 90.0 + min(damage, target.current_hp) * 80.0
                if damage >= target.current_hp and self.ai_enemy_hero(battle, actor, target):
                    value += 110.0
                best = max(best, value)
        return best

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class ShikiDeathEyeSkill(Skill):
    requires_direct_unit_target_line = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("shiki_death_eye", "视死之眼",
                         "每两本人轮一次，范5无伤破魔；被击中单位两个本人轮不能移动、普攻或使用主动技能。",
                         cooldown_turns=2, target_mode="unit")

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 5

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.distance_between_units(actor, unit) <= 5]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "范5内没有可选受体。"
        if payload and payload.get("target_unit_id") not in {None, *(unit.unit_id for unit in self.targets(battle, actor))}:
            return False, "视死之眼只能选范5内的可见单位。"
        return True, ""

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        target = payload_target_unit(battle, payload)
        return {"shiki_target_cells": positions_to_dict(battle.unit_cells(target))}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        original = {Position(int(cell["x"]), int(cell["y"]))
                    for cell in payload.get("shiki_target_cells") or []}
        if not _present(target) or not original.intersection(battle.unit_cells(target)):
            raise ActionMiss("视死之眼的原受体已经离开受影响格。")
        apply_piercing_status_effect(battle, actor, target, action_name=self.name,
                                     status=ShikiDeathEyeStatus(), is_skill=True,
                                     tags={"skill", self.code}, ignore_magic_immunity=True,
                                     cannot_evade=False)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.player_id == actor.player_id:
            return -1000.0
        if target.has_status("视死之眼"):
            return -60.0
        blocked = target.total_shields() + max(0, target.dodge_charges)
        pressure = target.stat("attack") * 26.0 + target.stat("speed") * 13.0
        pressure += sum(17.0 for skill in target.skills if skill.timing == "active"
                        and skill.cooldown_remaining <= 0 and skill.mana_cost <= target.current_mana)
        return pressure * 1.5 - blocked * 28.0 - 35.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
