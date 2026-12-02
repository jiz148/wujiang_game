"""R186 装傻的负鼠: a one-use death handoff and an uncancellable legal move."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict


def _smile_cells(battle: Battle, origin: Position) -> list[Position]:
    return [Position(x, y) for x in range(origin.x - 3, origin.x + 4)
            for y in range(origin.y - 3, origin.y + 4)
            if battle.in_bounds(Position(x, y))]


SMILE_POWER = 5


def _smile_blast_value(battle: Battle, owner: Unit, origin: Position) -> float:
    cells = _smile_cells(battle, origin)
    value = 0.0
    for unit in battle.effect_units_at_cells(cells, ignore=owner):
        enemy = unit.player_id != owner.player_id
        if enemy and unit.is_stealthed():
            continue
        if unit.magic_immunity or unit.total_shields() > 0:
            continue
        hits = max(1, battle.unit_hit_count_for_cells(unit, cells))
        damage = battle.damage_rule.calculate_damage(SMILE_POWER + hits - 1, unit.stat("defense"))
        damage = min(unit.current_hp, unit.damage_fraction_after_limits(damage))
        value += damage if enemy else -damage * 1.5
    return value


class OpossumFreeSkill(StatusEffect):
    def __init__(self, granted_on_turn: int | None = None) -> None:
        super().__init__("负鼠接力", "接位后可立即使用，直到接位者下一个本人轮结束前可免费使用一次原本费魔的技能。")
        self.granted_on_turn = granted_on_turn
        self.available = True

    def extra_turn_skill_use_available(self, battle: Battle, actor: Unit, skill: Skill) -> bool:
        return (self.available and actor is self.owner
                and skill.timing in {"active", "instant", "passive"} and skill.mana_cost > 0)

    def consume_extra_turn_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        self.available = False
        battle.log_public_event(f"{actor.name} 消耗负鼠接力，免费额外使用【{skill.name}】。", source=actor)
        actor.remove_status(self, battle)

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if (self.owner is not None and battle.unit_belongs_to_current_turn(self.owner)
                and battle.turn_number != getattr(self, "granted_on_turn", None)):
            self.owner.remove_status(self, battle)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["extra_free_skill_available"] = self.available
        return data


class OpossumMobility(Trait):
    def __init__(self) -> None:
        super().__init__("负鼠韧性", "合法移动不会被效果无效化；速不会低于原生数值。")

    def prevents_move_cancellation(self, battle: Battle, ctx: Any) -> bool:
        return ctx.unit is self.owner and self.owner is not None and self.owner.alive

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(6.0, value) if stat_name == "speed" else value

    def modify_received_stat_change(self, component: Any, stat_name: str,
                                    previous: float, current: float) -> float:
        if stat_name == "speed" and current < previous:
            return previous
        return current


class OpossumSmileSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("opossum_smile", "弱者的微笑",
                         "本场一次；破坏自身，可选对周围7×7造成威力5的伤害。合法友军接位后，直到下一个本人轮结束前可免费施技一次。",
                         max_uses_per_battle=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = _smile_cells(battle, actor.position) if actor.position is not None else []
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells)
                                    if unit is not actor],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.position is None or not actor.alive:
            return -1000.0
        net = max(0.0, _smile_blast_value(battle, actor, actor.position)) * 48.0
        handoff = 0.0
        for ally in battle.player_units(actor.player_id):
            if ally is actor or ally.position is None or not ally.alive or ally.magic_immunity:
                continue
            if not battle.can_place_unit(ally, actor.position, ignore=actor, mover=ally):
                continue
            paid = any(skill.timing == "active" and skill.mana_cost > 0
                       and skill.cooldown_remaining == 0 for skill in ally.skills)
            handoff = max(handoff, 30.0 + (25.0 if paid else 0.0))
        sacrifice = max(28.0, actor.current_hp * 28.0)
        return net + handoff - sacrifice - 20.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor._opossum_smile_voluntary = True
        actor.current_hp = 0.0
        actor.alive = False
        battle.cleanup_dead_units()


class OpossumDeathSmile(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("负鼠遗愿", "被破坏时可发动弱者的微笑。")

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        step = (prompt.get("choice_context") or {}).get("opossum_smile_step")
        if actor is not self.owner or not step:
            return None
        if step == "activate":
            return 20.0 if choice == "use" else -20.0
        if step == "explode":
            origin = getattr(actor, "last_position", None) or actor.position
            if origin is None:
                return -100.0
            net = _smile_blast_value(battle, actor, origin) * 45.0
            return net if choice == "use" else 0.0
        if step == "handoff":
            ally = battle.units.get(choice)
            if ally is None:
                return -1000.0
            return 25.0 + (20.0 if any(skill.timing == "active" and skill.mana_cost > 0
                                        for skill in ally.skills) else 0.0) + ally.stat("attack") * 4.0
        return None

    def on_owner_destruction_pending(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or owner.alive or owner.position is None:
            return
        skill = owner.skill_map().get("opossum_smile")
        if skill is None:
            return
        voluntary = bool(owner.__dict__.pop("_opossum_smile_voluntary", False))
        if not voluntary:
            if skill.uses_this_battle >= 1:
                return
            chosen = battle.optional_position_choice(
                owner, ["use"], action_name="负鼠被破坏：发动弱者的微笑？",
                kind="optional_skill_use", choice_context={"opossum_smile_step": "activate"})
            if chosen != "use":
                return
            skill.uses_this_battle = 1
        origin = owner.position
        explode = battle.optional_position_choice(
            owner, ["use"], action_name="弱者的微笑：引爆周围7×7？",
            kind="optional_skill_use", choice_context={"opossum_smile_step": "explode"}) == "use"
        cells = _smile_cells(battle, origin) if explode else []
        targets = battle.effect_units_at_cells(cells, ignore=owner) if explode else []
        battle.queue_skill_effect_action(
            actor=owner, display_name="弱者的微笑", effect_code="opossum_smile_effect",
            target_units=targets, target_cells=cells, include_cell_units=False,
            payload={"after_death_effect": True, "requires_choice_replay": True,
                     "origin_x": origin.x, "origin_y": origin.y,
                     **({"attack_power": SMILE_POWER} if explode else {})},
            effect_resolver=self.resolve_smile,
        )
        battle.log_public_event(f"{owner.name} 以弱者的微笑留下最后一次接力。", source=owner)

    @staticmethod
    def resolve_smile(battle: Battle, owner: Unit, queued: QueuedAction) -> None:
        origin = Position(int(queued.payload["origin_x"]), int(queued.payload["origin_y"]))
        for unit_id in queued.target_unit_ids:
            unit = battle.units.get(unit_id)
            if unit is None or not unit.alive or unit.banished or unit.position is None:
                continue
            hits = battle.unit_hit_count_for_cells(unit, queued.target_cells)
            if hits:
                battle.resolve_damage(DamageContext(
                    source=owner, target=unit, attack_power=SMILE_POWER, is_skill=True,
                    action_name="弱者的微笑", tags={"skill", "opossum_smile"}, area_cell_hits=hits,
                ))
        allies = [unit.unit_id for unit in battle.player_units(owner.player_id)
                  if unit.alive and not unit.banished and unit.position is not None and not unit.magic_immunity
                  and battle.can_place_unit(unit, origin, ignore=unit, mover=unit)]
        handoff = battle.optional_position_choice(
            owner, allies, action_name="弱者的微笑：选择接位友军",
            kind="optional_unit_selection", choice_context={"opossum_smile_step": "handoff"})
        if handoff is None:
            return
        ally = battle.units[handoff]
        battle.move_unit(ally, origin, via_skill=True, forced=True, allow_anywhere=True,
                         max_distance=max(battle.width, battle.height))
        if not ally.alive or ally.banished or ally.position != origin:
            return
        ally.add_status(OpossumFreeSkill(granted_on_turn=battle.turn_number), source=owner)
        battle.log_public_event(f"{ally.name} 接位，可在下一个本人轮结束前额外免费使用一次费魔技能。",
                                source=owner, target=ally)
