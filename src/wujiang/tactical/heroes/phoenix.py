"""R058 Phoenix: mana reserve, rebirth stance, ashes, gargoyle and descent."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, Position, Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.hot_blood_trident import FlameChargeSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


def _aura_cells(battle: Battle, owner: Unit, radius: int) -> list[Position]:
    return square_around_cells(battle, battle.unit_cells(owner), radius=radius)


class PhoenixManaReserve(Trait):
    def __init__(self) -> None:
        super().__init__("魔上限15", "魔上限为15；初始魔仍为基础魔能力值。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return 15.0 if stat_name == "mana" else value


class PhoenixRebirthLock(StatusEffect):
    def __init__(self) -> None:
        super().__init__("殆尽后新生封锁", "直到下个本人进攻回合结束，不能进入新生。",
                         duration=2, tick_scope="owner_turn_end")


class PhoenixRebirthStatus(StatusEffect):
    prevents_movement = True

    def __init__(self, opened_turn: int) -> None:
        super().__init__("新生", "攻+1、每轮普攻两次且攻击周围15×15所有敌方单位；不能移动、魔免、物免；每本人轮花1.5魔。")
        self.last_paid_turn = opened_turn

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name == "attack" else value

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return max(2, value)

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.is_displacement_skill:
            return True, "新生期间不能移动或使用位移技能。"
        return False, ""

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or battle.turn_number <= self.last_paid_turn:
            return
        if owner.current_mana < 1.5:
            owner.remove_status(self, battle)
            battle.log_public_event(f"{owner.name} 魔不足，新生自动结束。", source=owner)
            return
        owner.spend_mana(1.5)
        self.last_paid_turn = battle.turn_number
        battle.log_public_event(f"{owner.name} 维持新生，支付1.5魔。", source=owner)

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return _aura_cells(battle, actor, 7) if actor is self.owner and _present(actor) else None

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        cells = self.basic_attack_area_cells(battle, actor, payload)
        return {"attack_cells": positions_to_dict(cells), "area_attack": True,
                "single_hit_per_recipient": True} if cells is not None else {}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        cells = self.basic_attack_area_cells(battle, actor, payload)
        if cells is None:
            return None
        enemies = [unit for unit in battle.effect_units_at_cells(cells, ignore=actor)
                   if unit.player_id != actor.player_id and battle.unit_can_be_selected(unit, actor=actor)[0]]
        return {"cells": positions_to_dict(cells), "target_unit_ids": [unit.unit_id for unit in enemies],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "pattern_cells", "patterns": [positions_to_dict(cells)]}}


class PhoenixRebirthSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    tendency_priority_rank = 2
    tendency_before_intent = True

    def __init__(self) -> None:
        super().__init__("phoenix_rebirth", "新生",
                         "本人轮开局切换，每轮至多一次；开启和每轮维持费1.5魔；攻+1、15×15群体双攻、禁移、魔免和物免。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.move_used or actor.attacks_used or actor.performed_active_skill:
            return False, "新生只能在本人进攻回合开始时切换。"
        if not actor.has_status("新生") and actor.has_status("殆尽后新生封锁"):
            return False, "殆尽后要等到下个本人进攻回合结束才能再新生。"
        if not actor.has_status("新生") and actor.current_mana < 1.5:
            return False, "开启新生需要1.5魔。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [actor]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not _present(actor):
            return -100.0
        in_rebirth = actor.has_status("新生")
        power = actor.stat("attack") + (0 if in_rebirth else 1)
        attacks = max(2, actor.attack_actions_per_turn())
        attack_value = 0.0
        exposed_to_attack = False
        gains_physical_immunity = not in_rebirth and not actor.physical_immunity
        for enemy in battle.effect_units(battle.enemy_units(actor.player_id), ignore=actor):
            if enemy.player_id == actor.player_id or not battle.unit_can_be_selected(enemy, actor=actor)[0]:
                continue
            distance = battle.distance_between_units(actor, enemy)
            if distance > 7:
                continue
            if gains_physical_immunity and not exposed_to_attack:
                exposed_to_attack = (distance <= enemy.targeting_range() + enemy.normal_move_distance()
                                     and enemy.stat("attack") > 0)
            if enemy.physical_immunity:
                continue
            defenses = min(attacks, enemy.total_shields() + enemy.dodge_charges)
            damage = battle.damage_rule.calculate_damage(power, enemy.stat("defense"))
            hp_loss = min(enemy.current_hp, damage * (attacks - defenses))
            attack_value += hp_loss * (100.0 if not enemy.is_summon else 55.0) + defenses * 20.0
            if hp_loss > 0 and hp_loss >= enemy.current_hp:
                attack_value += 55.0 if not enemy.is_summon else 22.0
        if in_rebirth:
            # Upkeep has already paid for this turn; preserve useful attacks.
            return 28.0 if attack_value <= 0 and actor.current_mana < 1.5 else -80.0
        if attack_value <= 0:
            return -30.0
        # Count the attack sequence enabled by the opening, which cannot be
        # recovered once a different action uses the turn's first slot.
        defense_value = 55.0 if exposed_to_attack else 0.0
        mana_reserve_cost = 25.0 if actor.current_mana < 3 else 0.0
        return attack_value + 70.0 + defense_value - mana_reserve_cost

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        existing = actor.get_status("新生")
        if existing is not None:
            actor.remove_status(existing, battle)
            battle.log_public_event(f"{actor.name} 主动关闭新生。", source=actor)
            return
        actor.spend_mana(1.5)
        actor.add_status(PhoenixRebirthStatus(battle.turn_number), source=actor)
        battle.log_public_event(f"{actor.name} 进入新生。", source=actor)


class PhoenixAshesSkill(Skill):
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("phoenix_ashes", "殆尽", "本场一次；新生时伤害周围15×15内双方其他单位，随后退出新生。",
                         max_uses_per_battle=1, target_mode="self")
        self.is_ultimate = True

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return ((True, "") if actor.has_status("新生") else (False, "殆尽只能在新生时使用。")) if ok else (ok, reason)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return _aura_cells(battle, actor, 7)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.get_target_cells_for_payload(battle, actor, payload), ignore=actor)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.get_target_cells_for_payload(battle, actor, {})
        visible = [unit for unit in self.get_target_units_for_payload(battle, actor, {})
                   if battle.unit_can_be_selected(unit, actor=actor)[0]]
        return {"cells": positions_to_dict(cells), "target_unit_ids": [unit.unit_id for unit in visible],
                "secondary_cells": [], "requires_target": False}

    def directly_damages_on_use(self) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = -60.0  # Losing the two immunities and area double attack has a real cost.
        for unit in self.get_target_units_for_payload(battle, actor, payload):
            if unit.magic_immunity:
                continue
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), unit.stat("defense"))
            amount = min(unit.current_hp, damage)
            impact = amount * (115.0 if not unit.is_summon else 55.0)
            value += impact if unit.player_id != actor.player_id else -1.5 * impact
        return value

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return any(unit.player_id != actor.player_id and not unit.magic_immunity
                   for unit in self.get_target_units_for_payload(battle, actor, payload))

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        power = actor.stat("attack")
        battle.queue_area_damage_effect(actor=actor, display_name="殆尽", cells=cells,
                                        attack_power=power, exclude_actor=True,
                                        tags={"skill", self.code})
        form = actor.get_status("新生")
        if form is not None:
            actor.remove_status(form, battle)
        actor.add_status(PhoenixRebirthLock(), source=actor)


class PhoenixGargoyleMana(Trait):
    def __init__(self) -> None:
        super().__init__("石像鬼供魔", "周围邻格的己方单位在其进攻回合结束时回复1魔。")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        gargoyle = self.owner
        recipient = battle.current_turn_unit()
        if not _present(gargoyle) or not _present(recipient) or recipient.player_id != gargoyle.player_id:
            return
        if recipient.unit_id == gargoyle.unit_id or not battle.unit_belongs_to_current_turn(recipient):
            return
        if battle.distance_between_units(gargoyle, recipient) > 1:
            return
        gained = recipient.gain_mana(1.0)
        if gained:
            battle.log_public_event(f"{recipient.name} 因邻近{gargoyle.name}回复{gained:g}魔。",
                                    source=gargoyle, target=recipient)


class PhoenixGargoyle(AbstractHero):
    public_trait_text = "周围邻格的己方单位在其进攻回合结束时回复1魔。"
    hero_code = "phoenix_gargoyle"
    hero_name = "石像鬼"
    role = "召唤物"
    attribute = "火"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=0, defense=4, speed=5, attack_range=1, mana=0)
    stat_minimums = {"attack": 0.0}

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [PhoenixGargoyleMana()]


class PhoenixGargoyleSkill(Skill):
    public_summon_type = PhoenixGargoyle
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("phoenix_gargoyle", "石像鬼", "每2本人轮一次；周围空格召唤攻0守4速5范1的石像鬼，邻近友军轮末魔+1。",
                         cooldown_turns=2, target_mode="cell")

    def available_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor):
            return []
        body = set(battle.unit_cells(actor))
        probe = PhoenixGargoyle(actor.player_id)
        return [cell for cell in _aura_cells(battle, actor, 1) if cell not in body
                and battle.can_place_unit(probe, cell)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.available_cells(battle, actor)
        if payload and payload.get("x") is not None:
            try:
                return ((True, "") if payload_position(payload) in cells else
                        (False, "请选择周围合法空格。"))
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择周围合法空格。"
        return ((True, "") if cells else (False, "周围没有合法空格。"))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.available_cells(battle, actor)), "target_unit_ids": [],
                "secondary_cells": positions_to_dict(battle.unit_cells(actor)), "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.available_cells(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -100.0
        if cell not in self.available_cells(battle, actor):
            return -100.0
        allies = [unit for unit in battle.all_units() if _present(unit) and unit.player_id == actor.player_id
                  and unit.current_mana < unit.max_mana() and battle.unit_distance_to_cell(unit, cell) <= 1]
        return 22.0 + 30.0 * len(allies)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.available_cells(battle, actor):
            raise ActionError("石像鬼的落格不再合法。")
        battle.summon_unit(PhoenixGargoyle(actor.player_id), cell, summoner=actor)


class PhoenixFireDescent(FlameChargeSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "phoenix_fire_descent"
        self.name = "火焰降临"
        self.description = "费5魔；直线前5格攻击，尽量移动到第6格，之后重置本轮普攻次数。"
        self.mana_cost = 5.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        super().execute(battle, actor, payload)
        if actor.alive:
            actor.attacks_used = 0
