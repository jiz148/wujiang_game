"""R039 独行者四月一日: source-owned control and resource rules."""

from __future__ import annotations

from copy import copy
import hashlib
import json
import re
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleComponent, BattleFieldEffect, DamageContext, Position,
    Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import FlyingTrait, positions_to_dict
from wujiang.tactical.heroes.ai_candidate_plan import RANKED_CANDIDATES
from wujiang.tactical.heroes.mechanics.area_helpers import (
    area_patterns_preview, combined_remote_rectangle_patterns,
)
from wujiang.tactical.heroes.mechanics.declared_area import DeclaredAreaSkillMixin
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect
from wujiang.tactical.skill_damage_catalog import skill_declares_damage


def _smoke_denies_skill(skill: Skill) -> bool:
    if skill_declares_damage(skill):
        return True
    # Some older source-owned direct HP-loss skills never entered the immediate
    # damage catalog. Their printed effect is still damaging for this field.
    return bool(re.search(r"失血|扣血|减血|伤\s*\d|(?:造成|给予)[^。；]{0,24}伤|生命(?:值)?\s*[-－−]",
                          skill.description))


class WatanukiAttackPointTrait(Trait):
    def __init__(self) -> None:
        super().__init__("四月一日魔力点", "每次完成普通攻击后魔力点+1。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is self.owner:
            gained = actor.gain_mana_points(1)
            if gained:
                battle.log_public_event(f"{actor.name} 普攻后魔力点+{gained:g}。", source=actor)


class WatanukiDoubleManaField(BattleFieldEffect):
    def __init__(self, owner_id: str) -> None:
        super().__init__("四月一日双费", "其他单位施放影响本将的技能时，整次技能魔费加倍。")
        self.owner_id = owner_id

    def modify_skill_mana_cost(self, battle: Battle, actor: Unit, skill: Skill,
                               payload: dict[str, Any] | None, cost: float) -> float:
        owner = battle.units.get(self.owner_id)
        if (owner is None or not owner.alive or owner.banished or owner.position is None
                or actor is owner or not payload or cost <= 0):
            return cost
        try:
            targets = skill.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return cost
        return cost * 2 if any(battle.effect_recipient(target) is owner for target in targets) else cost

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["source_unit_id"] = self.owner_id
        return data


class WatanukiDoubleManaTrait(Trait):
    def __init__(self) -> None:
        super().__init__("四月一日双费", "其他单位的技能若影响本将，整次技能魔费加倍。")
        self.field_id: str | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is not None:
            field = WatanukiDoubleManaField(self.owner.unit_id)
            battle.add_field_effect(field)
            self.field_id = field.component_id

    def on_owner_removed(self, battle: Battle) -> None:
        for field in list(battle.field_effects):
            if field.component_id == self.field_id:
                battle.remove_field_effect(field)


class WatanukiSmokeField(BattleFieldEffect):
    def __init__(self, owner_id: str, cells: list[Position], expires_round: int) -> None:
        super().__init__("特级烟雾", "区域内不能普通攻击或使用会造成生命伤害的技能，持续2轮。")
        self.owner_id = owner_id
        self.cells = list(cells)
        self.expires_round = expires_round

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.cells)

    def board_marker(self, battle: Battle) -> str:
        return "烟"

    def contains(self, battle: Battle, actor: Unit) -> bool:
        if actor.banished or actor.position is None:
            return False
        area = set(self.cells)
        return any(cell in area for cell in battle.unit_cells(actor))

    def can_attack_target(self, battle: Battle, actor: Unit, target: Unit) -> tuple[bool, str]:
        return (False, "处于特级烟雾中，不能普通攻击。") if self.contains(battle, actor) else (True, "")

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if self.contains(battle, actor) and _smoke_denies_skill(skill):
            return True, "处于特级烟雾中，不能使用伤害技能。"
        return False, ""

    def ai_requires_skill_candidate_legality(self, battle: Battle, actor: Unit,
                                             skill: Skill) -> bool:
        return self.contains(battle, actor) and _smoke_denies_skill(skill)

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if battle.round_number >= self.expires_round:
            battle.remove_field_effect(self)


class WatanukiSmokeSkill(DeclaredAreaSkillMixin, Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_candidate_plan = RANKED_CANDIDATES

    def __init__(self) -> None:
        super().__init__("advanced_smoke_bomb", "特级烟雾弹",
                         "本场一次，随时选5×5区域；其中单位两轮内不能普攻或使用伤害技能。",
                         target_mode="cell", timing="instant", max_uses_per_battle=1)

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return combined_remote_rectangle_patterns(battle, actor, [(5, 5)])

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: Any) -> dict[str, Any]:
        return self.preview(battle, actor)

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: Any, option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{**payload, "type": "chain_react", "action_code": self.code}
                for payload in self.ai_payload_candidates(battle, actor, option)]

    def ai_lightweight_reaction_candidates(self, battle: Battle, actor: Unit,
                                           queued_action: Any) -> list[tuple[float, dict[str, Any]]]:
        return [(self.ai_payload_value(battle, actor, payload), payload)
                for payload in self.ai_reaction_payloads(battle, actor, queued_action, {})]

    def ai_reaction_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        battle.add_field_effect(WatanukiSmokeField(actor.unit_id, cells, battle.round_number + 2))
        battle.log_public_event(f"{actor.name} 投出特级烟雾弹，持续2轮。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "cells": positions_to_dict(cells)}
                    for cells in self.patterns(battle, actor)]
        ranked = sorted(payloads, key=lambda item: self.ai_payload_value(battle, actor, item),
                        reverse=True)
        return [item for item in ranked[:24]
                if self.ai_payload_value(battle, actor, item) > 0]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = set(self.chosen_cells(battle, actor, payload))
        except (ActionError, TypeError, ValueError):
            return -1000.0
        score = 0.0
        for unit in battle.all_units():
            if not unit.alive or unit.banished or unit.position is None:
                continue
            if not any(cell in cells for cell in battle.unit_cells(unit)):
                continue
            denied = (0.0 if unit.cannot_attack else 28.0)
            denied += min(3, sum(skill.timing == "active" and _smoke_denies_skill(skill)
                                 for skill in unit.skills)) * 17.0
            score += denied if unit.player_id != actor.player_id else -denied * 1.25
        return score - 15.0

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class WatanukiSpaceReturnStatus(StatusEffect):
    def __init__(self, caster_id: str, borrowed_id: str) -> None:
        super().__init__("欺骗空间借用", "重新出现时撤回施术者临时取得的特性。")
        self.caster_id = caster_id
        self.borrowed_id = borrowed_id

    def on_owner_restored(self, battle: Battle) -> None:
        caster = battle.units.get(self.caster_id)
        if caster is not None:
            borrowed = next((trait for trait in caster.traits
                             if trait.component_id == self.borrowed_id), None)
            if borrowed is not None:
                caster.traits.remove(borrowed)
                borrowed.on_owner_removed(battle)
                if isinstance(borrowed, FlyingTrait):
                    _refresh_borrowed_flight(caster)
        if self.owner is not None:
            self.owner.remove_status(self, battle)


class WatanukiDeceptiveSpaceSkill(Skill):
    public_grant_note = "借用 2 轮，目标返场时归还"
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("deceptive_space", "欺骗空间",
                         "随时花1魔力点使一个单位消失2轮，暂借该单位一项公开特性至其返场。",
                         target_mode="unit", timing="instant")

    def available_traits(self, target: Unit) -> list[Trait]:
        return [trait for trait in target.traits
                if not getattr(trait, "hidden", False)
                and not getattr(trait, "_watanuki_borrowed_from", None)]

    def choices(self, battle: Battle, actor: Unit) -> list[tuple[Unit, Trait]]:
        options = []
        for target in battle.all_units():
            if (not target.alive or target.banished or target.position is None
                    or target.is_summon or target.is_clone
                    or not battle.unit_can_be_selected(target, actor=actor)[0]
                    or not battle.unit_target_in_range_and_line(actor, target, actor.targeting_range())):
                continue
            options.extend((target, trait) for trait in self.available_traits(target))
        return options

    @staticmethod
    def option_code(trait: Trait) -> str:
        return f"trait:{trait.component_id}"

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[Unit, Trait]:
        target_id = str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or "")
        option = str(payload.get("option_code") or "")
        for target, trait in self.choices(battle, actor):
            if target.unit_id == target_id and self.option_code(trait) == option:
                return target, trait
        raise ActionError("欺骗空间须选择范内单位及其一项公开特性。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.mana_points < 1:
            return False, "欺骗空间需要1魔力点。"
        if not self.choices(battle, actor):
            return False, "范内没有可借用的公开特性。"
        if payload and (payload.get("option_code") or payload.get("target_unit_id")):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self.choices(battle, actor)
        targets = list(dict.fromkeys(target for target, _ in choices))
        return {"cells": positions_to_dict([cell for target in targets
                                            for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": True,
                              "prompt": "先选单位，再选要暂借的一项公开特性。",
                              "options_by_target": {
                                  target.unit_id: [{"code": self.option_code(trait),
                                                    "label": trait.name}
                                                   for unit, trait in choices if unit is target]
                                  for target in targets}}}

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: Any) -> dict[str, Any]:
        return self.preview(battle, actor)

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: Any) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if actor.mana_points < 1:
            return False, "欺骗空间需要1魔力点。"
        return (True, "") if self.choices(battle, actor) else (False, "范内没有可借用的公开特性。")

    def can_react_with_payload(self, battle: Battle, actor: Unit,
                               queued_action: Any,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        try:
            self.selected(battle, actor, payload or {})
        except ActionError as exc:
            return False, str(exc)
        return True, ""

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: Any, option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{**payload, "type": "chain_react", "action_code": self.code}
                for payload in self.ai_payload_candidates(battle, actor, option)]

    def ai_lightweight_reaction_candidates(self, battle: Battle, actor: Unit,
                                           queued_action: Any) -> list[tuple[float, dict[str, Any]]]:
        return [(self.ai_payload_value(battle, actor, payload), payload)
                for payload in self.ai_reaction_payloads(battle, actor, queued_action, {})]

    def ai_reaction_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target_id = str(payload.get("target_unit_id") or "")
        return [target for target, _ in self.choices(battle, actor)
                if target.unit_id == target_id][:1]

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for target in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(target)]

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        actor.spend_mana_points(1)
        super().prepay_resources(battle, actor, payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, definition = self.selected(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{actor.name} 的欺骗空间因目标或特性变化而失效。", source=actor)
            return
        checked = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=target.player_id != actor.player_id,
                                         damage_target=False, tags={"skill", self.code})
        if (checked.cancelled or checked.target is not target
                or target.skill_non_damage_effects_blocked()):
            return
        battle.banish_unit(target, 2)
        if not target.banished:
            return
        build = getattr(target, "build_traits", None)
        fresh = (next((trait for trait in build() if trait.name == definition.name), None)
                 if callable(build) else None)
        if fresh is None:
            fresh = copy(definition)
            BattleComponent.__init__(fresh, fresh.name, fresh.description)
        fresh._watanuki_borrowed_from = target.unit_id
        fresh.inherit_source_text(definition)
        actor.traits.append(fresh.bind(actor))
        fresh.on_enter_battle(battle)
        target.add_status(WatanukiSpaceReturnStatus(actor.unit_id, fresh.component_id), source=actor)
        battle.log_public_event(f"{actor.name} 使{target.name}消失并暂借其{definition.display_label()}。",
                                source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "option_code": self.option_code(trait)}
                for target, trait in self.choices(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target, trait = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if target.player_id == actor.player_id or target is actor:
            return -1000.0
        threat = target.stat("attack") * 8.0 + target.stat("speed") * 5.0
        borrowed = 20.0 if isinstance(trait, FlyingTrait) else 8.0
        return threat + borrowed - 18.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


def _refresh_borrowed_flight(unit: Unit) -> None:
    FlyingTrait.refresh_flight_state(unit)
    if not any(isinstance(trait, FlyingTrait) for trait in unit.traits):
        unit.has_flying = any(getattr(status, "provides_temporary_flight", False)
                              for status in unit.statuses)
        unit.ignore_units_while_moving = unit.has_flying or any(
            getattr(trait, "grants_pass_through", False) for trait in unit.traits
            if not unit.innate_traits_suppressed())


class WatanukiPlunderTargetStatus(StatusEffect):
    def __init__(self, caster_id: str) -> None:
        super().__init__(f"豪夺:{caster_id}", "一项公开技能或特性暂时被豪夺。")
        self.caster_id = caster_id


class WatanukiPlunderReceipt(StatusEffect):
    def __init__(self, target_id: str, original: Skill | Trait,
                 borrowed: Skill | Trait, marker_id: str) -> None:
        label = borrowed.display_label() if isinstance(borrowed, Trait) else borrowed.name
        text = (original.original_text() or original.description) if isinstance(original, Trait) else ""
        super().__init__("豪夺持有", f"暂时持有{label}，第三个本人轮末返还。{text}",
                         duration=3, tick_scope="owner_turn_end")
        self.target_id = target_id
        self.original = original
        self.borrowed = borrowed
        self.marker_id = marker_id

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        target = battle.units.get(self.target_id)
        if (target is not None and isinstance(self.original, Skill)
                and battle.unit_belongs_to_current_turn(target)
                and self.original.cooldown_remaining > 0):
            self.original.cooldown_remaining -= 1

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        target = battle.units.get(self.target_id)
        if owner is not None:
            holder = owner.skills if isinstance(self.borrowed, Skill) else owner.traits
            if self.borrowed in holder:
                holder.remove(self.borrowed)
                self.borrowed.on_owner_removed(battle)
                if isinstance(self.borrowed, FlyingTrait):
                    _refresh_borrowed_flight(owner)
        if target is not None:
            original_holder = target.skills if isinstance(self.original, Skill) else target.traits
            if self.original not in original_holder:
                original_holder.append(self.original)
                self.original.on_enter_battle(battle)
                if isinstance(self.original, FlyingTrait):
                    _refresh_borrowed_flight(target)
            marker = next((status for status in target.statuses
                           if status.component_id == self.marker_id), None)
            if marker is not None:
                target.remove_status(marker, battle)
        if owner is not None and target is not None:
            label = self.original.display_label() if isinstance(self.original, Trait) else self.original.name
            battle.log_public_event(f"{target.name} 已从{owner.name}收回{label}。",
                                    source=owner, target=target)


class WatanukiPlunderSkill(Skill):
    public_grant_note = "暂持 3 个本人轮"
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("plunder", "豪夺",
                         "每3本人轮一次；破魔夺取可见敌将一项技能或特性，暂持3本人轮；同名技能本战不能再夺。",
                         cooldown_turns=3, target_mode="enemy")
        self.stolen_skill_names: set[str] = set()

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def choices(self, battle: Battle, actor: Unit) -> list[tuple[Unit, Skill | Trait]]:
        options = []
        for target in battle.enemy_units(actor.player_id):
            if (not target.alive or target.banished or target.position is None
                    or target.is_summon or target.is_clone
                    or not battle.unit_can_be_selected(target, actor=actor)[0]
                    or not battle.unit_target_in_range_and_line(actor, target, actor.targeting_range())):
                continue
            options.extend((target, skill) for skill in target.skills
                           if (not getattr(skill, "hidden", False)
                               and skill.name not in self.stolen_skill_names
                               and skill.code not in actor.skill_map()))
            options.extend((target, trait) for trait in target.traits
                           if not getattr(trait, "hidden", False))
        return options

    @staticmethod
    def option_code(component: Skill | Trait) -> str:
        return f"{component.kind}:{component.component_id}"

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[Unit, Skill | Trait]:
        target_id = str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or "")
        option = str(payload.get("option_code") or "")
        for target, component in self.choices(battle, actor):
            if target.unit_id == target_id and self.option_code(component) == option:
                return target, component
        raise ActionError("豪夺须选择范内可见敌将及其一项尚可夺取的技能或特性。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.choices(battle, actor):
            return False, "范内没有可夺取的公开技能或特性。"
        if payload and (payload.get("target_unit_id") or payload.get("option_code")):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self.choices(battle, actor)
        targets = list(dict.fromkeys(target for target, _ in choices))
        return {"cells": positions_to_dict([cell for target in targets
                                            for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": True,
                              "prompt": "先选敌将，再选要夺走的公开技能或特性。",
                              "options_by_target": {
                                  target.unit_id: [{"code": self.option_code(component),
                                                    "label": f"{component.name}（{component.kind}）"}
                                                   for unit, component in choices if unit is target]
                                  for target in targets}}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target_id = str(payload.get("target_unit_id") or "")
        return [target for target, _ in self.choices(battle, actor)
                if target.unit_id == target_id][:1]

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for target in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(target)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, original = self.selected(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{actor.name} 的豪夺因目标或能力变化而失效。", source=actor)
            return
        marker = WatanukiPlunderTargetStatus(actor.unit_id)
        if not apply_piercing_status_effect(battle, actor, target, action_name=self.name,
                                            status=marker, is_skill=True,
                                            tags={"skill", "plunder"}, cannot_evade=False):
            return
        label = original.display_label() if isinstance(original, Trait) else original.name
        if isinstance(original, Skill):
            target.skills.remove(original)
            original.on_owner_removed(battle)
            build = getattr(target, "build_skills", None)
            borrowed = (next((item for item in build() if item.code == original.code), None)
                        if callable(build) else None)
            if borrowed is None:
                borrowed = copy(original)
                BattleComponent.__init__(borrowed, borrowed.name, borrowed.description)
            borrowed.uses_this_turn = 0
            borrowed.uses_this_battle = 0
            borrowed.cooldown_remaining = 0
            borrowed._uses_turn_number = None
            actor.skills.append(borrowed.bind(actor))
            self.stolen_skill_names.add(original.name)
        else:
            target.traits.remove(original)
            original.on_owner_removed(battle)
            build = getattr(target, "build_traits", None)
            borrowed = (next((item for item in build() if item.name == original.name), None)
                        if callable(build) else None)
            if borrowed is None:
                borrowed = copy(original)
                BattleComponent.__init__(borrowed, borrowed.name, borrowed.description)
            borrowed.inherit_source_text(original)
            actor.traits.append(borrowed.bind(actor))
            borrowed.on_enter_battle(battle)
            if isinstance(original, FlyingTrait):
                _refresh_borrowed_flight(target)
        actor.add_status(WatanukiPlunderReceipt(target.unit_id, original, borrowed,
                                               marker.component_id), source=actor)
        battle.log_public_event(f"{actor.name} 从{target.name}豪夺【{label}】。",
                                source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "option_code": self.option_code(component)}
                for target, component in self.choices(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target, component = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if isinstance(component, Skill):
            return 35.0 + min(3.0, component.mana_cost) * 6.0
        return 24.0 + min(5.0, target.stat("attack")) * 4.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class WatanukiHypnosisSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hypnosis", "催眠",
                         "费1魔，令范内敌方单位依施术者选择完成一次其自身合法的移动、普攻或主动技能。",
                         mana_cost=1, target_mode="enemy")

    @staticmethod
    def option_code(inner: dict[str, Any]) -> str:
        encoded = json.dumps(inner, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return "action:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:20]

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [target for target in battle.enemy_units(actor.player_id)
                if (target.alive and target.position is not None and not target.banished
                    and not target.is_summon and not target.is_clone
                    and battle.unit_can_be_selected(target, actor=actor)[0]
                    and battle.unit_target_in_range_and_line(actor, target, actor.targeting_range()))]

    def choices(self, battle: Battle, actor: Unit) -> list[tuple[Unit, dict[str, Any], str]]:
        from wujiang.tactical.rooms.ai import attack_payloads_for_action, skill_payloads_for_action

        if getattr(battle, "_hypnosis_choice_depth", 0) >= 2:
            return []
        battle._hypnosis_choice_depth = getattr(battle, "_hypnosis_choice_depth", 0) + 1
        try:
            choices: list[tuple[Unit, dict[str, Any], str]] = []
            for target in self.targets(battle, actor):
                with battle.controlled_action_context(target):
                    snapshot = battle.action_snapshot_for(target)
                    for action in snapshot["actions"]:
                        if not action.get("available"):
                            continue
                        kind = action.get("kind")
                        if kind == "move":
                            payloads = [{"type": "move", "unit_id": target.unit_id,
                                         "x": cell["x"], "y": cell["y"]}
                                        for cell in action.get("preview", {}).get("cells", [])]
                        elif kind == "attack":
                            payloads = attack_payloads_for_action(battle, target, action)
                        elif kind == "skill" and action.get("timing") in {"active", "instant"}:
                            payloads = skill_payloads_for_action(battle, target, action)
                        else:
                            continue
                        for inner in payloads:
                            if inner.get("type") not in {"move", "attack", "skill"}:
                                continue
                            cells = inner.get("cells") or []
                            bounds = (f"→({min(cell['x'] for cell in cells)},{min(cell['y'] for cell in cells)})"
                                      f"–({max(cell['x'] for cell in cells)},{max(cell['y'] for cell in cells)})"
                                      if cells else "")
                            detail = (f"到({inner['x']},{inner['y']})" if kind == "move"
                                      else f"→{battle.units[inner['target_unit_id']].name}"
                                      if inner.get("target_unit_id") in battle.units else bounds)
                            choices.append((target, inner, f"{action.get('name') or kind}{detail}"))
            unique: dict[tuple[str, str], tuple[Unit, dict[str, Any], str]] = {}
            for target, inner, label in choices:
                unique.setdefault((target.unit_id, self.option_code(inner)), (target, inner, label))
            return list(unique.values())
        finally:
            battle._hypnosis_choice_depth -= 1

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[Unit, dict[str, Any]]:
        target_id = str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or "")
        option = str(payload.get("option_code") or "")
        for target, inner, _ in self.choices(battle, actor):
            if target.unit_id == target_id and self.option_code(inner) == option:
                with battle.controlled_action_context(target):
                    battle.build_queued_action(inner)
                return target, inner
        raise ActionError("催眠须选择目标及其当前合法的完整行动。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.choices(battle, actor):
            return False, "范内没有可催眠的合法行动。"
        if payload and (payload.get("target_unit_id") or payload.get("option_code")):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self.choices(battle, actor)
        targets = list(dict.fromkeys(target for target, _, _ in choices))
        return {"cells": positions_to_dict([cell for target in targets
                                            for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": True,
                              "prompt": "先选敌将，再选该敌将的一次合法行动。",
                              "options_by_target": {
                                  target.unit_id: [{"code": self.option_code(inner), "label": label}
                                                   for unit, inner, label in choices if unit is target]
                                  for target in targets}}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target_id = str(payload.get("target_unit_id") or "")
        return [target for target in self.targets(battle, actor)
                if target.unit_id == target_id]

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for target in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(target)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, inner = self.selected(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{actor.name} 的催眠因目标行动变化而失效。", source=actor)
            return
        checked = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=True,
                                         damage_target=False, tags={"skill", self.code})
        if (checked.cancelled or checked.target is not target
                or target.skill_non_damage_effects_blocked()):
            return
        battle.log_public_event(f"{actor.name} 催眠{target.name}：{inner['type']}。",
                                source=actor, target=target)
        with battle.controlled_action_context(target):
            try:
                battle.start_action_or_chain(inner)
            except ActionError:
                battle.log_public_event(f"{target.name} 已无法完成被催眠指定的行动。",
                                        source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = []
        for target, inner, _ in self.choices(battle, actor):
            value = self._control_value(battle, actor, target, inner)
            candidates.append({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": self.code, "target_unit_id": target.unit_id,
                               "option_code": self.option_code(inner),
                               "_hypnosis_value": value})
        return sorted(candidates, key=lambda item: item["_hypnosis_value"], reverse=True)[:24]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def _control_value(self, battle: Battle, actor: Unit,
                       target: Unit, inner: dict[str, Any]) -> float:
        kind = inner["type"]
        if kind == "move":
            destination = Position(int(inner["x"]), int(inner["y"]))
            nearest_before = min(battle.distance_between_units(target, ally)
                                 for ally in battle.player_units(actor.player_id)
                                 if ally.position is not None)
            nearest_after = min(destination.distance_to(cell)
                                for ally in battle.player_units(actor.player_id)
                                if ally.position is not None for cell in battle.unit_cells(ally))
            return 12.0 + 12.0 * (nearest_after - nearest_before)
        if kind == "attack":
            attacked = battle.units.get(str(inner.get("target_unit_id") or ""))
            return 18.0 if attacked is None else -45.0
        skill = target.skill_map().get(str(inner.get("skill_code") or ""))
        if skill is None:
            return -1000.0
        try:
            recipients = skill.get_target_units_for_payload(battle, target, inner)
        except (ActionError, KeyError, TypeError, ValueError):
            recipients = []
        damage = skill_declares_damage(skill)
        score = 12.0 + skill.mana_cost_for_payload(battle, target, inner) * 16.0
        for recipient in recipients:
            score += (35.0 if recipient.player_id == target.player_id else -55.0) if damage else (
                5.0 if recipient.player_id != target.player_id else -20.0)
        return score

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if "_hypnosis_value" in payload:
            return float(payload["_hypnosis_value"])
        try:
            target, inner = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        return self._control_value(battle, actor, target, inner)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0
