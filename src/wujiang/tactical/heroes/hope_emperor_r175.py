"""R175 Hope Emperor: point sword, reactive shield and two-stage ascension."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, HealContext, MoveContext, Position, QueuedAction, Skill, StatusEffect, Unit
from wujiang.tactical.heroes.common import MultiTargetChainShieldSkill, positions_to_dict
from wujiang.tactical.heroes.mechanics.fusion_rush import FusionCircleAttackTrait
from wujiang.tactical.heroes.mechanics.li import AttackLifeStealTrait
from wujiang.tactical.heroes.mechanics.mana_point_cost import ManaPointCostSkill
from wujiang.tactical.heroes.mechanics.mana_recovery import NaturalManaRecoveryTrait


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _ring(battle: Battle, actor: Unit) -> list[Position]:
    body = set(battle.unit_cells(actor))
    return sorted({cell for origin in body for cell in battle.neighbors(origin)
                   if cell not in body}, key=lambda cell: (cell.y, cell.x))


def _resolve_victory_sword(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("hope_victory_target_id") or ""))
    if (not _present(actor) or not _present(target) or target is actor
            or battle.distance_between_units(actor, target) > 1):
        return
    battle.log_public_event(f"{actor.name} 的必胜之剑影响 {target.name}。",
                            source=actor, target=target)
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"),
        is_skill=True, action_name="必胜之剑", tags={"skill", "hope_victory_sword", "lightning"},
    ))


class HopeVictorySwordSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hope_victory_sword", "必胜之剑",
                         "每本人回合一次，不费魔；魔力点+1、魔+1，并以当前攻伤害身体周围一周双方单位。",
                         max_uses_per_turn=1, target_mode="self")

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return _ring(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        ids = payload.get("hope_victory_target_ids")
        if isinstance(ids, list):
            return [unit for unit_id in ids if _present(unit := battle.units.get(str(unit_id)))]
        return [unit for unit in battle.effect_units_at_cells(_ring(battle, actor)) if unit is not actor]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"hope_victory_target_ids": [unit.unit_id for unit in
                                             self.get_target_units_for_payload(battle, actor, payload)]}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = _ring(battle, actor)
        targets = [unit for unit in self.get_target_units_for_payload(battle, actor, {})
                   if unit.player_id == actor.player_id
                   or battle.unit_can_be_selected(unit, actor=actor)[0]]
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        score = (10.0 if actor.mana_points < 10 else 0.0)
        score += 12.0 if actor.current_mana < actor.max_mana() else 0.0
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target.magic_immunity or target.total_shields() > 0:
                impact = 6.0 if target.total_shields() > 0 and not target.magic_immunity else 0.0
            else:
                impact = min(target.current_hp, battle.damage_rule.calculate_damage(
                    actor.stat("attack"), target.stat("defense"))) * 100.0
            if target.player_id != actor.player_id:
                if battle.unit_can_be_selected(target, actor=actor)[0]:
                    score += impact
            else:
                score -= impact * 1.5
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        gained_points = actor.gain_mana_points(1)
        gained_mana = actor.gain_mana(1)
        battle.log_public_event(
            f"{actor.name} 使用必胜之剑，魔力点+{gained_points:g}、魔+{gained_mana:g}。",
            source=actor,
        )
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target is actor:
                continue
            battle.queue_skill_effect_action(
                actor=actor, display_name="必胜之剑", effect_code="hope_victory_sword",
                payload={"hope_victory_target_id": target.unit_id},
                target_units=[target], include_cell_units=False,
                hostile=target.player_id != actor.player_id,
                effect_resolver=_resolve_victory_sword,
            )


class HopeStrangeShieldSkill(ManaPointCostSkill, MultiTargetChainShieldSkill):
    """One point protects every threatened ally within the owner's 5x5 area."""

    ai_reaction_shield = True
    ai_paid_reaction_shield = False
    ai_owned_reaction_only = True

    def __init__(self) -> None:
        super().__init__("hope_strange_shield", "奇异盾",
                         "被动连锁：固定消耗1魔力点；周围5×5内本次受影响的所有友军各获一层本次行动临时盾。",
                         mana_point_cost=1, timing="passive", target_mode="ally")

    def ally_targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        body = battle.unit_cells(actor)
        return [unit for unit in battle.effect_units(battle.player_units(actor.player_id))
                if _present(unit) and unit.can_gain_new_shields()
                and not unit.skill_non_damage_effects_blocked()
                and any(max(abs(cell.x - other.x), abs(cell.y - other.y)) <= 2
                        for cell in body for other in battle.unit_cells(unit))]

    def affordable_target_limit(self, battle: Battle, actor: Unit,
                                queued_action: QueuedAction | None = None) -> int:
        return 99 if actor.mana_points >= 1 else 0

    def chosen_targets(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Unit]:
        queued = battle.pending_chain.queued_action if battle.pending_chain is not None else None
        return self.selectable_targets(battle, actor, queued) if queued is not None else []

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.source_player_id == actor.player_id:
            return False, "只能对敌方动作连锁。"
        if not self.selectable_targets(battle, actor, queued_action):
            return False, "周围5×5内没有本次受影响的己方单位。"
        return True, ""

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: QueuedAction) -> dict[str, Any]:
        targets = self.selectable_targets(battle, actor, queued_action)
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def ai_reaction_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        targets = self.selectable_targets(context.battle, context.actor, context.queued_action)
        return [{**context.base_payload,
                 "target_unit_ids": [unit.unit_id for unit in targets]}] if targets else []

    def ai_reaction_score(self, context: Any) -> float:
        targets = self.selectable_targets(context.battle, context.actor, context.queued_action)
        prevention = sum(context.remaining_loss(unit) for unit in targets)
        reserve = 12.0 if context.actor.mana_points <= 10 else 0.0
        return prevention - 18.0 - reserve if prevention > 0 else -1000.0

    def ai_lightweight_reaction_score(self, battle: Battle, actor: Unit,
                                      queued_action: QueuedAction,
                                      payload: dict[str, Any]) -> float:
        targets = self.selectable_targets(battle, actor, queued_action)
        if not targets:
            return -1000.0
        return sum(35.0 if unit.current_hp <= 2 else 18.0 for unit in targets) - (
            25.0 if actor.mana_points <= 10 else 12.0)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("奇异盾只能通过连锁使用。")

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        targets = self.selectable_targets(battle, actor, queued_action,
                                          ignore_existing_shields=True)
        self.apply_shields(battle, actor, targets)


class HopeUltimateForm(StatusEffect):
    """The first permanent form retains its components through the final form."""

    def __init__(self) -> None:
        super().__init__("究级霍普形态", "攻守速各+2；魔免、自然回魔、普攻吸血、普攻外邻一周。")
        self.circle_attack = FusionCircleAttackTrait()
        self.life_steal = AttackLifeStealTrait()
        self.mana_recovery = NaturalManaRecoveryTrait()

    def bind(self, owner: Unit) -> "HopeUltimateForm":
        super().bind(owner)
        for component in self.provided_components():
            component.bind(owner)
        return self

    def provided_components(self) -> tuple[FusionCircleAttackTrait, AttackLifeStealTrait,
                                           NaturalManaRecoveryTrait]:
        return self.circle_attack, self.life_steal, self.mana_recovery

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 2 if stat_name in {"attack", "defense", "speed"} else value

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None and self.owner.name == "希望皇。究极霍普":
            self.owner.name = "希望皇。霍普"


class HopeUltimateSkill(ManaPointCostSkill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hope_ultimate", "究级霍普",
                         "本场一次；消耗10魔力点，攻守速各+2并获得魔免、自然回魔、普攻吸血与攻击一周。",
                         mana_point_cost=10, max_uses_per_battle=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.has_status("究级霍普形态"):
            return False, "已进入究级霍普形态。"
        return True, ""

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
        if actor.has_status("究级霍普形态") or actor.mana_points < 10:
            return -1000.0
        visible_enemies = [unit for unit in battle.enemy_units(actor.player_id)
                           if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        if not visible_enemies:
            return -1000.0
        return 145.0 + (28.0 if actor.current_hp < actor.max_health else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        battle, actor = context.battle, context.actor
        value = self.ai_payload_value(battle, actor, context.payload)
        if value <= 0 or actor.cannot_attack or actor.attacks_used >= actor.attack_actions_per_turn():
            return value
        targets = [target for target in battle.effect_units_at_cells(_ring(battle, actor))
                   if target.player_id != actor.player_id and battle.unit_can_be_selected(target, actor=actor)[0]
                   and not target.physical_immunity and not target.total_shields()]
        damage = battle.damage_rule.calculate_damage
        power = actor.stat("attack")
        if len(targets) > 1 or any(damage(power + 2, target.stat("defense")) > damage(power, target.stat("defense"))
                                  for target in targets):
            # Transforming leaves the attack available and visibly expands or strengthens it.
            return max(value, context.best_attack_score() + 1.0)
        return value

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(HopeUltimateForm(), source=actor)
        actor.name = "希望皇。究极霍普"
        battle.log_public_event(f"{actor.name} 消耗10魔力点进入究级霍普形态。",
                                source=actor, target=actor)


class HopeFlashTurn(StatusEffect):
    def __init__(self) -> None:
        super().__init__("霍普闪光增幅", "本轮普通攻击和普通移动次数各+1。",
                         duration=1, tick_scope="owner_turn_end")

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + 1

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        return value + 1


class HopeLightningMark(StatusEffect):
    def __init__(self) -> None:
        super().__init__("电光计数点", "五枚可施放电光皇。霍普。")


class HopeFlashSkill(ManaPointCostSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hope_flash", "霍普闪光",
                         "仅希望皇。究极霍普可用；消耗2魔力点，本轮攻/移次数各+1并放一枚电光计数点。",
                         mana_point_cost=2, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.name != "希望皇。究极霍普":
            return False, "仅希望皇。究极霍普可使用。"
        return True, ""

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
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        attack_ready = actor.attacks_used < actor.attack_actions_per_turn() + 1
        proximity = any(battle.distance_between_units(actor, unit) <= actor.targeting_range()
                        for unit in enemies)
        marks = sum(isinstance(status, HopeLightningMark) for status in actor.statuses)
        return (32.0 if attack_ready and proximity else 10.0) + (
            25.0 if marks < 5 else 0.0) - (15.0 if not enemies else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(HopeFlashTurn(), source=actor)
        actor.add_status(HopeLightningMark(), source=actor)
        battle.log_public_event(f"{actor.name} 施放霍普闪光，获得1枚电光计数点。",
                                source=actor, target=actor)


class HopeLightningEmperorForm(StatusEffect):
    """Permanent speed-based move count and chainable life-stealing pass-through."""

    def __init__(self) -> None:
        super().__init__("电光皇形态", "每本人轮普通移动次数等于速，可穿人并对经过的敌人造成吸血伤害。")

    def bind(self, owner: Unit) -> "HopeLightningEmperorForm":
        super().bind(owner)
        owner.ignore_units_while_moving = True
        return self

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.ignore_units_while_moving = False
            if self.owner.name == "电光皇。霍普":
                self.owner.name = ("希望皇。究极霍普" if self.owner.has_status("究级霍普形态")
                                   else "希望皇。霍普")

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        owner = self.owner
        return int(owner.stat("speed")) if owner is not None else value

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if owner is None or ctx.unit is not owner or not owner.alive:
            return
        for target, cell in battle.path_crossing_events(owner, ctx.path[:-1]):
            battle.queue_skill_effect_action(
                actor=owner, display_name="电光皇穿人", effect_code="hope_lightning_pass",
                payload={"refresh_cell_targets": True, "pass_through_damage": True}, target_units=[target],
                target_cells=[cell], include_cell_units=False,
                hostile=target.player_id != owner.player_id, effect_resolver=self._resolve_pass,
            )

    def ai_normal_move_candidate_score(self, battle: Battle, destination: Position,
                                       profile: Any, score: float, shared: Any) -> float:
        owner = self.owner
        if owner is None or owner.position is None:
            return score
        remaining = owner.remaining_normal_move_distance(battle)
        if remaining < 2 or not any(
            battle.distance_between_units(owner, unit) < remaining
            for unit in battle.all_units() if unit is not owner and _present(unit)
            and (unit.player_id == owner.player_id or not unit.is_stealthed())
        ):
            return score
        path = battle.find_path(owner, destination, max_distance=remaining, use_movement_cost=True)
        if battle.path_crossing_units(owner, path[:-1]):
            return score + shared.zero_path_effect_score(battle, owner, path)
        return score

    @staticmethod
    def _resolve_pass(battle: Battle, owner: Unit, queued: QueuedAction) -> None:
        for target_id in queued.target_unit_ids:
            target = battle.units.get(target_id)
            if (not _present(owner) or not _present(target) or target is owner
                    or not set(battle.unit_cells(target)).intersection(queued.target_cells)):
                continue
            result = battle.resolve_damage(DamageContext(
                source=owner, target=target, attack_power=owner.stat("attack"),
                is_skill=True, action_name="电光皇穿人", tags={"skill", "hope_lightning_pass"},
            ))
            if result.actual_damage > 0 and owner.alive:
                battle.heal(HealContext(source=owner, target=owner,
                                        amount=result.actual_damage,
                                        action_name="电光皇穿人吸血"))


class HopeLightningEmperorSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hope_lightning_emperor", "电光皇。霍普",
                         "本场一次；移除5枚电光计数点并变身，移动次数变为速，可穿人造成按攻吸血伤害。",
                         max_uses_per_battle=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.name != "希望皇。究极霍普":
            return False, "须先进入希望皇。究极霍普形态。"
        if sum(isinstance(status, HopeLightningMark) for status in actor.statuses) < 5:
            return False, "需要5枚电光计数点。"
        return True, ""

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
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        return 120.0 if any(_present(unit) for unit in battle.enemy_units(actor.player_id)) else 15.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for status in [status for status in actor.statuses if isinstance(status, HopeLightningMark)][:5]:
            actor.remove_status(status, battle)
        actor.add_status(HopeLightningEmperorForm(), source=actor)
        actor.name = "电光皇。霍普"
        battle.log_public_event(f"{actor.name} 移除5枚电光计数点并完成变身。",
                                source=actor, target=actor)
