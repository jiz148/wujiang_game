"""R289 sword techniques, HP contracts, and the one-cell pain interaction."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, HealContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.masamune import ARC_DIRECTION_CHOICES, ArcAttackTrait


class MeteorArcAttackTrait(ArcAttackTrait):
    """Give all three AI routes a complete, area-valued direction choice."""

    def ai_basic_attack_variant_payload(
        self, battle: Battle, actor: Unit, snapshot: dict[str, Any],
    ) -> dict[str, Any] | None:
        if actor is not self.owner or actor.position is None or not actor.alive:
            return None
        best: tuple[float, dict[str, Any]] | None = None
        for code, _, _ in ARC_DIRECTION_CHOICES:
            payload = {"choice_code": code}
            enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                       if enemy.alive and enemy.position is not None
                       and self.valid_target_cells(battle, actor, enemy, code)
                       and battle.attack_target_allowed(actor, enemy, payload=payload)[0]]
            if not enemies:
                continue
            def damage(target: Unit) -> float:
                return min(target.current_hp, battle.damage_rule.calculate_damage(
                    actor.stat("attack"), target.stat("defense")))

            primary = max(enemies, key=lambda target: damage(target) - 0.2 * target.total_shields())
            cell = self.valid_target_cells(battle, actor, primary, code)[0]
            value = sum(max(0.0, damage(target) * 100.0 - target.total_shields() * 18.0)
                        for target in enemies)
            complete = {"type": "attack", "unit_id": actor.unit_id,
                        "target_unit_id": primary.unit_id, "choice_code": code,
                        "x": cell.x, "y": cell.y}
            if best is None or value > best[0]:
                best = value, complete
        return best[1] if best is not None else None


class MeteorPainResetTrait(Trait):
    """An actual HP change re-arms pain, but bars it until this hero's next turn."""

    def __init__(self) -> None:
        super().__init__("剑术。痛分重置", "本人血量变化时重置痛分；下次本人回合开始前不能使用。")
        self.pain_locked = False

    def on_owner_hp_changed(self, battle: Battle, previous: float, current: float) -> None:
        if self.owner is None or previous == current:
            return
        pain = self.owner.get_skill("meteor_equal_pain")
        if pain is not None:
            pain.uses_this_battle = 0
            pain.cooldown_remaining = 0
            self.pain_locked = True

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.pain_locked = False


class MeteorContractSkill(Skill):
    """Declare a percentage before the chain; multiply both current HP on hit."""
    public_option_text = "命中后，你和目标各自的当前血量都乘以 {choice}。"

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("meteor_contract", "剑术。契约",
                         "每2本人轮一次；选择当前范内单位及0%～100%，命中后双方当前血量立即乘该百分比。",
                         cooldown_turns=2, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if unit is not actor and unit.alive
                and not unit.banished and unit.position is not None
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    @staticmethod
    def percentage(payload: dict[str, Any]) -> int:
        # The board's option picker submits option_code. AI and older actions
        # can still supply choice_code or a numeric percentage (including 0).
        raw = payload.get("option_code", payload.get("choice_code", payload.get("percentage")))
        text = str(raw).removesuffix("%")
        try:
            value = int(text)
        except (TypeError, ValueError) as exc:
            raise ActionError("请选择0%～100%的契约百分比。") from exc
        if text != str(value) or not 0 <= value <= 100:
            raise ActionError("契约百分比必须是0%～100%的整数。")
        return value

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "当前范内没有契约对象。"
        if payload and any(key in payload for key in ("target_unit_id", "option_code", "choice_code", "percentage")):
            if battle.units.get(str(payload.get("target_unit_id") or "")) not in targets:
                return False, "契约对象不在当前范内。"
            try:
                self.percentage(payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for unit in targets for cell in battle.unit_cells(unit)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": True,
                              "prompt": "先选契约百分比，再点当前范内目标。",
                              "options": [{"code": str(value), "label": f"{value}%"}
                                          for value in range(101)]}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "choice_code": str(percent)}
                for target in self.targets(battle, actor) for percent in (0, 25, 50, 75, 100)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        try:
            rate = self.percentage(payload) / 100.0
        except ActionError:
            return -1000.0
        if target.player_id != actor.player_id and target.magic_immunity:
            return -1000.0
        self_loss = actor.current_hp * (1.0 - rate)
        target_loss = target.current_hp * (1.0 - rate)
        if target.player_id == actor.player_id:
            return -self_loss * 130.0 - target_loss * 130.0 - 10.0
        if rate == 0:
            return -1000.0 if actor.current_hp > 0 else 0.0
        return target_loss * 115.0 - self_loss * 105.0 - 18.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return
        recipient = battle.effect_recipient(target)
        checked = battle.validate_target(
            actor, recipient, action_name=self.name, is_skill=True,
            is_hostile=recipient.player_id != actor.player_id,
            record_effect_on_validation=False, tags={"skill", self.code})
        if checked.cancelled:
            battle.log_public_event(checked.reason, source=actor, target=recipient)
            return
        if battle.destroy_clone_for_skill_effect(checked.target, source=actor, action_name=self.name):
            return
        percent = self.percentage(payload)
        rate = percent / 100.0
        before_actor, before_target = actor.current_hp, checked.target.current_hp
        actor.current_hp = round(min(actor.max_health, before_actor * rate), 4)
        if not any(component.multiply_current_hp(battle, checked.target, rate)
                   for component in checked.target.iter_components()):
            checked.target.current_hp = round(min(checked.target.max_health, before_target * rate), 4)
        if actor.current_hp <= 0:
            actor.alive = False
        if checked.target.current_hp <= 0:
            checked.target.alive = False
        battle.record_skill_effect(checked.target)
        battle.log_public_event(
            f"{actor.name} 契约{percent}%：双方血量 {before_actor:g}→{actor.current_hp:g}、"
            f"{before_target:g}→{checked.target.current_hp:g}。",
            source=actor, target=checked.target)
        if not actor.alive or not checked.target.alive:
            battle.cleanup_dead_units()


class MeteorSwallowSkill(Skill):
    """A single-target attack-effect skill with an extra free attack-funded use."""

    public_option_effects = {
        "paid": "消耗 1 魔，保留普攻机会。攻 2，破魔且无法回避。",
        "free": "舍弃 1 次普攻机会，额外免费施放 1 次。攻 2，破魔且无法回避。",
    }

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("meteor_swallow", "秘剑。燕反",
                         "按攻2结算，单目标破魔且无法回避；费1魔，或每本人轮舍弃一次普通攻击机会免费额外使用一次。",
                         mana_cost=1, target_mode="enemy")
        self.free_used_turn_number = -1

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if unit.alive and not unit.banished and unit.position is not None
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    @staticmethod
    def is_free(payload: dict[str, Any] | None) -> bool:
        if payload and "option_code" in payload:
            return payload["option_code"] == "free"
        return bool(payload and (payload.get("free_attack") or payload.get("choice_code") == "free"))

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self.is_free(payload) or (payload is None and actor.attacks_used < actor.attack_actions_per_turn()
                                               and self.free_used_turn_number != battle.turn_number) else 1.0

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.cannot_attack:
            return False, "燕反被视为普通攻击，当前不能攻击。"
        if payload and "option_code" in payload and payload["option_code"] not in ("paid", "free"):
            return False, "请选择付魔或舍弃一次普攻。"
        if not self.targets(battle, actor):
            return False, "当前范内没有燕反目标。"
        if payload and payload.get("target_unit_id"):
            if battle.units.get(str(payload["target_unit_id"])) not in self.targets(battle, actor):
                return False, "燕反目标不在当前范内。"
        if self.is_free(payload):
            if self.free_used_turn_number == battle.turn_number:
                return False, "本本人轮已用过免费燕反。"
            if actor.attacks_used >= actor.attack_actions_per_turn():
                return False, "本本人轮没有可舍弃的普通攻击机会。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        options = []
        if actor.can_pay_mana(self.mana_cost_for_payload(
                battle, actor, {"choice_code": "paid"})):
            options.append({"code": "paid", "label": "付1魔"})
        if (self.free_used_turn_number != battle.turn_number
                and actor.attacks_used < actor.attack_actions_per_turn()):
            options.append({"code": "free", "label": "舍弃一次普攻免费"})
        return {"cells": positions_to_dict(cell for unit in targets for cell in battle.unit_cells(unit)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": True,
                              "prompt": "选择付1魔或舍弃一次普通攻击，再点一名敌人。",
                              "options": options}}

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {**super().queued_payload_metadata(battle, actor, payload),
                "origin_action_type": "attack", "ignore_shield": True,
                "cannot_evade": True}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "choice_code": mode,
                 "free_attack": mode == "free"}
                for target in self.targets(battle, actor) for mode in ("free", "paid")
                if self.can_use(battle, actor, {"target_unit_id": target.unit_id,
                                                "free_attack": mode == "free"})[0]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        if target.physical_immunity:
            return -1000.0
        damage = min(target.current_hp, battle.damage_rule.calculate_damage(2, target.stat("defense")))
        free_cost = 75.0 if self.is_free(payload) else 0.0
        return damage * 100.0 + 18.0 * min(1, target.total_shields()) - free_cost - (
            22.0 if not self.is_free(payload) else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        super().prepay_resources(battle, actor, payload)
        if self.is_free(payload):
            self.uses_this_turn = max(0, self.uses_this_turn - 1)
            actor.attacks_used += 1
            self.free_used_turn_number = battle.turn_number

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return
        attack_payload = {"target_unit_id": target.unit_id, "attack_cost": 0,
                          "ignore_shield": True, "cannot_evade": True,
                          "reaction_attack": True}
        if not battle.basic_attack_resolution_allowed(actor, attack_payload):
            actor.consume_attack_attempt_buffs(battle)
            actor.notify_basic_attack_finished(battle, attack_payload, [], missed=True)
            return
        ctx = battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=2.0,
            is_skill=False, action_name=self.name, ignore_shield=True,
            cannot_evade=True, tags={"attack", "basic_attack", self.code},
        ))
        actor.notify_basic_attack_finished(battle, attack_payload, [ctx],
                                           missed=ctx.cancelled)


class MeteorRefreshSkill(Skill):
    """A once-per-battle reset that never resets itself."""

    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("meteor_refresh", "剑术。刷新",
                         "大招：自身血、魔回满，并重置除此技能外的自身大招。",
                         max_uses_per_battle=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        missing_hp = max(0.0, actor.max_health - actor.current_hp)
        missing_mana = max(0.0, actor.max_mana() - actor.current_mana)
        resettable = sum(1 for skill in actor.skills if skill is not self and skill.is_ultimate
                         and (skill.uses_this_battle or skill.cooldown_remaining))
        if missing_hp < 0.5 and missing_mana < 0.5 and not resettable:
            return -1000.0
        return missing_hp * 115.0 + missing_mana * 30.0 + resettable * 75.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        healed = battle.heal(HealContext(
            source=actor, target=actor,
            amount=max(0.0, actor.max_health - actor.current_hp),
            action_name=self.name, tags={"skill"},
        ))
        if not actor.alive:
            return
        mana = actor.gain_mana(max(0.0, actor.max_mana() - actor.current_mana))
        if not actor.alive:
            return
        reset = []
        for skill in actor.skills:
            if skill is self or not skill.is_ultimate:
                continue
            if skill.uses_this_battle or skill.cooldown_remaining:
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0
                reset.append(skill.name)
        battle.log_public_event(
            f"{actor.name} 使用剑术。刷新：恢复{healed.actual_heal:g}血、{mana:g}魔，"
            f"重置大招{('、'.join(reset) if reset else '无')}。", source=actor,
        )


class MeteorEqualPainSkill(Skill):
    """Set the two current HP values to their mean after a piercing skill hit."""

    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("meteor_equal_pain", "剑术。痛分",
                         "随时使用；破魔；命中后双方现血各变为原两值平均，不超过各自血上限。",
                         max_uses_per_battle=1, target_mode="unit", timing="instant")

    @staticmethod
    def cell_health(battle: Battle, unit: Unit) -> list[dict[str, float]] | None:
        return next((data for component in unit.iter_components()
                     if (data := component.public_cell_health(battle)) is not None), None)

    def target_cells(self, battle: Battle, target: Unit) -> list[Position]:
        health = self.cell_health(battle, target)
        if health is not None:
            return [Position(int(row["x"]), int(row["y"])) for row in health]
        return battle.unit_cells(target)[:1]

    def selected_cell(self, battle: Battle, target: Unit,
                      payload: dict[str, Any]) -> Position | None:
        if self.cell_health(battle, target) is None:
            return None
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError):
            return None
        return cell if cell in self.target_cells(battle, target) else None

    def pain_locked(self, actor: Unit) -> bool:
        return any(isinstance(component, MeteorPainResetTrait) and component.pain_locked
                   for component in actor.iter_components())

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if unit is not actor and unit.alive and not unit.banished
                and unit.position is not None
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(
                    actor, unit, actor.targeting_range())]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if self.pain_locked(actor):
            return False, "本人的血量变化后，痛分需等到下次本人回合开始。"
        targets = self.targets(battle, actor)
        if not targets:
            return False, "当前范内没有痛分对象。"
        if payload and payload.get("target_unit_id"):
            target = battle.units.get(str(payload["target_unit_id"]))
            if target not in targets:
                return False, "痛分对象不在当前范内。"
            if self.cell_health(battle, target) is not None and self.selected_cell(battle, target, payload) is None:
                return False, "痛分需要在声明时选一格身体。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        result = {"cells": positions_to_dict(cell for unit in targets
                                              for cell in self.target_cells(battle, unit)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}
        if any(self.cell_health(battle, unit) is not None for unit in targets):
            result["selection"] = {"mode": "unit_cell", "target_key": "target_unit_id",
                                   "candidates": [{"id": unit.unit_id,
                                                   "cells": positions_to_dict(self.target_cells(battle, unit))}
                                                  for unit in targets]}
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target is None:
            return []
        cell = self.selected_cell(battle, target, payload)
        return [cell] if cell is not None else []

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "target_unit_id": target.unit_id,
                 **({"x": cell.x, "y": cell.y} if self.cell_health(battle, target) is not None else {})}
                for target in self.targets(battle, actor)
                for cell in self.target_cells(battle, target)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        cell_health = self.cell_health(battle, target)
        selected_cell = self.selected_cell(battle, target, payload)
        if cell_health is not None and selected_cell is None:
            return -1000.0
        if target.player_id != actor.player_id and (target.magic_immunity or target.dodge_charges):
            return -1000.0
        target_hp = (next(row["hp"] for row in cell_health
                          if int(row["x"]) == selected_cell.x and int(row["y"]) == selected_cell.y)
                     if cell_health is not None else target.current_hp)
        target_max = 1.0 if cell_health is not None else target.max_health
        mean = (actor.current_hp + target_hp) / 2.0
        own_change = min(actor.max_health, mean) - actor.current_hp
        other_change = min(target_max, mean) - target_hp
        if abs(own_change) < 0.001 and abs(other_change) < 0.001:
            return -1000.0
        if target.player_id != actor.player_id:
            return own_change * 115.0 - other_change * 130.0 - 18.0
        return own_change * 95.0 + other_change * 135.0 - 22.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            battle.log_public_event(f"{actor.name} 的痛分对象已离开有效范围。", source=actor)
            return
        recipient = battle.effect_recipient(target)
        selected_cell = self.selected_cell(battle, recipient, payload)
        if self.cell_health(battle, recipient) is not None and selected_cell is None:
            battle.log_public_event(f"{recipient.name} 所选身体格已不存在。", source=actor, target=recipient)
            return
        hostile = recipient.player_id != actor.player_id
        checked = battle.validate_target(
            actor, recipient, action_name=self.name, is_skill=True,
            is_hostile=hostile, ignore_shield=True, resolve_defenses=False,
            record_effect_on_validation=False, tags={"skill", "piercing", self.code})
        if checked.cancelled:
            battle.log_public_event(checked.reason, source=actor, target=recipient)
            return
        recipient = checked.target
        if hostile and recipient.total_shields() > 0:
            recipient.consume_one_shield()
            battle.log_public_event(f"{recipient.name} 的1层护盾被痛分贯穿并打碎。",
                                    source=actor, target=recipient)
        if hostile and recipient.dodge_charges > 0 and not checked.cannot_evade:
            recipient.dodge_charges -= 1
            battle.log_public_event(f"{recipient.name} 闪避了痛分。", source=actor, target=recipient)
            return
        if battle.destroy_clone_for_skill_effect(recipient, source=actor, action_name=self.name):
            return
        cell_data = self.cell_health(battle, recipient)
        before_actor = actor.current_hp
        before_target = (next(row["hp"] for row in cell_data
                              if int(row["x"]) == selected_cell.x and int(row["y"]) == selected_cell.y)
                         if cell_data is not None else recipient.current_hp)
        mean = round((before_actor + before_target) / 2.0, 4)
        actor.current_hp = min(actor.max_health, mean)
        if selected_cell is not None:
            next((component.set_cell_current_hp(battle, recipient, selected_cell, mean)
                  for component in recipient.iter_components()
                  if component.public_cell_health(battle) is not None), None)
            new_target_hp = min(1.0, mean)
        else:
            recipient.current_hp = min(recipient.max_health, mean)
            new_target_hp = recipient.current_hp
        battle.record_skill_effect(actor)
        battle.record_skill_effect(recipient)
        battle.log_public_event(
            f"{actor.name} 的血 {before_actor:g}→{actor.current_hp:g}，"
            f"{recipient.name} 的血 {before_target:g}→{new_target_hp:g}。",
            source=actor, target=recipient,
        )
