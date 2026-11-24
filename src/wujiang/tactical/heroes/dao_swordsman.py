"""R162 Dao swordsman and his independent, mutually exclusive sword."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, MoveContext,
    Position, QueuedAction, Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import payload_target_unit, positions_to_dict
from wujiang.tactical.heroes.mechanics.guardian_spirit import SummonGuardianSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit and unit.alive and not unit.banished and unit.position is not None)


class SpiralStarStatus(StatusEffect):
    provided_flags = ("magic_immunity", "physical_immunity")
    def __init__(self) -> None:
        super().__init__("螺旋星", "魔免与物免；每个本人轮末直接失去1/4最大血量。")
        self.previous_magic = False

    def bind(self, owner: Unit) -> SpiralStarStatus:
        super().bind(owner)
        self.previous_magic = bool(getattr(owner, "_base_magic_immunity", False))
        owner.magic_immunity = True
        return self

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
            battle.cleanup_dead_units()

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None:
            from wujiang.tactical.heroes.common import MagicImmunityStatus
            owner.magic_immunity = self.previous_magic or any(
                status is not self and (isinstance(status, MagicImmunityStatus)
                                        or "magic_immunity" in getattr(status, "provided_flags", ()))
                for status in owner.statuses)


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


class DaoSword(AbstractHero):
    hero_code = "dao_sword"
    hero_name = "剑"
    role = "召唤物"
    attribute = "风"
    race = "剑"
    level = 1
    base_stats = Stats(attack=4, defense=999, speed=4, attack_range=2, mana=0)
    raw_skill_text = ""
    raw_trait_text = "攻击3次；普攻重置移动；与召唤者行动互斥。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.base_attack_actions_per_turn = 3

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [DaoSwordActionLock(), DaoSwordAttackRenewal()]


class DaoSwordSummonSkill(SummonGuardianSkill):
    def __init__(self) -> None:
        super().__init__("dao_sword_summon", "驭剑术", DaoSword)
        self.description = "在周围合法空格召唤攻4、守无限、速4、范2的剑；剑每轮攻3次，攻后可再移动。"
        self.max_uses_per_battle = None

    def available_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor):
            return []
        probe = DaoSword(actor.player_id)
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
