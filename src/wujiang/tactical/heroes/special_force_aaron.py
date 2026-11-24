"""R318 Aaron Zero: knight mount and a single switchable support-wave owner."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, HealContext, Skill, Stats, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.special_force_energy import (
    add_energy, energy_capacity, energy_of, spend_energy,
)


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class AaronRideableTrait(Trait):
    def __init__(self) -> None:
        super().__init__("可乘骑", "仅亚伦可通过重合移动乘上自己的电子马。")

    def can_be_mounted_by(self, battle: Battle, mount: Unit, rider: Unit) -> bool:
        return bool(mount is self.owner and mount.is_mount and rider.unit_id == mount.mount_owner_id
                    and rider.player_id == mount.player_id and len(battle.unit_cells(rider)) == 1
                    and battle.rider_for(mount) in (None, rider))


class AaronElectronicHorse(AbstractHero):
    hero_code = "aaron_electronic_horse"
    hero_name = "电子马"
    role = "坐骑"
    attribute = "光"
    race = "机甲"
    level = 1
    base_stats = Stats(attack=2, defense=4, speed=5, attack_range=1, mana=0)
    footprint_width = 1
    footprint_height = 2

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.is_mount = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [AaronRideableTrait()]


def _owned_horse(battle: Battle, actor: Unit) -> Unit | None:
    return next((unit for unit in battle.all_units() if _present(unit)
                 and unit.hero_code == AaronElectronicHorse.hero_code
                 and unit.summoner_id == actor.unit_id), None)


class AaronHorseStartTrait(Trait):
    def __init__(self) -> None:
        super().__init__("亚伦电子马开局", "按骑士通则开局已骑乘1×2电子马。")
        self.owner_turns_after_loss: int | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        actor = self.owner
        if not _present(actor) or _owned_horse(battle, actor) is not None:
            return
        horse = AaronElectronicHorse(actor.player_id)
        horse.summoner_id = horse.mount_owner_id = actor.unit_id
        horse.can_act_on_entry_turn = True
        horse.turn_ready = True
        battle.add_unit(horse, actor.position)
        battle.set_mounted_state(actor, horse)

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if self.owner is not None and destroyed_unit.hero_code == AaronElectronicHorse.hero_code \
                and destroyed_unit.summoner_id == self.owner.unit_id:
            self.owner_turns_after_loss = 0

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner_turns_after_loss is not None:
            self.owner_turns_after_loss += 1

    def may_resummon(self) -> bool:
        return self.owner_turns_after_loss is None or self.owner_turns_after_loss >= 2


class AaronHorseSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("aaron_electronic_horse", "电子马", "开局已骑乘；坐骑被破坏后隔一个本人回合可重新召回并骑乘。",
                         target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if _owned_horse(battle, actor) is not None:
            return False, "电子马仍在场。"
        trait = next((trait for trait in actor.traits if isinstance(trait, AaronHorseStartTrait)), None)
        if trait is None or not trait.may_resummon():
            return False, "电子马被破坏后须隔一个本人回合。"
        if actor.position is None:
            return False, "骑士不在场。"
        horse = AaronElectronicHorse(actor.player_id)
        horse.mount_owner_id = actor.unit_id
        return (True, "") if battle.can_place_unit(horse, actor.position, mover=horse) else (False, "当前站位无法召回电子马。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 95.0 if self.can_use(battle, actor, payload)[0] else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("骑士不在场。")
        horse = AaronElectronicHorse(actor.player_id)
        horse.summoner_id = horse.mount_owner_id = actor.unit_id
        battle.summon_unit(horse, actor.position, summoner=actor)
        battle.set_mounted_state(actor, horse)
        battle.log_public_event(f"{actor.name} 重新骑乘电子马。", source=actor, target=horse)


class AaronWaveAttackStatus(StatusEffect):
    def __init__(self, amount: int) -> None:
        super().__init__("进攻之波", f"本轮普攻次数+{amount}。",
                         duration=1, tick_scope="owner_turn_end")
        self.amount = amount

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + self.amount


class AaronTwinWaveStatus(StatusEffect):
    def __init__(self) -> None:
        # Cast after this owner's turn-start pulse. Three subsequent pulses remain.
        super().__init__("双生波动", "接下来三个本人回合开始的波动效果×2。",
                         duration=4, tick_scope="owner_turn_end")


class AaronWaveTrait(Trait):
    def __init__(self) -> None:
        super().__init__("亚伦支援波动", "周围9×9友军在本人轮初受当前波动影响；初始为本轮速+1。")
        self.mode = "speed"

    def allies(self, battle: Battle) -> list[Unit]:
        actor = self.owner
        return ([unit for unit in battle.player_units(actor.player_id) if _present(unit)
                 and battle.distance_between_units(actor, unit) <= 4]
                if _present(actor) else [])

    def multiplier(self) -> int:
        return 2 if self.owner is not None and self.owner.has_status("双生波动") else 1

    def energy_recipients(self, battle: Battle) -> list[Unit]:
        return [unit for unit in self.allies(battle)
                if "特警" in unit.name
                and (energy_capacity(unit) is None or energy_of(unit) < energy_capacity(unit))]

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        actor = self.owner
        if _present(actor) and self.mode == "energy" and active_unit is actor:
            for unit in self.energy_recipients(battle):
                gained = add_energy(unit, self.multiplier())
                if gained:
                    battle.log_public_event(f"{actor.name} 的能源之波给 {unit.name} 放置{gained}个新能源计数点。",
                                            source=actor, target=unit)
            return
        if not _present(actor) or active_unit not in self.allies(battle):
            return
        count = self.multiplier()
        if self.mode == "speed":
            active_unit.add_status(StatModifierStatus("亚伦增速波动", speed_delta=count,
                                                      duration=1, description=f"本轮速+{count}。"), source=actor)
        elif self.mode == "heal":
            battle.heal(HealContext(source=actor, target=active_unit, amount=0.25 * count,
                                    action_name="治愈之波", tags={"skill", "aaron_healing_wave"}))
        elif self.mode == "attack":
            if not active_unit.is_summon and not active_unit.is_clone:
                active_unit.add_status(AaronWaveAttackStatus(count), source=actor)


def _wave(actor: Unit) -> AaronWaveTrait:
    trait = next((trait for trait in actor.traits if isinstance(trait, AaronWaveTrait)), None)
    if trait is None:
        raise ActionError("亚伦缺少支援波动特性。")
    return trait


class AaronSwitchWaveSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self, code: str, name: str, mode: str, energy_cost: int) -> None:
        super().__init__(code, name, f"把第二项特性切换为{name}。" +
                         (f"耗{energy_cost}新能源。" if energy_cost else ""), target_mode="self")
        self.mode = mode
        self.energy_cost = energy_cost

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if _wave(actor).mode == self.mode:
            return False, "当前已经是这一波动。"
        return (True, "") if energy_of(actor) >= self.energy_cost else (False, "新能源不足。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        allies = _wave(actor).allies(battle)
        if self.mode == "heal":
            benefit = sum(min(ally.max_health - ally.current_hp, ally.max_health / 4) * 260
                          + (45.0 if ally.current_hp <= ally.max_health / 2 else 0.0)
                          for ally in allies if not ally.cannot_heal)
        elif self.mode == "energy":
            recipients = _wave(actor).energy_recipients(battle)
            benefit = sum(70.0 if energy_of(ally) <= 2 else 34.0
                          for ally in recipients)
        else:
            benefit = sum(45.0 for ally in allies if not ally.is_summon and not ally.is_clone
                          and ally.attack_actions_per_turn() > 0)
        return benefit - 35.0 - self.energy_cost * 13.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not spend_energy(actor, self.energy_cost):
            raise ActionError("切换波动的新能源不足。")
        _wave(actor).mode = self.mode
        battle.log_public_event(f"{actor.name} 将第二项特性切换为{self.name}。", source=actor)


class AaronHealingWaveSkill(AaronSwitchWaveSkill):
    def __init__(self) -> None:
        super().__init__("aaron_healing_wave", "治愈之波", "heal", 4)


class AaronEnergyWaveSkill(AaronSwitchWaveSkill):
    def __init__(self) -> None:
        super().__init__("aaron_energy_wave", "能源之波", "energy", 4)


class AaronAttackWaveSkill(AaronSwitchWaveSkill):
    def __init__(self) -> None:
        super().__init__("aaron_attack_wave", "进攻之波", "attack", 0)


class AaronTwinWaveSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("aaron_twin_wave", "双生波动", "本战一次；接下来三次本人轮初第二项特性的波动效果×2。",
                         max_uses_per_battle=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        wave = _wave(actor)
        allies = wave.energy_recipients(battle) if wave.mode == "energy" else wave.allies(battle)
        per_ally = (52.0 if wave.mode == "attack" else
                    40.0 if wave.mode == "energy" else 22.0)
        return len(allies) * per_ally - 18.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        previous = actor.get_status("双生波动")
        if previous is not None:
            actor.remove_status(previous, battle)
        actor.add_status(AaronTwinWaveStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 开启双生波动。", source=actor)


class AaronTwinResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("亚伦双生重置", "周围9×9内敌方武将真正被破坏时重置双生波动。")

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        actor = self.owner
        if (not _present(actor) or destroyed_unit.player_id == actor.player_id
                or destroyed_unit.is_summon or destroyed_unit.is_clone):
            return
        if not any(max(abs(cell.x - body.x), abs(cell.y - body.y)) <= 4
                   for cell in destroyed_unit.last_destroyed_cells for body in battle.unit_cells(actor)):
            return
        skill = actor.skill_map().get("aaron_twin_wave")
        if skill is not None and skill.uses_this_battle:
            skill.uses_this_battle = 0
            skill.cooldown_remaining = 0
            battle.log_public_event(f"{actor.name} 因附近敌将被破坏重置双生波动。", source=actor, target=destroyed_unit)
