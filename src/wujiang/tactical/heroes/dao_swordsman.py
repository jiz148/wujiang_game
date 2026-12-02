"""R162 Dao swordsman and his independent, mutually exclusive sword."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, MoveContext,
    Position, QueuedAction, Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, payload_target_unit, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.guardian_spirit import SummonGuardianSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS, square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit and unit.alive and not unit.banished and unit.position is not None)


class SpiralStarStatus(StatusEffect):
    provided_flags = ("physical_immunity",)

    def __init__(self) -> None:
        super().__init__("螺旋星", "魔免与物免；每个本人轮末直接失去1/4最大血量。")

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner

    def on_owner_turn_end(self, battle: Battle) -> None:
        owner = self.owner
        if not _present(owner):
            return
        spent = owner.max_health / 4
        owner.current_hp = max(0.0, owner.current_hp - spent)
        battle.log_public_event(f"{owner.name} 的螺旋星消耗了 {spent:g} 点生命。", source=owner, target=owner)
        if owner.current_hp <= 0:
            owner.alive = False
            battle.cleanup_dead_units()

class SpiralStarSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("spiral_star", "螺旋星",
                         "本人轮初开关，每本人轮一次；开启时魔免物免，每本人轮末血−1/4。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.move_used or actor.attacks_used:
            return False, "螺旋星只能在本人回合开始时开关。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        if actor.has_status("螺旋星"):
            if actor.current_hp <= actor.max_health / 4:
                # Any other ordinary action forfeits the last chance to prevent the self-cost.
                return 1000.0
            return 36.0 if actor.current_hp <= actor.max_health * 0.4 else -15.0
        threats = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if _present(enemy) and battle.distance_between_units(actor, enemy)
                   <= enemy.normal_move_distance() + enemy.targeting_range()]
        return 45.0 + 10.0 * len(threats) if threats and actor.current_hp > actor.max_health / 4 else -20.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        old = actor.get_status("螺旋星")
        if old is not None:
            actor.remove_status(old, battle)
        else:
            actor.add_status(SpiralStarStatus(), source=actor)


def _nebula_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("victim_id") or ""))
    if not _present(actor) or not _present(target):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"),
        is_skill=True, action_name="道术。星云", ignore_shield=True,
        tags={"skill", "dao_nebula", "delayed"},
    ))


class NebulaDelay(BattleFieldEffect):
    def __init__(self, caster_id: str, victim_id: str) -> None:
        super().__init__("道术。星云", "第五个施术者本人轮初对锁定单位发动可连锁破魔伤。")
        self.caster_id = caster_id
        self.victim_id = victim_id
        self.remaining_owner_starts = 5

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if active_unit is None or active_unit.unit_id != self.caster_id:
            return
        self.remaining_owner_starts -= 1
        if self.remaining_owner_starts > 0:
            return
        battle.remove_field_effect(self)
        actor, target = battle.units.get(self.caster_id), battle.units.get(self.victim_id)
        if not _present(actor) or not _present(target):
            return
        battle.queue_skill_effect_action(
            actor=actor, display_name="道术。星云", effect_code="dao_nebula_delayed",
            effect_resolver=_nebula_hit, payload={"victim_id": target.unit_id,
                                                 "origin_skill_code": "dao_nebula",
                                                 "ignore_shield": True},
            target_units=[target], target_cells=battle.unit_cells(target),
            include_cell_units=False,
        )

    def affected_cells(self, battle: Battle) -> list[Position]:
        target = battle.units.get(self.victim_id)
        return battle.unit_cells(target) if _present(target) else []

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data.update(remaining_owner_starts=self.remaining_owner_starts,
                    caster_id=self.caster_id, victim_id=self.victim_id)
        return data


class DaoNebulaSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("dao_nebula", "道术。星云",
                         "每5本人轮一次；指定场上单位，五个本人轮后对其发动可连锁破魔伤。",
                         cooldown_turns=5, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "场上没有可选目标。"
        if payload and payload.get("target_unit_id") and payload["target_unit_id"] not in {
                unit.unit_id for unit in self.targets(battle, actor)}:
            return False, "请选择场上合法单位。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for target in targets for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> bool:
        # Marking opens the piercing declaration's reaction window without spending a shield.
        return True

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target is None or target.player_id == actor.player_id or target.magic_immunity:
            return -1000.0
        damage = max(0.0, battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense")))
        return 18.0 + damage * 25.0 if damage > 0 or target.total_shields() else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        if target not in self.targets(battle, actor):
            raise ActionError("星云目标已离场。")
        battle.add_field_effect(NebulaDelay(actor.unit_id, target.unit_id), source=actor)


class DaoSwordActionLock(Trait):
    def __init__(self, summoner_id: str | None = None) -> None:
        super().__init__("人剑互斥", "剑与召唤者同一英雄回合内不能都行动。")
        self.summoner_id = summoner_id

    def _partner(self, battle: Battle) -> Unit | None:
        owner = self.owner
        if owner is None:
            return None
        if owner.is_summon:
            return battle.units.get(self.summoner_id or owner.summoner_id or "")
        return next((unit for unit in battle.player_units(owner.player_id)
                     if unit.hero_code == DaoSword.hero_code and unit.summoner_id == owner.unit_id), None)

    def _lock(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        if owner.is_summon:
            partner = self._partner(battle)
            if partner is not None:
                partner.turn_ready = False
        else:
            for sword in battle.player_units(owner.player_id):
                if sword.hero_code == DaoSword.hero_code and sword.summoner_id == owner.unit_id:
                    sword.turn_ready = False

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        if action_type in {"attack", "skill"}:
            self._lock(battle)

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is self.owner and not ctx.forced and ctx.start != ctx.end:
            self._lock(battle)


class DaoSwordAttackRenewal(Trait):
    def __init__(self) -> None:
        super().__init__("剑击再行", "每次普攻后重置本轮普通移动次数。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is self.owner:
            actor.normal_move_actions_used = 0
            actor.normal_move_steps_used = 0
            actor.move_used = False


class DaoSwordLineAttack(Trait):
    def __init__(self) -> None:
        super().__init__("剑两格普攻", "从普攻范内选起点，再选相邻格。到棋盘边缘时可截成一格。")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        body = battle.unit_cells(actor)
        starts = sorted(square_around_cells(battle, body, radius=actor.targeting_range()),
                        key=lambda cell: (cell.y, cell.x))
        patterns = []
        for start in starts:
            if start in body or not any(battle.cells_are_straight_aligned(origin, start) for origin in body):
                continue
            clipped = False
            for dx, dy in ALL_DIRECTIONS:
                end = start.offset(dx, dy)
                if not battle.in_bounds(end):
                    clipped = True
                elif end not in body:
                    patterns.append([start, end])
            if clipped:
                patterns.append([start])
        return patterns

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        if actor is not self.owner or not payload or payload.get("counter") or payload.get("reaction_attack"):
            return None
        if "cells" not in payload and payload.get("type") != "attack":
            return None
        if "cells" not in payload:
            raise ActionError("请选择剑的普攻起点和相邻格。")
        return match_payload_pattern(payload, self.patterns(battle, actor), require_order=True)

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        if actor is not self.owner or (payload or {}).get("counter") or (payload or {}).get("reaction_attack"):
            return None
        patterns = self.patterns(battle, actor)
        preview = pattern_selection_preview(patterns, ordered=True)
        recipients = battle.effect_units_at_cells([cell for pattern in patterns for cell in pattern], ignore=actor)
        preview.update(target_unit_ids=[unit.unit_id for unit in recipients
                                        if battle.unit_can_be_selected(unit, actor=actor)[0]],
                       requires_target=True, secondary_cells=[])
        return preview


class DaoSword(AbstractHero):
    hero_code = "dao_sword"
    hero_name = "剑"
    role = "召唤物"
    attribute = "风"
    race = "剑"
    level = 1
    base_stats = Stats(attack=4, defense=999, speed=4, attack_range=1, mana=0)
    raw_skill_text = ""
    raw_trait_text = "范内选起点的连续两格普攻，棋边可截；攻击3次；普攻重置移动；与召唤者行动互斥。"

    def __init__(self, player_id: int, *, unit_id: str | None = None) -> None:
        super().__init__(player_id, unit_id=unit_id, is_summon=True)
        self.base_attack_actions_per_turn = 3

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [DaoSwordActionLock(), DaoSwordLineAttack(), DaoSwordAttackRenewal()]


class DaoSwordSummonSkill(SummonGuardianSkill):
    def __init__(self) -> None:
        super().__init__("dao_sword_summon", "驭剑术", DaoSword)
        self.description = "在周围合法空格召唤攻4、守无限、速4、范1的剑；每轮三次连续两格普攻，棋边可截，攻后可再移动。"
        self.max_uses_per_battle = None

    def available_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor):
            return []
        probe = DaoSword(actor.player_id, unit_id=f"{actor.unit_id}:sword-placement")
        return [cell for cell in square_around_cells(battle, battle.unit_cells(actor), radius=1)
                if cell not in battle.unit_cells(actor)
                and battle.can_place_unit(probe, cell, mover=probe)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("x") is not None:
            try:
                cell = Position(int(payload["x"]), int(payload["y"]))
            except (KeyError, TypeError, ValueError):
                return False, "请选择周围合法的剑落格。"
            if cell not in self.available_cells(battle, actor):
                return False, "请选择周围合法的剑落格。"
        return (True, "") if self.available_cells(battle, actor) else (False, "周围没有合法的剑落格。")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        count = sum(unit.hero_code == DaoSword.hero_code and unit.summoner_id == actor.unit_id
                    for unit in battle.player_units(actor.player_id))
        if count >= 2:
            return -1000.0
        return (super().ai_payload_value(battle, actor, payload) or -1000.0) - 35.0 * count
