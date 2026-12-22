"""R144: dangerous recovery, motion punishment, stimulants, and a rescue ritual."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, MoveContext, Position,
    Skill, StatusEffect, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


def _target(battle: Battle, payload: dict[str, Any]) -> Unit | None:
    return battle.units.get(str(payload.get("resolved_target_unit_id")
                                or payload.get("target_unit_id") or ""))


class DoctorTargetSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and (unit is actor or battle.unit_target_in_range_and_line(
                    actor, unit, actor.targeting_range()))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "没有合法的施术对象。"
        if payload and payload.get("target_unit_id"):
            target = battle.units.get(str(payload["target_unit_id"]))
            if target not in self.targets(battle, actor):
                return False, "对象不在当前技能范围内。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets
                                             for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = _target(battle, payload)
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        return -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = _target(battle, payload)
        if target not in self.targets(battle, actor):
            battle.log_public_event(f"{self.name}的对象已不在有效范围内。", source=actor)
            return
        recipient = battle.effect_recipient(target)
        ctx = battle.validate_target(
            actor, recipient, action_name=self.name, is_skill=True,
            is_hostile=recipient.player_id != actor.player_id,
            tags={"skill", self.code})
        if ctx.cancelled:
            battle.log_public_event(ctx.reason, source=actor, target=recipient)
            return
        self.apply(battle, actor, ctx.target)

    def apply(self, battle: Battle, actor: Unit, target: Unit) -> None:
        raise NotImplementedError


class MaliciousManaStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("恶意回魔后遗症", "不能回魔；每本人进攻轮末失魔3，降至0时解除。")

    def modify_mana_gain_amount(self, amount: float) -> float:
        if self.owner is not None and self.owner.current_mana <= 0:
            self.owner.remove_status(self)
            return amount
        return 0.0 if amount > 0 else amount

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if owner is None or not battle.unit_belongs_to_current_turn(owner):
            return
        lost = owner.drain_mana(3)
        battle.log_public_event(f"{owner.name} 的恶意回魔后遗症使魔-{lost:g}。", target=owner)
        if owner.current_mana <= 0:
            owner.remove_status(self, battle)


class MaliciousManaSkill(DoctorTargetSkill):
    def __init__(self) -> None:
        super().__init__("malicious_mana", "恶意回魔",
                         "每本人轮一次；命中者先回满魔，之后不能回魔、每本人进攻轮末失魔3至0。",
                         max_uses_per_turn=1, target_mode="unit")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = _target(battle, payload)
        if target not in self.targets(battle, actor) or target.magic_immunity:
            return -1000.0
        if target.get_status("恶意回魔后遗症") is not None:
            return -1000.0
        deficit = max(0.0, target.max_mana() - target.current_mana)
        if target.player_id == actor.player_id:
            return deficit * 48.0 - 90.0 if deficit > 2 else -1000.0
        return 30.0 if target.current_mana >= 3 and deficit < 1 else -1000.0

    def apply(self, battle: Battle, actor: Unit, target: Unit) -> None:
        old = target.get_status("恶意回魔后遗症")
        if old is not None:
            target.remove_status(old, battle)
        gained = target.gain_mana(target.max_mana() - target.current_mana)
        target.add_status(MaliciousManaStatus(), source=actor)
        battle.log_public_event(f"{target.name} 恶意回魔先回魔{gained:g}，随后不能回魔。",
                                source=actor, target=target)


def _torture_hit(battle: Battle, actor: Unit, queued: Any) -> None:
    target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
    if not _present(target):
        return
    original = battle.units.get(str(queued.payload.get("doctor_source_id") or ""))
    battle.resolve_damage(DamageContext(
        source=original or actor, target=target, attack_power=3,
        is_skill=True, action_name="拷问轮位移伤害",
        tags={"skill", "torture_wheel", "movement_followup"},
    ))


class TortureWheelStatus(StatusEffect):
    def __init__(self, source_id: str) -> None:
        super().__init__("拷问轮", "速+3；每次实际位移后受到按攻3结算的伤害。")
        self.source_id = source_id

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 3 if stat_name == "speed" else value

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if owner is None or ctx.unit is not owner or ctx.cancelled or ctx.start == ctx.end:
            return
        source = battle.units.get(self.source_id)
        actor = source if _present(source) else owner
        battle.queue_skill_effect_action(
            actor=actor, display_name="拷问轮位移伤害", effect_code="torture_wheel_hit",
            target_units=[owner], include_cell_units=False,
            payload={"target_unit_id": owner.unit_id,
                     "doctor_source_id": self.source_id, "attack_power": 3},
            hostile=source is not None and source.player_id != owner.player_id,
            effect_resolver=_torture_hit,
        )


class TortureWheelSkill(DoctorTargetSkill):
    def __init__(self) -> None:
        super().__init__("torture_wheel", "拷问轮",
                         "每本人轮一次；命中者速+3，每次实际位移后受到按攻3结算的伤害。",
                         max_uses_per_turn=1, target_mode="unit")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = _target(battle, payload)
        if target not in self.targets(battle, actor) or target.magic_immunity:
            return -1000.0
        if target.get_status("拷问轮") is not None:
            return -1000.0
        if target.player_id == actor.player_id:
            protected = target.get_status("病医仪式") is not None
            return 35.0 if protected and target.stat("speed") <= 3 else -1000.0
        amount = battle.damage_rule.calculate_damage(3, target.stat("defense"))
        damage = target.damage_fraction_after_limits(amount) if not target.total_shields() else 0.0
        return (48.0 if damage >= target.current_hp else 20.0 * damage) - target.stat("speed") * 2.0

    def apply(self, battle: Battle, actor: Unit, target: Unit) -> None:
        old = target.get_status("拷问轮")
        if old is not None:
            target.remove_status(old, battle)
        target.add_status(TortureWheelStatus(actor.unit_id), source=actor)
        battle.log_public_event(f"{target.name} 被装上拷问轮，速+3，位移后受到按攻3结算的伤害。",
                                source=actor, target=target)


class StimulantStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("兴奋剂", "先攻+2，之后每本人进攻轮初攻-1，最低到相对原值-4。")
        self.attack_change = 2

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + self.attack_change if stat_name == "attack" else value

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and self.attack_change > -4:
            self.attack_change -= 1
            battle.log_public_event(f"{owner.name} 的兴奋剂消退，攻变化现为{self.attack_change:+g}。",
                                    target=owner)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["attack_change"] = self.attack_change
        return data


class StimulantSkill(DoctorTargetSkill):
    def __init__(self) -> None:
        super().__init__("stimulant", "兴奋剂",
                         "费1.5魔、每本人轮一次；命中者攻+2，后续每本人进攻轮初攻-1至相对-4，最低攻1。",
                         mana_cost=1.5, max_uses_per_turn=1, target_mode="unit")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = _target(battle, payload)
        if target not in self.targets(battle, actor) or target.magic_immunity:
            return -1000.0
        if target.player_id != actor.player_id or target.get_status("兴奋剂") is not None:
            return -1000.0
        if target.attacks_used >= target.attack_actions_per_turn():
            return -1000.0
        available = any(_present(enemy) and battle.unit_target_in_range_and_line(
            target, enemy, target.targeting_range()) for enemy in battle.enemy_units(actor.player_id))
        return 165.0 + target.stat("attack") * 10.0 if available else -1000.0

    def apply(self, battle: Battle, actor: Unit, target: Unit) -> None:
        target.add_status(StimulantStatus(), source=actor)
        battle.log_public_event(f"{target.name} 使用兴奋剂，当前攻+2，之后逐轮衰减。",
                                source=actor, target=target)


class MedicalRitualStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("病医仪式", "3本人轮攻守速+2，不受伤害，也不能回血或回魔。",
                         duration=3, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 2 if stat_name in {"attack", "defense", "speed"} else value

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner:
            ctx.cancelled = True
            ctx.reason = "病医仪式期间不受伤害。"

    def on_before_heal(self, battle: Battle, ctx: HealContext) -> None:
        if ctx.target is self.owner:
            ctx.cancelled = True
            ctx.reason = "病医仪式期间不能回复。"

    def modify_mana_gain_amount(self, amount: float) -> float:
        return 0.0 if amount > 0 else amount


class MedicalRitualSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("medical_ritual", "病医仪式",
                         "大招：周围7×7当前友军血设为满血1/16，3本人轮攻守速+2、不受伤害、不能回复。",
                         max_uses_per_battle=1, target_mode="self")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return sorted({cell.offset(dx, dy) for cell in battle.unit_cells(actor)
                       for dx in range(-3, 4) for dy in range(-3, 4)
                       if battle.in_bounds(cell.offset(dx, dy))},
                      key=lambda cell: (cell.y, cell.x))

    def allies(self, battle: Battle, actor: Unit, cells: list[Position] | None = None) -> list[Unit]:
        area = set(self.cells(battle, actor) if cells is None else cells)
        return [unit for unit in battle.effect_units(battle.player_units(actor.player_id))
                if _present(unit) and any(cell in area for cell in battle.unit_cells(unit))]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        allies = self.allies(battle, actor)
        return {"cells": positions_to_dict(self.cells(battle, actor)),
                "target_unit_ids": [unit.unit_id for unit in allies],
                "secondary_cells": [], "requires_target": False}

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.cells(battle, actor)
        return {"medical_ritual_cells": positions_to_dict(cells),
                "medical_ritual_targets": [unit.unit_id for unit in self.allies(battle, actor, cells)]}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        if "medical_ritual_cells" in payload:
            return battle.payload_positions(payload, "medical_ritual_cells")
        return self.cells(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        units = self.allies(battle, actor, self.get_target_cells_for_payload(battle, actor, payload))
        if "medical_ritual_targets" not in payload:
            return units
        declared = set(payload["medical_ritual_targets"])
        return [unit for unit in units if unit.unit_id in declared]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        allies = [unit for unit in self.allies(battle, actor)
                  if unit.get_status("病医仪式") is None]
        if not allies:
            return -1000.0
        critical = sum(unit.current_hp <= 0.25 for unit in allies)
        if critical:
            return 560.0 + critical * 80.0 + len(allies) * 15.0
        return -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target.get_status("病医仪式") is not None:
                continue
            hit = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                         is_hostile=False, resolve_defenses=False,
                                         record_effect_on_validation=False, tags={"skill", self.code})
            if hit.cancelled or hit.target.get_status("病医仪式") is not None:
                continue
            target = hit.target
            target.current_hp = round(target.max_health / 16, 4)
            target.add_status(MedicalRitualStatus(), source=actor)
            battle.log_public_event(f"{target.name} 的血变为满血1/16，进入病医仪式。",
                                    source=actor, target=target)
