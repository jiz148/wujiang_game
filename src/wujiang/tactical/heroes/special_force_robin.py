"""R319 Special Force Robin Zero: energy armor, curse and sunlight support."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, HealContext, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import FlagStatus, StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect
from wujiang.tactical.heroes.special_force_energy import energy_of, spend_energy


def _present(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


def _near(battle: Battle, actor: Unit, unit: Unit, radius: int) -> bool:
    return _present(unit) and actor.position is not None and battle.distance_between_units(actor, unit) <= radius


class RobinEnergyArmorStatus(StatModifierStatus):
    def __init__(self, source_id: str) -> None:
        super().__init__("能源护甲", defense_delta=1, duration=3,
                         description="守+1；每个敌方英雄回合结束时回复最大血量1/4。")
        self.source_id = source_id

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        current = battle.current_turn_unit()
        if (owner is None or not _present(owner) or current is None or battle.is_army_turn()
                or current.player_id == owner.player_id):
            return
        source = battle.units.get(self.source_id)
        battle.heal(HealContext(source=source, target=owner, amount=0.25,
                                action_name="能源护甲回血", tags={"skill", "robin_energy_armor"}))


class RobinCursedArmorStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("诅咒护甲", defense_delta=-1, duration=3,
                         description="守-1，持续3个本人回合。")


class RobinArmorSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    energy_cost = 3

    def __init__(self, code: str, name: str, description: str, *, target_mode: str) -> None:
        super().__init__(code, name, description, target_mode=target_mode)

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return max(battle.width, battle.height) if self.code == "robin_energy_armor" else actor.targeting_range()

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        if energy_of(actor) < self.energy_cost:
            return []
        if self.code == "robin_energy_armor":
            pool = battle.player_units(actor.player_id)
            return [unit for unit in pool if _present(unit)
                    and battle.unit_can_be_selected(unit, actor=actor)[0]]
        pool = battle.enemy_units(actor.player_id)
        return [unit for unit in pool if _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, f"{self.name}需要3个新能源计数点及合法目标。"
        if payload and payload.get("target_unit_id") and payload["target_unit_id"] not in {u.unit_id for u in targets}:
            return False, f"{self.name}目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in self.targets(battle, actor)
                if unit.unit_id == payload.get("target_unit_id")]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def selected_target(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            raise ActionError(f"{self.name}目标已失效。")
        return targets[0]


class RobinEnergyArmorSkill(RobinArmorSkill):
    ai_nonhostile_throttle_exempt = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("robin_energy_armor", "能源护甲",
                         "耗3新能源；选择全场一名友军，守+1三轮，每个敌方英雄轮末血+1/4。",
                         target_mode="ally")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        target = targets[0]
        missing = max(0.0, target.max_health - target.current_hp) / max(1.0, target.max_health)
        return 28.0 + 95.0 * missing + (20.0 if target.stat("defense") <= 2 else 0.0) - (36.0 if target.has_status("能源护甲") else 0.0)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected_target(battle, actor, payload)
        if not spend_energy(actor, 3):
            raise ActionError("能源护甲需要3个新能源计数点。")
        target.add_status(RobinEnergyArmorStatus(actor.unit_id), source=actor)
        battle.log_public_event(f"{target.name} 获得能源护甲，守+1三轮并在敌轮末回血。",
                                source=actor, target=target)


class RobinCursedArmorSkill(RobinArmorSkill):
    def __init__(self) -> None:
        super().__init__("robin_cursed_armor", "诅咒护甲",
                         "耗3新能源；范内单体破魔，守-1三轮。", target_mode="enemy")

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"ignore_shield": True}

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        target = targets[0]
        if target.magic_immunity:
            return -25.0
        return 35.0 + (32.0 if target.stat("defense") >= 3 else 10.0) - (40.0 if target.has_status("诅咒护甲") else 0.0)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected_target(battle, actor, payload)
        if not spend_energy(actor, 3):
            raise ActionError("诅咒护甲需要3个新能源计数点。")
        applied = apply_piercing_status_effect(
            battle, actor, target, action_name=self.name,
            status=RobinCursedArmorStatus(), is_skill=True,
            tags={"skill", self.code},
        )
        if applied:
            battle.log_public_event(f"{target.name} 受到诅咒护甲，守-1三轮。",
                                    source=actor, target=target)


class RobinSunlightStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("炎阳普照", defense_delta=3, duration=3,
                         description="守+3，持续3个本人回合。")


class RobinSunlightSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("robin_sunlight", "炎阳普照",
                         "本战一次；本轮不能普攻，自己及周围9×9友军守+3三轮。",
                         max_uses_per_battle=1, target_mode="self")

    def allies(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id)
                if (unit is actor or battle.effect_recipient(unit) is unit) and _near(battle, actor, unit, 4)]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        allies = self.allies(battle, actor)
        return {"cells": positions_to_dict([cell for unit in allies for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in allies],
                "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.allies(battle, actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        allies = self.allies(battle, actor)
        value = sum(38.0 + (22.0 if unit.current_hp < unit.max_health / 2 else 0.0)
                    for unit in allies if not unit.has_status("炎阳普照"))
        return value - (60.0 if actor.attacks_used < actor.attack_actions_per_turn() else 10.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for unit in list(self.allies(battle, actor)):
            unit.add_status(RobinSunlightStatus(), source=actor)
        actor.add_status(FlagStatus("炎阳禁攻", "cannot_attack", duration=1,
                                    description="施放炎阳普照的本轮不能普攻。"))
        battle.log_public_event(f"{actor.name} 施放炎阳普照，周围友军守+3，本轮不能普攻。", source=actor)


class RobinTurnEnergyAttack(StatusEffect):
    def __init__(self, bonus: int) -> None:
        super().__init__("新能源进攻次数", f"本轮普攻次数+{bonus}。",
                         duration=1, tick_scope="owner_turn_end")
        self.bonus = bonus

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + self.bonus


class RobinEnergyAttackTrait(Trait):
    def __init__(self) -> None:
        super().__init__("新能源连攻", "每本人回合开始时，本轮普攻次数+当前新能源点数。")

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.add_status(RobinTurnEnergyAttack(energy_of(self.owner)))


class RobinSunlightResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("炎阳重置", "周围9×9有对方武将真正被破坏时重置大招。")

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        actor = self.owner
        if (actor is None or not _present(actor) or destroyed_unit.player_id == actor.player_id
                or destroyed_unit.is_summon or destroyed_unit.is_clone):
            return
        if not any(max(abs(cell.x - body.x), abs(cell.y - body.y)) <= 4
                   for cell in destroyed_unit.last_destroyed_cells for body in battle.unit_cells(actor)):
            return
        skill = next((skill for skill in actor.skills if skill.code == "robin_sunlight"), None)
        if skill is not None and skill.uses_this_battle:
            skill.uses_this_battle = 0
            skill.cooldown_remaining = 0
            battle.log_public_event(f"{actor.name} 因附近敌将被破坏重置炎阳普照。", source=actor, target=destroyed_unit)

