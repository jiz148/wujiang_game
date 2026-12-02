"""R179 六武冢。枪左: two-cell spear attacks, rush, dance, and clan guard."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, ActionMiss, Battle, Position, QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import payload_direction, payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.clan_guard import ClanGuardTraitBase, clan_neighbors, present
from wujiang.tactical.heroes.mechanics.directional_line_attack import DirectionalLineBasicAttack
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


def _spear_cells(battle: Battle, origin: Position, direction: tuple[int, int]) -> list[Position]:
    dx, dy = direction
    return [cell for step in (1, 2)
            if battle.in_bounds(cell := origin.offset(dx * step, dy * step))]


class SpearTwoCellAttack(DirectionalLineBasicAttack):
    def __init__(self) -> None:
        super().__init__("枪左两格普攻", "每次普攻选择八方向之一，攻击本人起向该方向连续两格的敌军。",
                         line_length=2)


class SpearWeatherTrait(Trait):
    def __init__(self) -> None:
        super().__init__("霞城枪士", "在紫炎的霞城中速+1，且本人普攻次数至少为2。")

    def _active(self) -> bool:
        owner = self.owner
        reference = getattr(owner, "_battle_ref", None)
        battle = reference() if reference is not None else None
        return bool(owner is not None and battle is not None
                    and battle.unit_in_weather("紫炎的霞城", owner))

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name == "speed" and self._active() else value

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return max(value, 2) if self._active() else value


class SpearClanGuardTrait(ClanGuardTraitBase):
    def __init__(self) -> None:
        super().__init__("枪左同族掩护", "周围11×11有六武冢/紫炎名单位时攻+1，并可替该友军代受致命伤。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        reference = getattr(owner, "_battle_ref", None)
        battle = reference() if reference is not None else None
        return (value + 1 if stat_name == "attack" and owner is not None
                and battle is not None and clan_neighbors(battle, owner) else value)


def _rush_recipients(battle: Battle, actor: Unit, queued: QueuedAction) -> list[Unit]:
    declared = set(queued.target_unit_ids)
    return [target for target in battle.effect_units_at_cells(queued.target_cells)
            if target.unit_id in declared and target.player_id != actor.player_id and present(target)]


def _resolve_rush_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    if not present(actor):
        return
    for target in _rush_recipients(battle, actor, queued):
        battle.resolve_attack_damage(
            actor, target, action_name="六武冢的速攻",
            tags={"spear_rush", "area_attack"},
            payload={"queued_resolution": True, "reaction_attack": True,
                     "attack_cells": positions_to_dict(queued.target_cells),
                     "area_attack": True, "single_hit_per_recipient": True})


class SpearRushSkill(Skill):
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("spear_rush", "六武冢的速攻",
                         "每本人轮一次；移动最多6格，再向选定方向连续发出4次两格普攻。",
                         max_uses_per_turn=1, target_mode="cell")

    def landings(self, battle: Battle, actor: Unit) -> list[Position]:
        return [] if actor.cannot_move or actor.position is None else battle.reachable_positions(
            actor, max_distance=6)

    def aim(self, battle: Battle, actor: Unit,
            payload: dict[str, Any], *, landings: list[Position] | None = None) -> tuple[Position, list[Position]]:
        landing = payload_position(payload)
        direction = payload_direction(payload)
        if landing not in (self.landings(battle, actor) if landings is None else landings):
            raise ActionError("速攻落格不在六格合法位移内。")
        cells = _spear_cells(battle, landing, direction)
        if not cells:
            raise ActionError("速攻的攻击方向已超出棋盘。")
        return landing, cells

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        landings = self.landings(battle, actor)
        if not landings:
            return False, "速攻没有合法落格。"
        if payload is not None and ("x" in payload or "direction" in payload):
            try:
                self.aim(battle, actor, payload, landings=landings)
            except (ActionError, KeyError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        landings = self.landings(battle, actor)
        directions = [{"dx": dx, "dy": dy, "label": f"{dx:+d},{dy:+d}"} for dx, dy in ALL_DIRECTIONS]
        allowed_directions = {
            f"{landing.x},{landing.y}": [direction for direction in directions if battle.in_bounds(
                landing.offset(direction["dx"], direction["dy"]))]
            for landing in landings
        }
        return {"cells": positions_to_dict(landings), "target_unit_ids": [],
                "secondary_cells": positions_to_dict(sorted({cell for landing in landings
                                                              for direction in ALL_DIRECTIONS
                                                              for cell in _spear_cells(battle, landing, direction)},
                                                             key=lambda cell: (cell.y, cell.x))),
                "requires_target": True,
                "selection": {"mode": "cell_direction", "directions": directions,
                              "directions_by_cell": allowed_directions}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.aim(battle, actor, payload)[1]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def committed_effect_covers_target(self, battle: Battle, actor: Unit, queued_action: QueuedAction,
                                       target: Unit) -> bool | None:
        if queued_action.payload.get("effect_code") != "spear_rush_hit":
            return None
        return not target.physical_immunity and target in _rush_recipients(battle, actor, queued_action)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": landing.x, "y": landing.y, "direction": {"dx": dx, "dy": dy}}
                for landing in self.landings(battle, actor) for dx, dy in ALL_DIRECTIONS
                if _spear_cells(battle, landing, (dx, dy))]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        battle, actor = context.battle, context.actor
        payloads = self.ai_payload_candidates(battle, actor, context.action)
        if len(payloads) > 64:
            # The standard candidate builder trims the raw list to 64 before scoring.
            # Rank legal lines first so a useful six-step landing can reach that scoring pass.
            def value(payload: dict[str, Any]) -> float:
                landing = payload_position(payload)
                cells = _spear_cells(battle, landing, payload_direction(payload))
                return self._line_value(battle, actor, landing, cells)

            payloads.sort(key=value, reverse=True)
        return payloads

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            landing, cells = self.aim(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        return self._line_value(battle, actor, landing, cells)

    @staticmethod
    def _line_value(battle: Battle, actor: Unit, landing: Position, cells: list[Position]) -> float:
        value = -35.0
        for target in battle.effect_units_at_cells(cells):
            if target.player_id == actor.player_id or not present(target) or target.physical_immunity:
                continue
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
            value += min(target.current_hp, damage * max(0, 4 - target.total_shields())) * 220.0
        if actor.position is not None:
            value -= min(12.0, landing.distance_to(actor.position) * 2.0)
        return value if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            landing, cells = self.aim(battle, actor, payload)
            movement = battle.move_unit(actor, landing, via_skill=True,
                                        max_distance=6, tags={"spear_rush"})
        except ActionError as exc:
            raise ActionMiss("速攻位移未完成。") from exc
        if movement.cancelled or actor.position != landing or not present(actor):
            raise ActionMiss("速攻位移未完成，后续四击落空。")
        for index in range(4):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"六武冢的速攻·第{index+1}击",
                effect_code="spear_rush_hit", target_cells=cells,
                payload={"attack_cells": positions_to_dict(cells), "refresh_cell_targets": True},
                effect_resolver=_resolve_rush_hit, segment_index=index+1, segment_count=4)


class SpearDanceBuff(StatusEffect):
    def __init__(self, duration: int) -> None:
        super().__init__("收枪舞步加攻", "直到下一本人进攻轮结束前，普攻次数+1。",
                         duration=duration, tick_scope="owner_turn_end")

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + 1


class SpearDanceSkill(Skill):
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_reaction_score_phase = "after_hidden_source"

    def __init__(self) -> None:
        super().__init__("spear_dance", "收枪舞步",
                         "每本人轮一次；主动或连锁移动最多3格，普攻次数+1至下一本人轮结束。",
                         max_uses_per_turn=1, target_mode="cell")

    @property
    def reaction_timing(self) -> str:
        return "passive"

    @property
    def reaction_chain_speed(self) -> int:
        return 2

    def landings(self, battle: Battle, actor: Unit) -> list[Position]:
        return [] if actor.cannot_move or actor.position is None else battle.reachable_positions(
            actor, max_distance=3)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.landings(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.player_id != battle.active_player:
            return False, "收枪舞步只可在本人进攻轮主动使用，或在连锁中作为被动使用。"
        if not self.landings(battle, actor):
            return False, "收枪舞步没有合法落格。"
        if payload is not None and "x" in payload:
            try:
                return (True, "") if payload_position(payload) in self.landings(battle, actor) else (
                    False, "收枪舞步落格超出三格。")
            except (KeyError, TypeError, ValueError):
                return False, "收枪舞步需要合法落格。"
        return True, ""

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.landings(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            landing = payload_position(payload)
        except (KeyError, TypeError, ValueError):
            return -1000.0
        extra_attack = not actor.has_status("收枪舞步加攻")
        if (landing not in self.landings(battle, actor) or actor.cannot_attack
                or actor.attacks_used >= actor.attack_actions_per_turn() + extra_attack):
            return -1000.0
        cells = [cell for direction in ALL_DIRECTIONS for cell in _spear_cells(battle, landing, direction)]
        close_enemy = any(target.player_id != actor.player_id and present(target) and not target.physical_immunity
                          for target in battle.effect_units_at_cells(cells))
        return 155.0 if close_enemy else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def _move(self, battle: Battle, actor: Unit, cell: Position,
              *, reaction: bool) -> None:
        if cell not in self.landings(battle, actor):
            raise ActionMiss("收枪舞步落格已不可用。")
        result = battle.move_unit(actor, cell, via_skill=True, max_distance=3,
                                  triggered_by_reaction=reaction, tags={"spear_dance"})
        if result.cancelled or actor.position != cell:
            raise ActionMiss("收枪舞步位移未成功。")
        old = actor.get_status("收枪舞步加攻")
        if old is not None:
            actor.remove_status(old, battle)
        duration = 2 if actor.player_id == battle.active_player else 1
        actor.add_status(SpearDanceBuff(duration), source=actor)
        battle.log_public_event(f"{actor.name} 收枪舞步，普攻次数+1。", source=actor)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        self._move(battle, actor, payload_position(payload), reaction=False)

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.source_player_id == actor.player_id or not self.landings(battle, actor):
            return False, "只能在敌方行动连锁中移动。"
        if actor.unit_id not in queued_action.reaction_target_unit_ids:
            return False, "只能在自身受敌方动作影响时连锁。"
        return True, ""

    def can_react_with_payload(self, battle: Battle, actor: Unit,
                               queued_action: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        try:
            return (True, "") if payload_position(payload or {}) in self.landings(battle, actor) else (
                False, "收枪舞步落格超出三格。")
        except (KeyError, TypeError, ValueError):
            return False, "需要选择收枪舞步落格。"

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: QueuedAction) -> dict[str, Any]:
        return self.preview(battle, actor)

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id, "action_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.landings(battle, actor)]

    def ai_lightweight_reaction_candidates(
            self, battle: Battle, actor: Unit,
            queued_action: QueuedAction) -> list[tuple[float, dict[str, Any]]]:
        if (not self.can_react_to(battle, actor, queued_action)[0]
                or actor.unit_id not in queued_action.reaction_target_unit_ids):
            return []
        source = battle.units.get(queued_action.actor_id)
        scored = []
        for payload in self.ai_reaction_payloads(battle, actor, queued_action, {}):
            cell = Position(int(payload["x"]), int(payload["y"]))
            safe = cell not in queued_action.target_cells
            if queued_action.action_type == "attack" and present(source):
                dx, dy = cell.x - source.position.x, cell.y - source.position.y
                safe = safe and dx != 0 and dy != 0 and abs(dx) != abs(dy)
            if safe:
                scored.append((105.0, payload))
        return scored

    def ai_reaction_score(self, context: Any) -> float:
        cell = context.destination()
        if cell is None:
            return -100.0
        threat = context.threat(context.proxy_target())
        position = context.skill_context(self.code).move_score(
            cell, context.skill_context(self.code).hero_style())
        source = context.battle.units.get(context.queued_action.actor_id)
        still_on_attack_line = False
        if context.queued_action.action_type == "attack" and present(source):
            dx, dy = cell.x - source.position.x, cell.y - source.position.y
            still_on_attack_line = (dx == 0 or dy == 0 or abs(dx) == abs(dy))
        return threat + position / 2 + 100 - (
            threat + 120 if context.destination_still_targeted(cell) or still_on_attack_line else 0)

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        self._move(battle, actor, payload_position(payload), reaction=True)

