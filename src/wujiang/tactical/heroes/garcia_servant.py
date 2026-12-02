"""R310 Garcia: a source-owned servant mark, betrayal and control changes."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, QueuedAction, Skill, StatusEffect, TargetContext, Trait, Unit
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.snake_king import present


class GarciaServantMark(StatusEffect):
    def __init__(self, servant_id: str) -> None:
        super().__init__("侍从计数点", "由一名加西亚放置；该将可用反目移除此点并破坏载体。")
        self.servant_id = servant_id

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["servant_id"] = self.servant_id
        return data


def owned_marks(actor: Unit, target: Unit) -> list[GarciaServantMark]:
    return [status for status in target.statuses
            if isinstance(status, GarciaServantMark) and status.servant_id == actor.unit_id]


class GarciaServantPower(StatusEffect):
    def __init__(self, *, enemy_contract: bool) -> None:
        super().__init__("加西亚侍从强化", "攻守速各+3；本人轮初回魔2。敌方契约另使普攻半破魔。")
        self.enemy_contract = enemy_contract

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 3 if stat_name in {"attack", "defense", "speed"} else value

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if present(owner):
            gained = owner.gain_mana(2)
            if gained:
                battle.log_public_event(f"{owner.name} 的侍从强化使魔+{gained:g}。",
                                        source=owner, target=owner)

    def _is_attack(self, source: Unit | None, is_skill: bool, tags: set[str]) -> bool:
        return bool(self.enemy_contract and source is self.owner and not is_skill and "attack" in tags)

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self._is_attack(ctx.actor, ctx.is_skill, ctx.tags):
            ctx.half_ignore_shield = True

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self._is_attack(ctx.source, ctx.is_skill, ctx.tags):
            ctx.half_ignore_shield = True


class GarciaServantSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("garcia_servant", "侍从",
                         "本场一次；选己方武将增攻守速并每轮回魔2，或破魔选敌方并转投其阵营且普攻半破魔。",
                         max_uses_per_battle=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if present(unit) and not unit.is_summon and not unit.is_clone
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and (unit is actor or battle.unit_target_in_range_and_line(
                    actor, unit, actor.targeting_range()))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范内没有可侍奉的武将。"
        if payload and payload.get("target_unit_id"):
            target = battle.units.get(str(payload["target_unit_id"]))
            if target not in targets:
                return False, "侍从目标须为范内武将。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return target is not None and target.player_id != actor.player_id

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        if target.player_id != actor.player_id:
            return -145.0  # The acting side immediately loses Garcia's control.
        return 145.0 if target is not actor else 120.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return
        hostile = target.player_id != actor.player_id
        checked = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=hostile,
                                         ignore_shield=hostile, tags={"skill", self.code})
        if checked.cancelled:
            battle.log_public_event(checked.reason, source=actor, target=target)
            return
        if hostile and target.total_shields():
            target.consume_one_shield()
        target.add_status(GarciaServantMark(actor.unit_id), source=actor)
        prior = actor.get_status("加西亚侍从强化")
        if prior is not None:
            actor.remove_status(prior, battle)
        actor.add_status(GarciaServantPower(enemy_contract=hostile), source=actor)
        actor._garcia_servant_ally_turns = 0
        if hostile:
            battle.transfer_unit_control(actor, target)
        battle.log_public_event(f"{actor.name} 侍奉 {target.name}，{'转投目标阵营' if hostile else '保持己方阵营'}。",
                                source=actor, target=target)


class GarciaBetrayalSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("garcia_betrayal", "反目",
                         "每本人轮一次；移除本将的侍从计数点并直接破坏该武将。",
                         max_uses_per_turn=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if present(unit) and owned_marks(actor, unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and (unit is actor or battle.unit_target_in_range_and_line(
                    actor, unit, actor.targeting_range()))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "没有可反目的侍从计数点目标。"
        if payload and payload.get("target_unit_id") and battle.units.get(str(payload["target_unit_id"])) not in targets:
            return False, "只能对带本人侍从点的武将反目。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.magic_immunity:
            return -1000.0
        if target.total_shields():
            return -50.0
        return (target.current_hp * 110.0 + 90.0) * (1 if target.player_id != actor.player_id else -1)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def _resolve_target(self, battle: Battle, actor: Unit, target: Unit) -> bool:
        if not present(actor) or not present(target) or not owned_marks(actor, target):
            return False
        checked = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=target.player_id != actor.player_id,
                                         tags={"skill", self.code})
        if checked.cancelled:
            return False
        mark = owned_marks(actor, target)[0]
        target.remove_status(mark, battle)
        target.current_hp = 0.0
        target.alive = False
        target._destroying_source_unit_id = actor.unit_id
        battle.log_public_event(f"{actor.name} 反目，破坏 {target.name}。", source=actor, target=target)
        battle.cleanup_dead_units()
        return True

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target is not None:
            self._resolve_target(battle, actor, target)

    def resolve_auto(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(queued.target_unit_ids[0]) if queued.target_unit_ids else None
        if target is not None and self._resolve_target(battle, actor, target):
            actor._garcia_auto_betrayal_succeeded = True


class GarciaAutoBetrayal(Trait):
    def __init__(self) -> None:
        super().__init__("加西亚自动反目", "侍从使用后的第六个加西亚本人回合末起，自动尝试反目直至成功。")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        actor = self.owner
        if not present(actor) or battle.current_turn_unit() is not actor:
            return
        if actor.get_status("加西亚侍从强化") is None or getattr(actor, "_garcia_auto_betrayal_succeeded", False):
            return
        actor._garcia_servant_ally_turns = int(getattr(actor, "_garcia_servant_ally_turns", 0)) + 1
        if actor._garcia_servant_ally_turns < 6:
            return
        skill = next((item for item in actor.skills if item.code == "garcia_betrayal"), None)
        if not isinstance(skill, GarciaBetrayalSkill):
            return
        skill.sync_turn_scope(battle)
        if skill.uses_this_turn >= 1:
            return
        options = skill.targets(battle, actor)
        if not options:
            return
        target = max(options, key=lambda unit: skill.ai_payload_value(
            battle, actor, {"target_unit_id": unit.unit_id}))
        skill.uses_this_turn += 1
        battle.queue_skill_effect_action(
            actor=actor, display_name="自动反目", effect_code="garcia_auto_betrayal",
            target_units=[target], target_cells=battle.unit_cells(target), include_cell_units=False,
            effect_resolver=skill.resolve_auto,
        )


class GarciaMarkedDeath(Trait):
    def __init__(self) -> None:
        super().__init__("侍从目标之死", "本人放置侍从点的武将真毁时重置自身能力和大招，转投破坏者阵营。")

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        actor = self.owner
        if not present(actor) or not owned_marks(actor, destroyed_unit):
            return
        power = actor.get_status("加西亚侍从强化")
        if power is not None:
            actor.remove_status(power, battle)
        servant = next((item for item in actor.skills if item.code == "garcia_servant"), None)
        if servant is not None:
            servant.uses_this_battle = 0
            servant.cooldown_remaining = 0
        actor._garcia_servant_ally_turns = 0
        actor._garcia_auto_betrayal_succeeded = False
        killer = battle.units.get(str(getattr(destroyed_unit, "_destroying_source_unit_id", "") or ""))
        if killer is not None and killer is not actor:
            battle.transfer_unit_control(actor, killer)
        battle.log_public_event(f"{actor.name} 的侍从目标被破坏，能力和侍从大招重置。",
                                source=actor, target=destroyed_unit)


class GarciaNoTurnSkillLimit(Trait):
    def __init__(self) -> None:
        super().__init__("加西亚无限施技", "反目以外没有本人轮技能使用次数上限，仍受魔费、冷却及整场次数限制。")

    def ignores_skill_turn_limit(self, battle: Battle, actor: Unit, skill: Skill) -> bool:
        return actor is self.owner and skill.code != "garcia_betrayal"


class GarciaNoManaDrain(Trait):
    prevents_mana_drain = True

    def __init__(self) -> None:
        super().__init__("加西亚免吸魔", "双方吸魔效果都不能从本人扣除魔力。")


__all__ = ["GarciaServantSkill", "GarciaBetrayalSkill", "GarciaAutoBetrayal",
           "GarciaMarkedDeath", "GarciaNoTurnSkillLimit", "GarciaNoManaDrain",
           "GarciaServantMark", "GarciaServantPower"]
