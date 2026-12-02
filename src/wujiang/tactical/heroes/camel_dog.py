"""R081 骆驼犬: short armor buffs and a chosen-cell taunt reaction."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    SelfBuffSkill, StatModifierStatus, payload_position, positions_to_dict,
)


def _single_ally_recipient(battle: Battle, actor: Unit, queued: QueuedAction) -> Unit | None:
    source = battle.units.get(queued.actor_id)
    if (source is None or source.player_id == actor.player_id
            or queued.action_type not in {"attack", "skill"}):
        return None
    payload = queued.payload
    target = battle.units.get(str(payload.get("target_unit_id") or ""))
    if (target is None or target.player_id != actor.player_id
            or target.unit_id not in queued.reaction_target_unit_ids
            or len(queued.target_unit_ids) != 1 or target.position is None
            or not target.alive or target.banished):
        return None
    if queued.action_type == "attack":
        if battle.basic_attack_area_cells_for_payload(source, payload) is not None:
            return None
    else:
        skill = source.skill_map().get(str(payload.get("skill_code") or ""))
        if (skill is None or skill.target_mode not in {"enemy", "unit"}
                or payload.get("cells") or skill.target_cells_are_geometry_only):
            return None
    return target


def _growl_cells(battle: Battle, actor: Unit, queued: QueuedAction) -> list[Position]:
    source = battle.units.get(queued.actor_id)
    if (source is None or actor.position is None or source.position is None
            or actor.cannot_move or not _single_ally_recipient(battle, actor, queued)):
        return []
    if min((a.distance_to(b) for a in battle.unit_cells(actor)
            for b in battle.unit_cells(source)), default=100) > 6:
        return []
    cells: set[Position] = set()
    for origin in battle.unit_cells(source):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                cell = Position(origin.x + dx, origin.y + dy)
                if (dx or dy) and cell != actor.position and battle.in_bounds(cell) and battle.can_place_unit(
                        actor, cell, ignore=actor, mover=actor):
                    cells.add(cell)
    return sorted(cells, key=lambda cell: (cell.x, cell.y))


def _nearby_danger(battle: Battle, actor: Unit, radius: int) -> bool:
    return actor.position is not None and any(
        enemy.position is not None
        and min((a.distance_to(b) for a in battle.unit_cells(actor)
                 for b in battle.unit_cells(enemy)), default=100) <= radius
        and enemy.stat("attack") > actor.stat("defense")
        for enemy in battle.enemy_units(actor.player_id)
    )


class CamelFatStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("体脂强化", defense_delta=1, duration=3, tick_scope="owner_turn_start",
                         description="守+1，持续三本人轮。")


class CamelFatSkill(SelfBuffSkill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("camel_fat", "体脂强化", "费0.5魔；守+1，持续三本人轮。", mana_cost=0.5)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if ok and actor.get_status("体脂强化") is not None:
            return False, "体脂强化尚未结束。"
        return ok, reason

    def apply_to_self(self, battle: Battle, actor: Unit) -> None:
        old = actor.get_status("体脂强化")
        if old is not None:
            actor.remove_status(old, battle)
        actor.add_status(CamelFatStatus(), source=actor)

    def ai_self_buff_score(self, context: Any) -> float:
        actor = context.actor
        return self.ai_payload_value(context.battle, actor, context.payload)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return (28.0 if _nearby_danger(battle, actor, 3) else -40.0) if actor.get_status(
            "体脂强化") is None else -40.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_self_buff_score(context)


class CamelArmorStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("重甲", speed_delta=-2, duration=1, tick_scope="owner_turn_start",
                         description="速-2；受到普通攻击的实际伤害-2，持续一本人轮。")

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and not ctx.is_skill and ctx.raw_damage > 0:
            ctx.raw_damage = max(0.0, ctx.raw_damage - 2.0)


class CamelArmorSkill(SelfBuffSkill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("camel_armor", "重甲", "费0.5魔；速-2，受到普通攻击伤害-2，持续一本人轮。",
                         mana_cost=0.5)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if ok and actor.get_status("重甲") is not None:
            return False, "重甲尚未结束。"
        return ok, reason

    def apply_to_self(self, battle: Battle, actor: Unit) -> None:
        old = actor.get_status("重甲")
        if old is not None:
            actor.remove_status(old, battle)
        actor.add_status(CamelArmorStatus(), source=actor)

    def ai_self_buff_score(self, context: Any) -> float:
        actor = context.actor
        return self.ai_payload_value(context.battle, actor, context.payload)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return (30.0 if _nearby_danger(battle, actor, 2) else -50.0) if actor.get_status(
            "重甲") is None else -50.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_self_buff_score(context)


class CamelResilienceTrait(Trait):
    def __init__(self) -> None:
        super().__init__("骆驼犬韧性", "受到的技能伤害减半；非伤害技能效果正常。")

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and ctx.is_skill and ctx.raw_damage > 0:
            ctx.raw_damage = round(ctx.raw_damage / 2, 4)


class CamelQuietTurnTrait(Trait):
    def __init__(self) -> None:
        super().__init__("安稳回魔", "敌方英雄回合未受敌方实际伤害时回魔1。")
        self.hurt_this_enemy_turn = False

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is not None and ctx.target is owner and ctx.actual_damage > 0
                and ctx.source is not None and ctx.source.player_id != owner.player_id):
            self.hurt_this_enemy_turn = True

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if owner is None or ended_player_id == owner.player_id:
            return
        if owner.alive and owner.position is not None and not owner.banished and not self.hurt_this_enemy_turn:
            gained = owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{owner.name} 未受敌方伤害，回魔{gained:g}。", source=owner, target=owner)
        self.hurt_this_enemy_turn = False


class CamelGrowlRedirect(StatModifierStatus):
    def __init__(self, declaration_id: Any) -> None:
        super().__init__("低吼改向", description="这次敌方单体攻技改向骆驼犬。",
                         duration=1, tick_scope="any_turn_end")
        self.declaration_id = declaration_id

    def redirect_queued_action(self, battle: Battle, queued: QueuedAction) -> None:
        owner = self.owner
        if owner is None or queued.payload.get("declaration_id") != self.declaration_id:
            return
        if queued.payload.get("camel_growl_redirected"):
            return
        original = _single_ally_recipient(battle, owner, queued)
        if original is None:
            return
        source = battle.units.get(queued.actor_id)
        if source is None or owner.position is None:
            return
        payload = queued.payload
        if queued.action_type == "attack":
            allowed_range = source.targeting_range()
        else:
            skill = source.skill_map().get(str(payload.get("skill_code") or ""))
            if skill is None:
                return
            allowed_range = skill.direct_unit_target_range(battle, source, payload)
        declared = battle.declared_cell_for_target(source, owner, {})
        if declared is None:
            return
        payload["camel_growl_original_target_id"] = original.unit_id
        payload["camel_growl_redirected"] = owner.unit_id
        payload["target_unit_id"] = owner.unit_id
        payload["target_unit_ids"] = [owner.unit_id]
        payload["declared_target_x"], payload["declared_target_y"] = declared.x, declared.y
        if queued.action_type == "attack":
            payload["x"], payload["y"] = declared.x, declared.y
        queued.target_unit_ids = [owner.unit_id]
        queued.target_cells = battle.unit_cells(owner)
        origin = battle.declared_source_position(payload) or source.position
        source_cells = battle.unit_cells_at(source, origin) if origin is not None else []
        distance = min((a.distance_to(b) for a in source_cells for b in battle.unit_cells(owner)),
                       default=10_000)
        if distance > allowed_range:
            payload["action_failed_by_target_redirect"] = True
        battle.log_public_event(f"{owner.name} 的低吼使【{queued.display_name}】改向自己。",
                                source=owner, target=owner)
        owner.remove_status(self, battle)


class CamelGrowlSkill(Skill):
    ai_reaction_simulation_bonus = 12.0
    ai_reaction_score_phase = "after_hidden_source"

    def __init__(self) -> None:
        super().__init__("camel_growl", "低吼",
                         "敌方单体攻技连锁；13×13内敌行动者周围选格瞬移，原目标改为自己；每本人轮最多4次。",
                         max_uses_per_turn=4, timing="passive", target_mode="cell")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        return False, "低吼只能在敌方单体攻技连锁中使用。"

    def can_react_to(self, battle: Battle, actor: Unit, queued: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued)
        if not ok:
            return ok, reason
        return ((True, "") if _growl_cells(battle, actor, queued)
                else (False, "当前攻技不可改向，或敌行动者周围没有合法落点。"))

    def can_react_with_payload(self, battle: Battle, actor: Unit, queued: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued, payload)
        if not ok:
            return ok, reason
        if payload is None or payload.get("x") is None or payload_position(payload) not in _growl_cells(
                battle, actor, queued):
            return False, "请选择敌行动者周围合法落点。"
        return True, ""

    def declared_reaction_landing_valid(self, battle: Battle, actor: Unit,
                                        payload: dict[str, Any]) -> bool:
        source = battle.units.get(str(payload.get("source_actor_id") or ""))
        if (source is None or source.position is None or actor.position is None
                or actor.cannot_move):
            return False
        cell = payload_position(payload)
        return (cell != actor.position and battle.in_bounds(cell)
                and battle.can_place_unit(actor, cell, ignore=actor, mover=actor)
                and min((a.distance_to(b) for a in battle.unit_cells(actor)
                         for b in battle.unit_cells(source)), default=100) <= 6
                and any(max(abs(cell.x - origin.x), abs(cell.y - origin.y)) == 1
                        for origin in battle.unit_cells(source)))

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued: QueuedAction) -> dict[str, Any]:
        return {"cells": positions_to_dict(_growl_cells(battle, actor, queued)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def ai_reaction_payloads(self, battle: Battle, actor: Unit, queued: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id, "action_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in _growl_cells(battle, actor, queued)]

    def ai_lightweight_reaction_candidates(
            self, battle: Battle, actor: Unit, queued: QueuedAction
    ) -> list[tuple[float, dict[str, Any]]]:
        recipient = _single_ally_recipient(battle, actor, queued)
        if recipient is None or recipient is actor:
            return []
        source = battle.units.get(queued.actor_id)
        if source is None:
            return []
        # The dog is an armored bodyguard. Avoid sacrificing it to protect an
        # already safe ally, especially when a conventional shield is cheaper.
        if queued.action_type == "attack" and source.stat("attack") <= recipient.stat("defense"):
            return []
        cells = _growl_cells(battle, actor, queued)
        if not cells:
            return []
        estimate = max(0.0, source.stat("attack") - actor.stat("defense"))
        if queued.action_type == "skill":
            estimate /= 2
        if estimate >= actor.current_hp and recipient.current_hp > actor.current_hp:
            return []
        cell = min(cells, key=lambda point: (
            min(point.distance_to(ally_cell) for ally_cell in battle.unit_cells(recipient)),
            point.x, point.y))
        return [(65.0, {"type": "chain_react", "unit_id": actor.unit_id,
                        "action_code": self.code, "x": cell.x, "y": cell.y})]

    def ai_reaction_score(self, context: Any) -> float:
        recipient = _single_ally_recipient(context.battle, context.actor, context.queued_action)
        if recipient is None or recipient is context.actor:
            return -1000.0
        if not self.ai_lightweight_reaction_candidates(context.battle, context.actor,
                                                        context.queued_action):
            return -1000.0
        return 55.0 + max(0.0, context.threat(recipient)) * 2

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued: QueuedAction) -> None:
        destination = payload_position(payload)
        if destination not in _growl_cells(battle, actor, queued):
            return
        moved = battle.move_unit(actor, destination, via_skill=True, allow_anywhere=True,
                                 triggered_by_reaction=True, tags={"camel_growl"})
        if moved.end != destination:
            return
        actor.add_status(CamelGrowlRedirect(queued.payload.get("declaration_id")), source=actor)
        battle.log_public_event(f"{actor.name} 低吼并瞬移至敌行动者身旁。", source=actor, target=actor)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("低吼只能连锁使用。")


__all__ = [
    "CamelFatSkill", "CamelArmorSkill", "CamelResilienceTrait", "CamelQuietTurnTrait",
    "CamelGrowlSkill",
]
