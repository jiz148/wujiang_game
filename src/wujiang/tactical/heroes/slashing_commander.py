"""R128 Slashing Commander: armor-for-mobility and layered counterattacks."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.army import is_army_soldier
from wujiang.tactical.engine.core import (
    ActionError, ActionMiss, Battle, DamageContext, Position, QueuedAction, Skill,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AIReactionScoreContext, HeroAIPolicy
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and unit.position is not None and not unit.banished


def _commander_followup(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
    declared_cells = battle.payload_positions(queued.payload, "commander_target_cells")
    if (not _present(target) or not set(declared_cells).intersection(battle.unit_cells(target))
            or not battle.attack_target_allowed(actor, target, payload=queued.payload)[0]):
        battle.log_public_event(f"{actor.name} 的劈斩追击目标已离开原格，本段落空。", source=actor)
        actor.notify_basic_attack_finished(battle, queued.payload, [], missed=True)
        return
    ctx = battle.resolve_attack_damage(actor, target, action_name="劈斩追击",
                                       tags={"attack", "commander_followup"}, payload=queued.payload)
    actor.notify_basic_attack_finished(battle, queued.payload, [ctx] if ctx else [], missed=ctx is None)


def _commander_counter_sweep(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    declared = set(queued.target_cells)
    power = float(queued.payload.get("attack_power", actor.stat("attack")))
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if (not _present(target) or target.player_id == actor.player_id
                or not declared.intersection(battle.unit_cells(target))):
            continue
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=power, is_skill=False,
            action_name="劈斩反击旋斩", tags={"counter", "trait", "commander_sweep"},
        ))


class CommanderLongBlockStatus(StatusEffect):
    def __init__(self, duration: int) -> None:
        super().__init__("劈斩格挡", "格挡守+1延续到下个本人进攻回合结束。",
                         duration=duration, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name == "defense" else value


class CommanderShedArmorSkill(Skill):
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("commander_shed_armor", "脱甲", "每本人轮一次，永久守-1（最低1），沿合法路径移动至多3格。",
                         max_uses_per_turn=1, target_mode="cell")

    def landings(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None or actor.cannot_move or actor.stat("defense") <= 1:
            return []
        return battle.reachable_positions(actor, max_distance=3)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        landings = self.landings(battle, actor)
        if not landings:
            return False, "守至少需要2，且必须有3格内的合法落点。"
        if payload and ("x" in payload or "y" in payload):
            try:
                selected = payload_position(payload)
            except (ActionError, ValueError, TypeError, KeyError):
                return False, "脱甲落点无效。"
            if selected not in landings:
                return False, "脱甲落点不可达。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.landings(battle, actor)),
                "secondary_cells": [], "requires_target": True,
                "description": "选择3格内落点；成功移动后守永久-1。"}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        try:
            return [payload_position(payload)]
        except (ActionError, ValueError, TypeError, KeyError):
            return []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.landings(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            destination = payload_position(payload)
        except (ActionError, ValueError, TypeError, KeyError):
            return -1000.0
        if destination not in self.landings(battle, actor) or actor.position is None:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies:
            return -100.0
        before = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        after = min(min(destination.distance_to(cell) for cell in battle.unit_cells(enemy)) for enemy in enemies)
        return (before - after) * 16.0 - 28.0 - (12.0 if actor.current_hp <= 0.5 else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destination = payload_position(payload)
        if destination not in self.landings(battle, actor):
            raise ActionMiss("脱甲落点已不可达。")
        trait = next((item for item in actor.traits if isinstance(item, CommanderArmorTrait)), None)
        if trait is None:
            raise ActionError("脱甲缺少司令的铠甲特性。")
        battle.move_unit(actor, destination, via_skill=True, max_distance=3, tags={self.code})
        trait.armor_lost += 1
        battle.log_public_event(f"{actor.name} 脱甲移动，守永久-1。", source=actor, target=actor)


class CommanderArmorTrait(Trait):
    def __init__(self) -> None:
        super().__init__("司令脱甲", "脱甲永久消耗1守（最低1）。")
        self.armor_lost = 0

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - self.armor_lost) if stat_name == "defense" else value


class CommanderLongBlockTrait(Trait):
    def __init__(self) -> None:
        super().__init__("司令格挡", "格挡守+1持续到下个本人进攻回合结束。")

    def block_status_for_reaction(self, battle: Battle, actor: Unit) -> StatusEffect | None:
        if actor is not self.owner:
            return None
        active = battle.current_turn_unit()
        return CommanderLongBlockStatus(2 if active is actor else 1)


class CommanderCounterSweepTrait(Trait):
    def __init__(self) -> None:
        super().__init__("劈斩反击", "先对原攻击者反击，再以当前攻扫击周围所有对方单位。")

    def counter_reaction_presentation(self, battle: Battle, actor: Unit,
                                      preview: dict[str, Any], description: str) -> tuple[dict[str, Any], str]:
        if actor is not self.owner or actor.position is None:
            return preview, description
        cells = {cell for origin in battle.unit_cells(actor) for cell in battle.neighbors(origin)}
        preview = {**preview, "secondary_cells": positions_to_dict(sorted(cells, key=lambda p: (p.y, p.x)))}
        return preview, description + "；并扫击周围全部敌方单位"

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or not payload.get("counter") or actor.position is None:
            return
        cells = sorted({cell for origin in battle.unit_cells(actor) for cell in battle.neighbors(origin)},
                       key=lambda p: (p.y, p.x))
        enemies = [unit for unit in battle.effect_units_at_cells(cells)
                   if unit.player_id != actor.player_id]
        if not enemies:
            return
        battle.queue_skill_effect_action(
            actor=actor, display_name="劈斩反击旋斩", effect_code="commander_counter_sweep",
            payload={"attack_power": actor.stat("attack")}, target_units=enemies,
            target_cells=cells, include_cell_units=False, effect_resolver=_commander_counter_sweep)


class CommanderHighDefenseTrait(Trait):
    def __init__(self) -> None:
        super().__init__("强敌追击", "普通攻击守高于自身守的单位时，对原目标额外攻击一次。")

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if actor is not self.owner or not payload or payload.get("commander_followup"):
            return {}
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if not _present(target) or target.player_id == actor.player_id:
            return {}
        return {"commander_high_defense": target.stat("defense") > actor.stat("defense")}

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if (actor is not self.owner or not payload.get("commander_high_defense")
                or payload.get("commander_followup") or payload.get("counter")
                or payload.get("basic_attack_cancelled")):
            return
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if not _present(target):
            return
        queued = battle.build_skill_effect_action(
            actor=actor, display_name="劈斩追击", effect_code="commander_followup_attack",
            payload={"type": "attack", "unit_id": actor.unit_id, "target_unit_id": target.unit_id,
                     "commander_target_cells": positions_to_dict(battle.unit_cells(target)),
                     "commander_followup": True, "reaction_attack": True, "attack_cost": 0},
            target_units=[target], target_cells=battle.unit_cells(target),
            include_cell_units=False, effect_resolver=_commander_followup,
        )
        queued.action_type = "attack"
        battle.queue_followup_action(queued)


class CommanderAttackRecoveryTrait(Trait):
    def __init__(self) -> None:
        super().__init__("战斗补给", "每次实际攻击独立公开1/3概率，成功时回魔1且回血1/4。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if (actor is not self.owner or payload.get("basic_attack_cancelled") or not actor.alive
                or getattr(battle, "_ai_probe_active", False) or direct_scoring()):
            return
        if battle.roll_chance(1 / 3, action_name="劈斩司令攻击补给判定",
                              beneficiary_player_id=actor.player_id):
            mana = actor.gain_mana(1)
            actor.heal_fraction(0.25)
            battle.log_public_event(f"{actor.name} 攻击补给成功，回魔{mana:g}、回血1/4。",
                                    source=actor, target=actor)


class CommanderLossGrowthTrait(Trait):
    def __init__(self) -> None:
        super().__init__("阵亡激昂", "己方真正武将被敌方击破时，永久攻+1。")
        self.growth = 0

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + self.growth if stat_name == "attack" else value

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        owner = self.owner
        source = battle.units.get(source_unit_id or "")
        if (owner is None or not owner.alive or destroyed_unit is owner
                or destroyed_unit.player_id != owner.player_id
                or destroyed_unit.is_clone or destroyed_unit.is_summon or is_army_soldier(destroyed_unit)
                or source is None or source.player_id == owner.player_id):
            return
        self.growth += 1
        battle.log_public_event(f"{owner.name} 因己方武将阵亡而永久攻+1。", source=owner, target=owner)


class CommanderAIPolicy(HeroAIPolicy):
    contextual_reaction_codes = frozenset({"block", "counter"})

    def final_attack_bonus(self, battle: Battle, actor: Unit, target: Unit,
                           payload: dict, shared: Any) -> float:
        if target.stat("defense") <= actor.stat("defense"):
            return 0.0
        damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
        return min(target.current_hp, damage) * 95.0 + 18.0

    def contextual_reaction_score(self, context: AIReactionScoreContext) -> float | None:
        if context.code == "block":
            source = context.battle.units.get(context.queued_action.actor_id)
            incoming = (context.battle.damage_rule.calculate_damage(
                source.stat("attack"), context.actor.stat("defense")) if source is not None else 0.0)
            return 28.0 + min(context.actor.current_hp, incoming) * 90.0
        if context.code == "counter":
            base = 18.0
            actor = context.actor
            if actor.position is None:
                return base
            neighbors = {cell for origin in context.battle.unit_cells(actor)
                         for cell in context.battle.neighbors(origin)}
            for target in context.battle.enemy_units(actor.player_id):
                if _present(target) and neighbors.intersection(context.battle.unit_cells(target)):
                    base += min(target.current_hp, context.damage(target, actor.stat("attack"))) * 65.0
            return base
        return None
