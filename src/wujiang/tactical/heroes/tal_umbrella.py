"""R057 污浊之伞。塔尔: mobile speed inversion and its two stances."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill,
    StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class TalCorruptField(BattleFieldEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("污浊之伞", "随塔尔移动的21×21区域：双方速变为至少1的6−原速，隐身无效。")
        self.source_unit_id = source_unit_id

    def source(self, battle: Battle) -> Unit | None:
        owner = battle.units.get(self.source_unit_id)
        return owner if _present(owner) and not owner.innate_traits_suppressed() else None

    def affected_cells(self, battle: Battle) -> list[Position]:
        owner = self.source(battle)
        return square_around_cells(battle, battle.unit_cells(owner), 10) if owner is not None else []

    def covers(self, battle: Battle, unit: Unit) -> bool:
        owner = self.source(battle)
        if owner is None or not _present(unit):
            return False
        return any(abs(source.x - cell.x) <= 10 and abs(source.y - cell.y) <= 10
                   for source in battle.unit_cells(owner) for cell in battle.unit_cells(unit))

    def modify_unit_stat(self, battle: Battle, unit: Unit, stat_name: str, value: float) -> float:
        return max(1.0, 6.0 - value) if stat_name == "speed" and self.covers(battle, unit) else value

    def clear_hidden(self, battle: Battle) -> None:
        for unit in battle.all_units():
            if not self.covers(battle, unit):
                continue
            for status in list(unit.statuses):
                if status.name == "隐身":
                    unit.remove_status(status, battle)
                    battle.log_public_event(f"{unit.name} 进入污浊之伞，隐身失效。", target=unit)

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        if not ctx.cancelled:
            self.clear_hidden(battle)

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        self.clear_hidden(battle)

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if self.covers(battle, actor) and skill.code == "stealth":
            return True, "污浊之伞范围内隐身无效。"
        return False, ""


class TalFieldTrait(Trait):
    def __init__(self) -> None:
        super().__init__("污浊之伞", "本人周围21×21双方速变为max(1,6−原速)，隐身无效。")

    def field(self, battle: Battle) -> TalCorruptField | None:
        owner = self.owner
        return next((effect for effect in battle.field_effects
                     if isinstance(effect, TalCorruptField)
                     and owner is not None and effect.source_unit_id == owner.unit_id), None)

    def on_enter_battle(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or self.field(battle) is not None:
            return
        effect = TalCorruptField(owner.unit_id)
        battle.add_field_effect(effect, source=owner)
        effect.clear_hidden(battle)

    def on_owner_removed(self, battle: Battle) -> None:
        effect = self.field(battle)
        if effect is not None:
            battle.remove_field_effect(effect)


class TalRevealTrait(Trait):
    def __init__(self) -> None:
        super().__init__("污浊反隐", "周围21×21范围内双方隐身无效。")

    def reveals_stealth_to(self, battle: Battle, player_id: int, target: Unit) -> bool:
        owner = self.owner
        if owner is None:
            return False
        effect = next((item for item in battle.field_effects
                       if isinstance(item, TalCorruptField)
                       and item.source_unit_id == owner.unit_id), None)
        return effect is not None and effect.covers(battle, target)


class SilentStepCharge(StatusEffect):
    def __init__(self) -> None:
        super().__init__("静步突袭", "本轮下一次普通攻击破魔且不可回避。",
                         duration=1, tick_scope="owner_turn_end")

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"ignore_shield": True, "cannot_evade": True} if actor is self.owner else {}

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.actor is self.owner and not ctx.is_skill:
            ctx.ignore_shield = True
            ctx.cannot_evade = True

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and not ctx.is_skill and "attack" in ctx.tags:
            ctx.ignore_shield = True
            ctx.cannot_evade = True

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is self.owner:
            actor.remove_status(self, battle)


class SilentStepSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("silent_step", "静步",
                         "每本人轮一次；消耗一次普通移动机会，移动至多3格，本轮下一次普攻破魔且不可回避；"
                         "此后若本轮不再攻技，下轮逐段1/2概率免普攻或技能伤害。",
                         max_uses_per_turn=1, target_mode="cell")

    def landings(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor) or actor.cannot_move or actor.cannot_normal_move:
            return []
        if actor.normal_move_actions_used >= actor.normal_move_actions_per_turn():
            return []
        return [cell for cell in battle.reachable_positions(actor, max_distance=3)
                if cell != actor.position]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.landings(battle, actor)
        if not cells:
            return False, "静步没有可用的普通移动机会或落格。"
        if payload and ("x" in payload or "y" in payload):
            try:
                if payload_position(payload) not in cells:
                    return False, "静步落格不合法。"
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.landings(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.landings(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except ActionError:
            return -1000.0
        if cell not in self.landings(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies:
            return -1000.0
        nearest = min(battle.unit_distance_to_cell(unit, cell) for unit in enemies)
        attack_ready = actor.attacks_used < actor.attack_actions_per_turn()
        return (112.0 if attack_ready and nearest <= actor.targeting_range() else
                25.0 - 8.0 * nearest)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destination = payload_position(payload)
        if destination not in self.landings(battle, actor):
            raise ActionError("静步落格已不合法。")
        battle.move_unit(actor, destination, via_skill=True, max_distance=3,
                         tags={self.code})
        actor.normal_move_actions_used += 1
        actor.move_used = True
        actor.add_status(SilentStepCharge(), source=actor)
        battle.log_public_event(f"{actor.name} 静步移动，下一次普通攻击破魔且不可回避。", source=actor)


class TalQuietGuard(StatusEffect):
    def __init__(self, granted_turn: int) -> None:
        super().__init__("静步静守", "下一本人轮受到普攻或技能伤害时，每段有1/2概率不承受。")
        self.granted_turn = granted_turn

    def on_final_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.target is self.owner and (ctx.is_skill or "attack" in ctx.tags)
                and not ctx.from_field_effect):
            ctx.complete_block_chance = 1.0 - (1.0 - ctx.complete_block_chance) * 0.5
            ctx.complete_block_label = "静步静守"

    def on_owner_turn_end(self, battle: Battle) -> None:
        if battle.turn_number > self.granted_turn and self.owner is not None:
            self.owner.remove_status(self, battle)


class TalQuietGuardTrait(Trait):
    def __init__(self) -> None:
        super().__init__("静步静守", "静步后若本轮不再普攻或使用其他技能，下一轮逐段有1/2概率免普攻或技能伤害。")

    def on_owner_turn_end(self, battle: Battle) -> None:
        owner = self.owner
        if not _present(owner):
            return
        actions = owner.actions_taken_this_turn
        if ("skill:silent_step" not in actions
                or any(action == "attack" or (action.startswith("skill:")
                                               and action != "skill:silent_step")
                       for action in actions)):
            return
        owner.add_status(TalQuietGuard(battle.turn_number), source=owner)
        battle.log_public_event(f"{owner.name} 静步后没有再攻击或施技，下一轮获得静守。", source=owner)


class TalRedemptionStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("救赎", "攻−3；其他单位不能对本人施技，也不能连锁本人的普攻或技能。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value - 3 if stat_name == "attack" else value

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.target is self.owner and ctx.actor is not self.owner and ctx.is_skill:
            ctx.cancelled = True
            ctx.reason = "救赎使其他单位无法对塔尔使用技能。"

    def blocks_target_reaction(self, battle: Battle, reactor: Unit, queued_action: Any) -> bool:
        return (self.owner is not None and queued_action.actor_id == self.owner.unit_id
                and queued_action.action_type in {"attack", "skill"}
                and reactor is not self.owner)


class TalRedemptionSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("tal_redemption", "救赎",
                         "本场一次；永久攻−3，其他单位不能对本人施技，也不能连锁本人的攻技。",
                         max_uses_per_battle=1, target_mode="self")

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.has_status("救赎"):
            return -1000.0
        threats = sum(1 for enemy in battle.enemy_units(actor.player_id)
                      if _present(enemy) and battle.distance_between_units(actor, enemy) <=
                      max(2, enemy.targeting_range()))
        return (100.0 if actor.current_hp <= 0.5 else 20.0) + threats * 12.0 - 42.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(TalRedemptionStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 发动救赎，攻−3并封锁对本人的技能与攻技连锁。", source=actor)
