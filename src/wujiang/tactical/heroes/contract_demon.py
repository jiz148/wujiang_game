"""R121 契约恶魔: linked contract, chosen trait release and blood array."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, Skill, StatusEffect,
    Trait, Unit,
)
from wujiang.tactical.heroes.common import FlyingTrait, positions_to_dict
from wujiang.tactical.heroes.mechanics.foundation import LargePierceSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


class ContractWhirlwindSkill(LargePierceSkill):
    def __init__(self) -> None:
        super().__init__(line_length=3, code="contract_whirlwind", name="旋风")


class DemonContractStatus(StatusEffect):
    def __init__(self, partner_id: str, contract_id: str) -> None:
        super().__init__("恶魔契约", "双方攻守+1；每个本人的回合仅能使用一次主动技能。")
        self.partner_id = partner_id
        self.contract_id = contract_id

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in {"attack", "defense"} else value

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if skill.timing == "active" and actor.performed_active_skill:
            return True, "恶魔契约每个本人回合只允许一次主动技能。"
        return False, ""

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if self.owner is not None and destroyed_unit.unit_id in {self.owner.unit_id, self.partner_id}:
            _clear_contract(battle, self.contract_id)


def _clear_contract(battle: Battle, contract_id: str) -> None:
    for unit in battle.all_units():
        for status in tuple(unit.statuses):
            if isinstance(status, DemonContractStatus) and status.contract_id == contract_id:
                unit.remove_status(status, battle)


class DemonContractSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("demon_contract", "恶魔契约",
                         "每本人轮一次；与另一友军攻守各+1，双方每轮最多使用一次主动技能；重签撤销旧契约。",
                         max_uses_per_turn=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if unit is not actor and unit.player_id == actor.player_id
                and not unit.is_summon and _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError("恶魔契约需要选择当前范内的另一名己方武将。")
        return target

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "当前范内没有可签约的其他友军。"
        if payload and payload.get("target_unit_id"):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.selected(battle, actor, payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id, "x": unit.position.x, "y": unit.position.y}
                for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        current = next((status for status in actor.statuses if isinstance(status, DemonContractStatus)), None)
        if current is not None and current.partner_id == target.unit_id:
            return -1000.0
        active_count = sum(skill.timing == "active" for skill in target.action_skills())
        value = 72.0 + target.stat("attack") * 5.0 - active_count * 9.0
        if current is not None:
            value -= 68.0
        return value if value > 10 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected(battle, actor, payload)
        for old in tuple(actor.statuses):
            if isinstance(old, DemonContractStatus):
                _clear_contract(battle, old.contract_id)
        contract_id = f"{actor.unit_id}:{battle.turn_number}:{self.uses_this_battle}"
        first = DemonContractStatus(target.unit_id, contract_id)
        second = DemonContractStatus(actor.unit_id, contract_id)
        actor.add_status(first, source=actor)
        target.add_status(second, source=actor)
        if first not in actor.statuses or second not in target.statuses:
            _clear_contract(battle, contract_id)
            return
        battle.log_public_event(f"{actor.name} 与 {target.name} 订立恶魔契约。", source=actor, target=target)


class ReleasedTraitStatus(StatusEffect):
    def __init__(self, trait: Trait) -> None:
        super().__init__("契约解除", f"以下特性暂停至自己的下个回合开始。{trait.original_text() or trait.description}")
        self.trait = trait

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        if self.trait not in owner.traits and owner.alive:
            owner.traits.append(self.trait.bind(owner))
        if isinstance(self.trait, FlyingTrait):
            FlyingTrait.refresh_flight_state(owner)
        owner.remove_status(self, battle)


class ContractReleaseSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("contract_release", "契约解除",
                         "选择自身一项源生特性暂时取消至下一本人轮开始，重置本轮普通攻击次数。",
                         target_mode="self")

    @staticmethod
    def traits(actor: Unit) -> list[Trait]:
        held = {status.trait for status in actor.statuses if isinstance(status, ReleasedTraitStatus)}
        return [trait for trait in actor.traits if trait not in held]

    def selected(self, actor: Unit, payload: dict[str, Any]) -> Trait:
        candidates = self.traits(actor)
        code = str(payload.get("option_code") or "")
        for index, trait in enumerate(candidates):
            if code == f"trait:{index}:{trait.name}":
                return trait
        raise ActionError("契约解除须选择一项仍有效的源生特性。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.traits(actor):
            return False, "已没有可暂时取消的源生特性。"
        if payload and payload.get("option_code"):
            try:
                self.selected(actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False,
                "selection": {"mode": "option", "prompt": "选择暂时取消的一项自身源生特性。",
                              "options": [{"code": f"trait:{i}:{trait.name}", "label": trait.name}
                                          for i, trait in enumerate(self.traits(actor))]}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "option_code": f"trait:{i}:{trait.name}"}
                for i, trait in enumerate(self.traits(actor))]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            trait = self.selected(actor, payload)
        except ActionError:
            return -1000.0
        if actor.attacks_used <= 0 or actor.position is None:
            return -1000.0
        can_hit = any(unit.position is not None and unit.player_id != actor.player_id
                      and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                      for unit in battle.all_units() if _present(unit))
        if not can_hit:
            return -1000.0
        penalty = 25.0 if isinstance(trait, FlyingTrait) else 12.0
        return max(1.0, actor.stat("attack") * 22.0 - penalty)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        trait = self.selected(actor, payload)
        label = trait.display_label()
        actor.traits.remove(trait)
        trait.on_owner_removed(battle)
        if isinstance(trait, FlyingTrait):
            actor.has_flying = (any(isinstance(item, FlyingTrait) for item in actor.traits)
                                or any(getattr(status, "provides_temporary_flight", False)
                                       for status in actor.statuses))
            actor.ignore_units_while_moving = (actor.has_flying or any(
                getattr(item, "grants_pass_through", False) for item in actor.traits))
        actor.add_status(ReleasedTraitStatus(trait), source=actor)
        actor.attacks_used = 0
        battle.log_public_event(f"{actor.name} 暂时解除{label}，重置本轮普攻次数。", source=actor)


class ContractBloodArraySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    excludes_caster_from_effect = False

    def __init__(self) -> None:
        super().__init__("contract_blood_array", "契约血阵",
                         "费2魔；破魔；周围5×5内双方及自身各失血1/4。",
                         mana_cost=2, target_mode="self")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), 2)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.cells(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells)],
                "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.cells(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.cells(battle, actor))

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        score = -15.0
        for unit in self.get_target_units_for_payload(battle, actor, payload):
            if unit is not actor and unit.magic_immunity:
                continue
            loss = min(unit.current_hp, 0.25)
            score += (1 if unit.player_id != actor.player_id else -1) * loss * 260.0
            if loss >= unit.current_hp:
                score += 80.0 if unit.player_id != actor.player_id else -100.0
        return score if score > 15 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        for target in sorted(targets, key=lambda unit: unit is actor):
            if not _present(target):
                continue
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=0, raw_damage=0.25,
                ignore_shield=True, is_skill=True, action_name=self.name,
                tags={"skill", self.code},
            ))


class ContractEnemyTurnRecoveryTrait(Trait):
    def __init__(self) -> None:
        super().__init__("契约回生", "每个敌方武将进攻回合结束时按存活敌方武将数恢复血。")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if not _present(owner) or ended_player_id == owner.player_id:
            return
        count = sum(1 for unit in battle.enemy_units(owner.player_id)
                    if _present(unit) and not unit.is_summon and not unit.is_clone)
        if count:
            battle.heal(HealContext(source=owner, target=owner, amount=count / 4,
                                    action_name=self.name))


class ContractEnemyTurnManaTrait(Trait):
    def __init__(self) -> None:
        super().__init__("契约回魔", "每个敌方武将进攻回合结束时按存活敌方武将数恢复魔。")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if not _present(owner) or ended_player_id == owner.player_id:
            return
        count = sum(1 for unit in battle.enemy_units(owner.player_id)
                    if _present(unit) and not unit.is_summon and not unit.is_clone)
        if count:
            owner.gain_mana(count)
