"""R283 双头蛇: two separate snake marks, repeated drain, and temporary binding."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import DrainManaSkill, is_mana_drain_immune, positions_to_dict
from wujiang.tactical.heroes.poison_king import LeechAttachment, LeechAttachSkill
from wujiang.tactical.heroes.snake_king import VenomCounterStatus, present, venom_counters
from wujiang.tactical.prediction import direct_scoring


class DoubleSnakeVenomHit(Trait):
    def __init__(self) -> None:
        super().__init__("双头蛇剧毒", "本人普攻实际命中后放置长期剧毒计数点；已有点不因本人毁灭消失。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.source is not owner or ctx.is_skill or ctx.cancelled
                or "attack" not in ctx.tags or ctx.from_field_effect
                or ctx.target is owner or not ctx.target.alive):
            return
        ctx.target.add_status(VenomCounterStatus(), source=owner)
        battle.log_public_event(f"{ctx.target.name} 被双头蛇普攻命中，得到1个剧毒计数点。",
                                source=owner, target=ctx.target)


class DoubleSnakeVenomSpeed(Trait):
    def __init__(self) -> None:
        super().__init__("双头蛇剧毒加速", "本人速增加自己身上的剧毒计数点数量。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        return value + venom_counters(owner) if owner is not None and stat_name == "speed" else value


class DoubleSnakeVenomGuard(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("双头蛇剧毒护身", "实际可能扣血时可移除本人1个剧毒计数点，使本次伤害无效。")

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.target is not owner or ctx.raw_damage is None
                or ctx.raw_damage <= 0 or venom_counters(owner) <= 0):
            return
        if direct_scoring():
            if ctx.raw_damage >= owner.current_hp:
                ctx.complete_block_chance = 1.0
                ctx.complete_block_label = self.name
            return
        choice = battle.optional_position_choice(
            owner, ["use"], action_name="移除1个剧毒计数点，取消本次伤害？",
            kind="optional_skill_use",
            choice_context={"double_snake_venom_guard": owner.unit_id,
                            "pending_damage": ctx.raw_damage},
        )
        if choice != "use":
            return
        mark = next((status for status in owner.statuses if status.name == "剧毒计数点"), None)
        if mark is None:
            return
        owner.remove_status(mark, battle)
        ctx.raw_damage = 0.0
        ctx.modifier_receipts.add("double_snake_venom_guard")
        battle.log_public_event(f"{owner.name} 移除1个剧毒计数点，使本次伤害无效。",
                                source=owner, target=owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if actor is not self.owner or context.get("double_snake_venom_guard") != actor.unit_id:
            return None
        if choice == "decline":
            return 0.0
        damage = float(context.get("pending_damage") or 0)
        return (150.0 if damage >= actor.current_hp else damage * 80.0
                - (36.0 if venom_counters(actor) <= 1 else 16.0))


class DoubleSnakePointMana(Trait):
    def __init__(self) -> None:
        super().__init__("双头蛇蛇点回魔", "从本人身上移除一个毒蛇计数点时，回1魔。")

    def on_owned_status_removed(self, battle: Battle, status: StatusEffect) -> None:
        owner = self.owner
        if owner is None or not owner.alive or status.name != "毒蛇计数点":
            return
        gained = owner.gain_mana(1)
        battle.log_public_event(f"{owner.name} 失去1个毒蛇计数点，魔+{gained:g}。",
                                source=owner, target=owner)


class DoubleSnakeBite(DrainManaSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "double_snake_bite"
        self.name = "蛇的狂咬"
        self.description = "每本人轮一次；对范内敌军按其剧毒计数点数量逐次破魔吸魔。"

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if present(unit) and venom_counters(unit) > 0
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, self.direct_unit_target_range(battle, actor, {}))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范内没有带剧毒计数点的敌军。"
        if payload and payload.get("target_unit_id"):
            target = battle.units.get(str(payload["target_unit_id"]))
            if target not in targets:
                return False, "狂咬目标须为范内带剧毒计数点的敌军。"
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
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return {"double_snake_bite_count": venom_counters(target) if target is not None else 0}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.magic_immunity or is_mana_drain_immune(target):
            return -1000.0
        stolen = min(venom_counters(target), target.current_mana)
        recovered = min(stolen, max(0.0, actor.max_mana() - actor.current_mana))
        return stolen * 50.0 + recovered * 42.0 - 10.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def _resolve_drain(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(queued.target_unit_ids[0]) if queued.target_unit_ids else None
        if not present(actor) or not present(target) or target.player_id == actor.player_id:
            return
        checked = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=True, ignore_shield=True,
                                         record_effect_on_validation=False,
                                         tags={"skill", self.code})
        if checked.cancelled or is_mana_drain_immune(target):
            return
        if target.total_shields():
            target.consume_one_shield()
        lost = target.drain_mana(1.0)
        gained = actor.gain_mana(lost)
        if lost > 0:
            battle.record_skill_effect(target)
        battle.log_public_event(f"{actor.name} 的蛇的狂咬吸取 {target.name} {lost:g} 魔，本人恢复 {gained:g} 魔。",
                                source=actor, target=target)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if not present(target) or target.player_id == actor.player_id:
            return
        count = int(payload.get("double_snake_bite_count", venom_counters(target)))
        for index in range(1, count + 1):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"蛇的狂咬第{index}次吸魔",
                effect_code="double_snake_bite_segment", target_units=[target],
                target_cells=battle.unit_cells(target), include_cell_units=False,
                payload={"ignore_shield": True}, effect_resolver=self._resolve_drain,
                segment_index=index, segment_count=count,
            )


class DoubleSnakeBinding(LeechAttachment):
    """Reuse the reviewed attachment and nearest legal landing lifecycle."""

    def __init__(self, carrier_id: str) -> None:
        super().__init__(carrier_id)
        self.name = "双头蛇捆绑"
        self.description = "随载体移动、不可被选中、不能独立移动；仍可攻技；下一本人轮末解除。"
        self.duration = 2
        self.tick_scope = "owner_turn_end"

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return False


class DoubleSnakeBind(LeechAttachSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "double_snake_bind"
        self.name = "捆绑"
        self.description = "费1魔；破魔附在范内一名单位上1轮；解除后自动落最近合法格。"
        self.mana_cost = 1.0
        self.max_uses_per_turn = None

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return
        recipient = battle.effect_recipient(target)
        checked = battle.validate_target(actor, recipient, action_name=self.name,
                                         is_skill=True, is_hostile=recipient.player_id != actor.player_id,
                                         ignore_shield=True, tags={"skill", self.code})
        if checked.cancelled:
            return
        if recipient.player_id != actor.player_id and recipient.total_shields():
            recipient.consume_one_shield()
        old = actor.get_status("双头蛇捆绑")
        if old is not None:
            actor.remove_status(old, battle)
        binding = DoubleSnakeBinding(recipient.unit_id)
        actor.add_status(binding, source=actor)
        binding.sync_linked_state(battle)
        battle.log_public_event(f"{actor.name} 捆绑附着于 {recipient.name}。",
                                source=actor, target=recipient)


__all__ = ["DoubleSnakeVenomHit", "DoubleSnakeVenomSpeed", "DoubleSnakeVenomGuard",
           "DoubleSnakePointMana", "DoubleSnakeBite", "DoubleSnakeBind"]
