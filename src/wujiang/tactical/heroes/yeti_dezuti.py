"""R385 德祖提: ring attacks, lasting wounds and optional death rescue."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Trait, Unit,
    direct_scoring,
)
from wujiang.tactical.heroes.common import positions_to_dict


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class DezutiRingAttack(Trait):
    def __init__(self) -> None:
        super().__init__("攻击一周", "每次普攻攻击2×2身体外一周所有敌方单位。")

    def ring(self, battle: Battle, actor: Unit) -> list[Position]:
        body = battle.unit_cells(actor)
        if not body:
            return []
        occupied = {(cell.x, cell.y) for cell in body}
        return [Position(x, y)
                for y in range(max(0, min(cell.y for cell in body) - 1),
                               min(battle.height, max(cell.y for cell in body) + 2))
                for x in range(max(0, min(cell.x for cell in body) - 1),
                               min(battle.width, max(cell.x for cell in body) + 2))
                if (x, y) not in occupied]

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return self.ring(battle, actor) if actor is self.owner else None

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if actor is not self.owner or (payload or {}).get("reaction_attack"):
            return {}
        return {"area_attack": True, "single_hit_per_recipient": True,
                "attack_cells": positions_to_dict(self.ring(battle, actor))}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        if actor is not self.owner:
            return None
        cells = self.ring(battle, actor)
        enemies = [unit for unit in battle.effect_units_at_cells(cells)
                   if actor.is_enemy_of(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in enemies],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "pattern_cells", "patterns": [positions_to_dict(cells)]}}


class DezutiPierceCoin(Trait):
    def __init__(self) -> None:
        super().__init__("环击破魔硬币", "每次普攻声明公开1/2破魔，所有命中目标共用结果。")

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        if self.owner is None or action_type != "attack" or payload.get("attack_variant") == "allied_heal":
            return
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            payload["dezuti_pierce_probability"] = 0.5
            return
        pierced = battle.roll_chance(0.5, action_name="德祖提环击破魔",
                                     beneficiary_player_id=self.owner.player_id)
        payload["dezuti_pierced"] = pierced
        if pierced:
            payload["ignore_shield"] = True
        battle.log_public_event(
            f"{self.owner.name} 的{self.display_label()}掷币{'成功，普攻破魔' if pierced else '失败，普攻未获得破魔'}。", source=self.owner)

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if not direct_scoring() or ctx.source is not self.owner or ctx.is_skill:
            return
        action = getattr(battle, "resolving_action", None)
        payload = action.payload if action is not None and action.actor_id == self.owner.unit_id else {}
        ctx.forecast_shield_pierce_probability = (
            float(bool(payload["dezuti_pierced"])) if "dezuti_pierced" in payload else 0.5)


class DezutiWound(StatusEffect):
    def __init__(self, lost: float) -> None:
        super().__init__("德祖提不可回复伤口", "本场这部分普攻实际失血无法回复。")
        self.unrecoverable_hp = max(0.0, float(lost))

    def max_recoverable_hp(self) -> float | None:
        return max(0.0, self.owner.max_health - self.unrecoverable_hp) if self.owner else None

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["unrecoverable_hp"] = round(self.unrecoverable_hp, 4)
        return data


class DezutiBasicWound(Trait):
    def __init__(self) -> None:
        super().__init__("普攻不可回复伤口", "普攻实际造成的失血在本场无法回复。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is not self.owner or ctx.is_skill or ctx.actual_damage <= 0:
            return
        target = ctx.target
        status = target.get_status("德祖提不可回复伤口")
        if isinstance(status, DezutiWound):
            status.unrecoverable_hp = min(target.max_health, status.unrecoverable_hp + ctx.actual_damage)
        else:
            target.add_status(DezutiWound(ctx.actual_damage), source=self.owner)


class DezutiDamageMana(Trait):
    def __init__(self) -> None:
        super().__init__("受伤回魔", "每段实际受到伤害后魔+1。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and ctx.actual_damage > 0:
            gained = self.owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{self.owner.name} 受伤后魔+{gained:g}。",
                                        source=self.owner, target=self.owner)


class YetiUndyingSkill(Skill):
    """Visible source skill; its death trigger is owned by the paired trait."""

    def __init__(self) -> None:
        super().__init__("yeti_undying_guard", "加护。不灭之身",
                         "被破坏后每本人回合可尝试一次；公开1/2成功后选友军附近7×7合法落格满状态复活。",
                         max_uses_per_turn=1, target_mode="self", passive=True, timing="passive")

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        return False, "仅在本人被破坏后发动。"

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        return None


class DezutiUndyingTrait(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True
    _prompt = "不灭之身：选择复活落格"

    def __init__(self) -> None:
        super().__init__("不灭之身复活", "被破坏后可公开掷1/2硬币，成功在友军周围7×7满状态复活。")

    def legal_landings(self, battle: Battle) -> list[Position]:
        owner = self.owner
        if owner is None:
            return []
        candidates: set[Position] = set()
        for ally in battle.player_units(owner.player_id):
            if ally is owner or not _present(ally):
                continue
            for center in battle.unit_cells(ally):
                for y in range(max(0, center.y - 3), min(battle.height, center.y + 4)):
                    for x in range(max(0, center.x - 3), min(battle.width, center.x + 4)):
                        pos = Position(x, y)
                        if battle.can_place_unit(owner, pos, ignore=owner, mover=owner):
                            candidates.add(pos)
        return sorted(candidates, key=lambda pos: (pos.y, pos.x))

    def on_owner_destruction_pending(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or owner.alive or owner.position is None:
            return
        skill = owner.skill_map().get("yeti_undying_guard")
        if skill is None:
            return
        skill.sync_turn_scope(battle)
        if skill.uses_this_turn >= 1:
            return
        cells = self.legal_landings(battle)
        if not cells:
            return
        selected = battle.optional_position_choice(
            owner, ["use"], action_name="德祖提被破坏：尝试不灭之身？",
            kind="optional_skill_use", choice_context={"dezuti_undying": "activate",
                                                       "source_unit_id": owner.unit_id})
        if selected != "use":
            return
        skill.uses_this_turn += 1
        skill.uses_this_battle += 1
        success = battle.roll_chance(0.5, action_name="不灭之身",
                                     beneficiary_player_id=owner.player_id)
        battle.log_public_event(f"{owner.name} 的不灭之身{'成功' if success else '失败'}。",
                                source=owner, target=owner)
        if not success:
            return
        options = [f"{cell.x},{cell.y}" for cell in cells]
        chosen = battle.optional_position_choice(
            owner, options, action_name=self._prompt, kind="required_placement",
            choice_context={"dezuti_undying": "landing", "source_unit_id": owner.unit_id,
                            "placement_cells": [cell.to_dict() for cell in cells]},
        )
        if chosen not in options:
            return
        landing = cells[options.index(chosen)]
        if not battle.can_place_unit(owner, landing, ignore=owner, mover=owner):
            return
        for status in list(owner.statuses):
            if status.duration is not None or isinstance(status, DezutiWound):
                owner.remove_status(status, battle)
        owner.position = landing
        owner.current_hp = owner.max_health
        owner.current_mana = owner.max_mana()
        owner.alive = True
        owner.banished = False
        owner.turn_ready = battle.current_turn_slot_unit_id() == owner.unit_id
        owner.attacks_used = 0
        owner.move_used = False
        battle.log_public_event(f"{owner.name} 在 ({landing.x},{landing.y}) 满状态复活。",
                                source=owner, target=owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if actor is not self.owner:
            return None
        step = (prompt.get("choice_context") or {}).get("dezuti_undying")
        if step == "activate":
            return 200.0 if choice == "use" else None
        if step != "landing":
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearest = min((max(abs(cell.x - unit.position.x), abs(cell.y - unit.position.y))
                       for unit in enemies), default=5)
        return 100.0 - abs(nearest - 2) * 8.0
