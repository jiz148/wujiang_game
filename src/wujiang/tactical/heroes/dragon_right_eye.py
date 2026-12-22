"""R209 Kotaro: Masamune support, temporary trait sight, and a guarded strike."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Iterable

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, QueuedAction, Skill, StatusEffect,
    TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.common import FlyingTrait, OverhealTrait, StationaryRecoveryTrait, positions_to_dict
from wujiang.tactical.heroes.mechanics.masamune import SixBladeStyleStatus


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _target_preview(battle: Battle, units: Iterable[Unit]) -> dict[str, Any]:
    targets = list(units)
    return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
            "target_unit_ids": [unit.unit_id for unit in targets],
            "secondary_cells": [], "requires_target": True}


class FanTianGateStatus(StatusEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("樊天门", "攻守速各+1；六刀流不降低攻。")
        self.source_unit_id = source_unit_id

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name not in {"attack", "defense", "speed"}:
            return value
        if stat_name == "attack" and self.owner is not None and any(
                isinstance(status, SixBladeStyleStatus) for status in self.owner.statuses):
            return value + 2  # +1 support and +1 compensating 六刀流's -1.
        return value + 1


class FanTianGateSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("kotaro_fantian_gate", "樊天门",
                         "本场一次；范内天位骑士永久攻守速各+1，六刀流不降低其能力。",
                         max_uses_per_battle=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if _present(unit) and not unit.is_summon and not unit.is_clone
                and "天位骑士" in unit.name and not unit.has_status("樊天门")
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范内没有尚未受到樊天门支援的天位骑士。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                unit.unit_id for unit in targets}:
            return False, "请选择范内的天位骑士。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return _target_preview(battle, self.targets(battle, actor))

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target in self.targets(battle, actor) else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)
                if unit.player_id == actor.player_id]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets or targets[0].player_id != actor.player_id or targets[0].skill_non_damage_effects_blocked():
            return -1000.0
        return 75.0 + 12.0 * targets[0].attack_actions_per_turn()

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return
        target = targets[0]
        declared = battle.declared_target_position(payload)
        if (declared is not None and declared not in battle.unit_cells(target)) or target.skill_non_damage_effects_blocked():
            return
        # This buff belongs to the selected knight even if the knight is mounted.
        target.add_status(FanTianGateStatus(actor.unit_id), source=actor)
        battle.record_skill_effect(target)
        battle.log_public_event(f"{actor.name} 用樊天门支援{target.name}。", source=actor, target=target)


class HeavenEyeStatus(StatusEffect):
    def __init__(self, source_unit_id: str, borrowed: Trait, donor: Trait) -> None:
        # Freeze the donor's printed numbers before the borrowed trait binds to
        # its new owner. A single choice may grant several linked clauses.
        label = donor.display_label()
        super().__init__("天眼借特性", f"临时获得{label}。{donor.original_text() or donor.description}",
                         duration=2, tick_scope="owner_turn_end")
        self.source_unit_id = source_unit_id
        self.borrowed = borrowed
        self.trait_number = donor.display_number()
        self.trait_label = label

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        if number := getattr(self, "trait_number", None):
            data["trait_number"] = number
        if label := getattr(self, "trait_label", None):
            data["trait_label"] = label
        return data

    @property
    def provides_temporary_flight(self) -> bool:
        return isinstance(self.borrowed, FlyingTrait)

    def bind(self, owner: Unit) -> HeavenEyeStatus:
        super().bind(owner)
        other_flight = any(getattr(status, "provides_temporary_flight", False) for status in owner.statuses)
        self._prior_flight = owner.has_flying and not other_flight
        self._prior_pass_through = owner.ignore_units_while_moving and not other_flight
        self._prior_overheal = owner.allow_overheal
        self.borrowed.bind(owner)
        return self

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        if isinstance(self.borrowed, OverhealTrait):
            owner.allow_overheal = getattr(self, "_prior_overheal", False)
        if not self.provides_temporary_flight:
            return
        if any(isinstance(trait, FlyingTrait) for trait in owner.traits):
            FlyingTrait.refresh_flight_state(owner)
            return
        owner.has_flying = getattr(self, "_prior_flight", False) or any(
            getattr(status, "provides_temporary_flight", False) for status in owner.statuses)
        owner.ignore_units_while_moving = owner.has_flying or getattr(self, "_prior_pass_through", False) or any(
            getattr(trait, "grants_pass_through", False) for trait in owner.traits)

    def provided_components(self) -> Iterable[Trait]:
        if self.owner is None or self.owner.innate_traits_suppressed():
            return ()
        return (self.borrowed,)


class HeavenEyeSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True
    requires_direct_unit_target_line = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("kotaro_heaven_eye", "天眼",
                         "每2本人轮一次；选择公开敌方一项源特性，暂得2本人轮。",
                         cooldown_turns=2, target_mode="enemy")

    def traits_for(self, target: Unit) -> list[Trait]:
        return list(target.traits)

    def public_choice_references(self, context, options):
        if context.get("kotaro_eye_actor") != self.owner.unit_id:
            return {}
        return {key: ("trait", context["kotaro_eye_target"], int(key))
                for key in options if key.isdecimal()}

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and not unit.is_summon and not unit.is_clone and self.traits_for(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "没有公开可见且持有源特性的敌方单位。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                unit.unit_id for unit in targets}:
            return False, "天眼只能选择公开敌方单位。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return _target_preview(battle, self.targets(battle, actor))

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        # The enemy is a trait reference, not an effect recipient.
        return []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Any]:
        return []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    @staticmethod
    def trait_value(trait: Trait, actor: Unit) -> float:
        if (isinstance(trait, StationaryRecoveryTrait) and actor.current_hp >= actor.max_health
                and actor.current_mana >= actor.max_mana()):
            return -10.0
        value = 18.0
        for stat in ("attack", "defense", "speed", "attack_range"):
            try:
                delta = trait.modify_stat(stat, 3.0) - 3.0
            except (AttributeError, TypeError, ValueError):
                delta = 0.0
            value += max(0.0, delta) * (12.0 if stat in {"attack", "defense"} else 8.0)
        name = trait.name
        if any(word in name for word in ("魔免", "物免", "无敌", "格挡", "无伤")):
            value += 42.0
        if any(word in name for word in ("双攻", "二连", "连击", "吸血", "吸魔")):
            value += 25.0
        return value

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return max((self.trait_value(trait, actor) for trait in self.traits_for(target)), default=-1000.0) if target in self.targets(battle, actor) else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("kind") != "required_option_selection"
                or (prompt.get("choice_context") or {}).get("kotaro_eye_actor") != actor.unit_id):
            return None
        target = battle.units.get(str((prompt.get("choice_context") or {}).get("kotaro_eye_target") or ""))
        if target is None or not choice.isdecimal():
            return -1000.0
        index = int(choice)
        traits = self.traits_for(target)
        return self.trait_value(traits[index], actor) if 0 <= index < len(traits) else -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError("天眼的公开源特性对象已失效。")
        traits = self.traits_for(target)
        options = [str(index) for index in range(len(traits))]
        choice = battle.optional_position_choice(
            actor, options, action_name=f"天眼：选择{target.name}的一项源特性",
            kind="required_option_selection",
            choice_context={"kotaro_eye_actor": actor.unit_id,
                            "kotaro_eye_target": target.unit_id,
                            "public_option_labels": {str(index): trait.display_label()
                                                     for index, trait in enumerate(traits)},
                            "option_labels": {str(index): trait.name
                                              for index, trait in enumerate(traits)}},
        )
        if choice not in options:
            return
        donor = traits[int(choice)]
        memo = {id(battle): battle}
        memo.update({id(unit): unit for unit in battle.all_units()})
        borrowed = deepcopy(donor, memo)
        Trait.__init__(borrowed, donor.name, donor.description)
        borrowed.inherit_source_text(donor)
        borrowed.reset_use_state_for_copy()
        for prior in [status for status in actor.statuses if isinstance(status, HeavenEyeStatus)]:
            actor.remove_status(prior, battle)
        status = HeavenEyeStatus(target.unit_id, borrowed, donor)
        actor.add_status(status, source=actor)
        battle.record_skill_effect(actor)
        battle.log_public_event(f"{actor.name} 用天眼暂得{target.name}的{status.trait_label}。",
                                source=actor, target=target)


class KotaroParryStatus(StatusEffect):
    expire_after_followup_tree = True

    def __init__(self, declaration_id: str, source_unit_id: str) -> None:
        super().__init__("龙眼挡开", "本次敌方攻技对本体的伤害和附效无效。")
        self.declaration_id = declaration_id
        self.source_unit_id = source_unit_id

    def blocks_declared_action_effect(self, battle: Battle, queued: QueuedAction) -> bool:
        return (queued.actor_id == self.source_unit_id
                and queued.payload.get("declaration_id") == self.declaration_id)

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        queued = battle.resolving_action
        if ctx.target is self.owner and queued is not None and self.blocks_declared_action_effect(battle, queued):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 用龙眼挡开了本次攻技。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        queued = battle.resolving_action
        if ctx.target is self.owner and queued is not None and self.blocks_declared_action_effect(battle, queued):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 用龙眼挡开了本次伤害。"

    def on_before_heal(self, battle: Battle, ctx: HealContext) -> None:
        queued = battle.resolving_action
        if ctx.target is self.owner and queued is not None and self.blocks_declared_action_effect(battle, queued):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 用龙眼挡开了本次效果。"

    def on_before_move(self, battle: Battle, ctx: Any) -> None:
        queued = battle.resolving_action
        if ctx.unit is self.owner and queued is not None and self.blocks_declared_action_effect(battle, queued):
            ctx.cancelled = True
            ctx.reason = f"{ctx.unit.name} 用龙眼挡开了本次位移。"


class KotaroParryTrait(Trait):
    def __init__(self) -> None:
        super().__init__("龙眼挡开", "每敌方英雄轮可选择挡开两次对本体的攻技，破魔不能越过挡开。")


class KotaroParrySkill(Skill):
    ai_reaction_score_phase = "after_hidden_source"

    def __init__(self) -> None:
        super().__init__("kotaro_parry", "龙眼挡开",
                         "特性反应：每敌方英雄轮至多两次，挡开本体受到的攻技及附效。",
                         passive=True, timing="passive", target_mode="self")
        self.enemy_turn_number = -1
        self.uses_in_enemy_turn = 0

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if actor.innate_traits_suppressed() or not any(
                isinstance(trait, KotaroParryTrait) for trait in actor.traits):
            return False, "龙眼挡开特性当前无效。"
        if (queued_action.source_player_id == actor.player_id
                or queued_action.action_type not in {"attack", "skill", "skill_effect"}
                or actor.unit_id not in queued_action.reaction_target_unit_ids):
            return False, "本将未被敌方攻技影响。"
        count = self.uses_in_enemy_turn if self.enemy_turn_number == battle.turn_number else 0
        return (True, "") if count < 2 else (False, "本敌方英雄轮已挡开两次。")

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: QueuedAction) -> dict[str, Any]:
        return _target_preview(battle, [actor])

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: QueuedAction, option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id, "action_code": self.code}]

    def ai_lightweight_reaction_candidates(self, battle: Battle, actor: Unit,
                                           queued_action: QueuedAction) -> list[tuple[float, dict[str, Any]]]:
        if not self.can_react_to(battle, actor, queued_action)[0]:
            return []
        source = battle.units.get(queued_action.actor_id)
        power = source.stat("attack") if source is not None else 1.0
        damage = battle.damage_rule.calculate_damage(power, actor.stat("defense"))
        score = 170.0 if damage >= actor.current_hp else 38.0 + 12.0 * damage
        return [(score, self.ai_reaction_payloads(battle, actor, queued_action, {})[0])]

    def ai_reaction_score(self, context: Any) -> float:
        return context.simulated_reaction(self, 8.0)

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        declaration_id = str(queued_action.payload.get("declaration_id") or "")
        if not declaration_id:
            return
        if self.enemy_turn_number != battle.turn_number:
            self.enemy_turn_number = battle.turn_number
            self.uses_in_enemy_turn = 0
        self.uses_in_enemy_turn += 1
        actor.add_status(KotaroParryStatus(declaration_id, queued_action.actor_id), source=actor)
        battle.log_public_event(f"{actor.name} 用龙眼挡开本次敌方攻技。", source=actor, target=actor)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("龙眼挡开只能在敌方攻技连锁窗口使用。")


class OneHeartBladeSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("kotaro_one_heart_blade", "一心一刀",
                         "每4本人轮一次；一次破魔且不可连锁的当前攻技能伤，无视隐身、魔免及物免。",
                         cooldown_turns=4, target_mode="unit")

    def directly_damages_on_use(self) -> bool:
        return True

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def ignores_stealth_for_payload(self, battle: Battle, actor: Unit,
                                    payload: dict[str, Any]) -> bool:
        return True

    def blocks_target_reaction(self, battle: Battle, reactor: Unit,
                               queued_action: QueuedAction) -> bool:
        return (self.owner is not None and queued_action.actor_id == self.owner.unit_id
                and queued_action.payload.get("skill_code") == self.code
                and reactor.player_id != self.owner.player_id)

    def _is_reachable_target(self, battle: Battle, actor: Unit, unit: Unit) -> bool:
        return (_present(unit)
                and battle.unit_can_be_selected(unit, actor=actor, ignore_stealth=True)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range()))

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if self._is_reachable_target(battle, actor, unit)]

    def ai_public_hidden_target(self, battle: Battle, actor: Unit, unit: Unit) -> bool:
        return unit.player_id != actor.player_id and self._is_reachable_target(battle, actor, unit)

    def ai_public_hidden_target_score(self) -> float:
        # The player preview exposes a legal cell and ID, never the hidden health
        # and defenses. Value that special opportunity below a known strong hit.
        return 105.0

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                unit.unit_id for unit in targets}:
            return False, "一心一刀目标不在当前范内。"
        return (True, "") if targets else (False, "当前范内没有可命中的敌方单位。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return _target_preview(battle, self.targets(battle, actor))

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target in self.targets(battle, actor) else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)
                if unit.player_id != actor.player_id]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.player_id == actor.player_id:
            return -1000.0
        damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
        bypass = 35.0 if target.total_shields() or target.magic_immunity or target.physical_immunity else 0.0
        return 50.0 + 55.0 * min(damage, target.current_hp) + bypass

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            raise ActionError("一心一刀目标已失效。")
        battle.resolve_damage(DamageContext(
            source=actor, target=targets[0], attack_power=actor.stat("attack"),
            is_skill=True, action_name=self.name, ignore_shield=True,
            ignore_magic_immunity=True, ignore_physical_immunity=True,
            tags={"skill", self.code},
        ))


class KotaroAIPolicy(HeroAIPolicy):
    def skill_score_bonus(self, battle: Battle, actor: Unit, action: dict,
                          payload: dict, score: float) -> float:
        free = actor.skill_map().get("chess_synergy_pierce") if payload.get("skill_code") == "pierce" else None
        if free is None:
            return 0.0
        equivalent = {**payload, "skill_code": free.code}
        if (free.can_use(battle, actor, equivalent)[0]
                and free.mana_cost_for_payload(battle, actor, equivalent)
                < actor.get_skill("pierce").mana_cost_for_payload(battle, actor, payload)):
            return -1e-6
        return 0.0
