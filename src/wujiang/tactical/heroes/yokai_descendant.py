"""R084 妖之末裔：已确认的大吸魔、恐吓和秘术。印。

七格秘术与第五回合移动仍待答；整将暂不公开。
"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import DrainManaSkill, is_mana_drain_immune, positions_to_dict


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


class YokaiUltimateResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("妖之战果", "真正破坏敌方武将后，重置本将所有已经使用的大招。")

    def on_confirmed_damage_destruction(self, battle: Battle, ctx: DamageContext) -> None:
        owner, target = self.owner, ctx.target
        if (owner is None or ctx.source is not owner or target.player_id == owner.player_id
                or target.is_summon or target.is_clone):
            return
        root = battle.units.get(str(getattr(owner, "yokai_root_id", owner.unit_id))) or owner
        reset = []
        for skill in root.skills:
            if skill.is_ultimate and skill.uses_this_battle > 0:
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0
                reset.append(skill.name)
        if reset:
            from wujiang.tactical.heroes.yokai_completion import _sync_copy_skill_uses
            _sync_copy_skill_uses(battle, root)
            battle.log_public_event(f"{owner.name} 破坏敌方武将，重置大招：{'、'.join(reset)}。",
                                    source=owner, target=target)


class YokaiLargeDrainSkill(DrainManaSkill):
    """The 大 variant changes only the ordinary drain's range by one."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "yokai_large_drain"
        self.name = "吸魔（大）"
        self.description = "每本人轮一次；与普通吸魔相同，作用距离增加一格。"

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return super().direct_unit_target_range(battle, actor, payload) + 1

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "x": target.position.x,
                 "y": target.position.y}
                for target in battle.enemy_units(actor.player_id)
                if _present(target) and battle.unit_can_be_selected(target, actor=actor)[0]
                and battle.distance_between_units(actor, target)
                <= self.direct_unit_target_range(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target_id = str(payload.get("target_unit_id") or "")
        target = next((unit for unit in battle.enemy_units(actor.player_id)
                       if unit.unit_id == target_id and _present(unit)
                       and battle.unit_can_be_selected(unit, actor=actor)[0]
                       and battle.distance_between_units(actor, unit)
                       <= self.direct_unit_target_range(battle, actor)), None)
        if (target is None or target.magic_immunity or target.direct_effects_blocked()
                or target.skill_non_damage_effects_blocked()):
            return -1000.0
        if target.total_shields() > 0:
            return 7.0
        if target.dodge_charges > 0:
            return 5.0
        if is_mana_drain_immune(target):
            return -1000.0
        amount = min(1.0, target.current_mana)
        return amount * (43.0 + (18.0 if actor.current_mana < actor.max_mana() else 0.0)) - 5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class YokaiIntimidatedStatus(StatusEffect):
    """Only the recipient's next owner turn loses attacks and skill use."""

    def __init__(self) -> None:
        super().__init__("妖之恐吓", "下个本人进攻回合不能普攻或使用技能。")
        self.active = False

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.active = True

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.active and self.owner is not None:
            self.owner.remove_status(self, battle)

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> tuple[bool, str]:
        return ((False, "受恐吓，本回合不能攻击。") if self.active and actor is self.owner
                else (True, ""))

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        return ((True, "受恐吓，本回合不能使用技能。") if self.active and actor is self.owner
                else (False, ""))


class YokaiPassiveSealStatus(StatusEffect):
    def __init__(self, codes: set[str]) -> None:
        super().__init__("秘术。印", "本轮已使用的被动技能三本人轮内不能再次发动。",
                         duration=3, tick_scope="owner_turn_end")
        self.codes = set(codes)

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.code in self.codes and skill.timing == "passive":
            return True, "【秘术。印】封锁了这项已使用的被动技能。"
        return False, ""


class YokaiEnemySkill(Skill):
    """Shared visible enemy selection, while each skill owns its effect and score."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        if not _present(actor):
            return []
        return [target for target in battle.enemy_units(actor.player_id)
                if _present(target)
                and battle.distance_between_units(actor, target) <= actor.targeting_range()
                and battle.unit_can_be_selected(target, actor=actor)[0]]

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> Unit | None:
        target_id = str(payload.get("target_unit_id") or "")
        return next((target for target in self.targets(battle, actor)
                     if target.unit_id == target_id), None)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "当前范内没有可选择的敌方单位。"
        if payload and payload.get("target_unit_id") and self.selected(battle, actor, payload) is None:
            return False, "请选择当前范内合法的敌方单位。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for target in targets
                                             for cell in battle.unit_cells(target)),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        selected = self.selected(battle, actor, payload)
        return [selected] if selected is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "x": target.position.x,
                 "y": target.position.y} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class YokaiIntimidateSkill(YokaiEnemySkill):
    def __init__(self) -> None:
        super().__init__("yokai_intimidate", "恐吓",
                         "费1魔、每本人轮一次；命中敌人后其下个本人回合不能攻击或使用技能。",
                         mana_cost=1, max_uses_per_turn=1, target_mode="enemy")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected(battle, actor, payload)
        if target is None:
            battle.log_public_event("恐吓目标已不合法。", source=actor)
            return
        ctx = battle.validate_target(actor, target, action_name=self.name,
                                     is_skill=True, is_hostile=True,
                                     record_effect_on_validation=False,
                                     tags={"skill", self.code})
        if ctx.cancelled:
            battle.log_public_event(ctx.reason, source=actor, target=target)
            return
        recipient = ctx.target
        old = recipient.get_status("妖之恐吓")
        if old is not None:
            recipient.remove_status(old, battle)
        recipient.add_status(YokaiIntimidatedStatus(), source=actor)
        battle.record_skill_effect(recipient)
        battle.log_public_event(f"{recipient.name} 下个本人回合受恐吓，不能攻击或使用技能。",
                                source=actor, target=recipient)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = self.selected(battle, actor, payload)
        if (target is None or target.magic_immunity or target.direct_effects_blocked()
                or target.skill_non_damage_effects_blocked()
                or target.has_status("妖之恐吓")):
            return -1000.0
        if target.total_shields() > 0:
            return 6.0
        if target.dodge_charges > 0:
            return 5.0
        active = sum(skill.timing == "active" for skill in target.skills)
        return 30.0 + target.stat("attack") * 12.0 + min(3, active) * 10.0


class YokaiPassiveSealSkill(YokaiEnemySkill):
    def __init__(self) -> None:
        super().__init__("yokai_passive_seal", "秘术。印",
                         "每3本人轮一次；破魔，封锁受体本轮已用过的被动技能3轮。",
                         cooldown_turns=3, target_mode="enemy")

    @staticmethod
    def used_passive_codes(battle: Battle, target: Unit) -> set[str]:
        return {skill.code for skill in target.skills
                if skill.timing == "passive" and skill.uses_this_turn > 0
                and skill._uses_turn_number == battle.turn_number}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected(battle, actor, payload)
        if target is None:
            battle.log_public_event("秘术。印的目标已不合法。", source=actor)
            return
        ctx = battle.validate_target(actor, target, action_name=self.name,
                                     is_skill=True, is_hostile=True,
                                     ignore_shield=True, resolve_defenses=False,
                                     record_effect_on_validation=False,
                                     tags={"skill", self.code})
        if ctx.cancelled:
            battle.log_public_event(ctx.reason, source=actor, target=target)
            return
        recipient = ctx.target
        if recipient.total_shields() > 0:
            recipient.consume_one_shield()
            battle.emit_defense_visual_event(source=actor, target=recipient,
                                             action_name=self.name,
                                             defense_reason="shield_break")
            battle.log_public_event(f"{recipient.name} 的1层护盾被【秘术。印】贯穿并打碎。",
                                    source=actor, target=recipient)
        if recipient.dodge_charges > 0:
            recipient.dodge_charges -= 1
            battle.log_public_event(f"{recipient.name} 闪避了【秘术。印】。",
                                    source=actor, target=recipient)
            return
        codes = self.used_passive_codes(battle, recipient)
        if not codes:
            battle.log_public_event(f"{recipient.name} 本轮没有用过可封锁的被动技能。",
                                    source=actor, target=recipient)
            return
        old = recipient.get_status("秘术。印")
        if isinstance(old, YokaiPassiveSealStatus):
            codes.update(old.codes)
            recipient.remove_status(old, battle)
        recipient.add_status(YokaiPassiveSealStatus(codes), source=actor)
        battle.record_skill_effect(recipient)
        battle.log_public_event(f"{recipient.name} 本轮用过的被动技能被秘术。印封锁3轮。",
                                source=actor, target=recipient)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = self.selected(battle, actor, payload)
        if (target is None or target.magic_immunity or target.direct_effects_blocked()
                or target.skill_non_damage_effects_blocked()):
            return -1000.0
        codes = self.used_passive_codes(battle, target)
        old = target.get_status("秘术。印")
        if isinstance(old, YokaiPassiveSealStatus):
            codes -= old.codes
        value = len(codes) * 55.0
        if target.total_shields() > 0:
            value += 10.0
        elif target.dodge_charges > 0:
            value = 6.0
        return value - 8.0
