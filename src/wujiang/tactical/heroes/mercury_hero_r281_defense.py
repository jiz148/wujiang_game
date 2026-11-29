"""R281's optional allied rescue and source teleport in one reaction."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, Position, QueuedAction, Skill, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict


class MercuryDefenseSkill(Skill):
    is_displacement_skill = True
    ai_owned_reaction_only = True
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__(
            "mercury_defense", "防御水银",
            "被动：每回合一次；周围9×9友军受普攻或技能影响时，可使其移动一格，然后本体瞬移至其原格；原动作照常结算。",
            timing="passive", max_uses_per_turn=1, target_mode="ally",
        )

    @staticmethod
    def _in_neighborhood(battle: Battle, actor: Unit, ally: Unit) -> bool:
        return any(max(abs(left.x - right.x), abs(left.y - right.y)) <= 4
                   for left in battle.unit_cells(actor)
                   for right in battle.unit_cells(ally))

    def landings(self, battle: Battle, actor: Unit, ally: Unit) -> list[Position]:
        if (actor.position is None or ally.position is None or actor.cannot_move
                or ally.cannot_move or getattr(ally, "attached_to_unit_id", None)
                or getattr(ally, "standable_terrain", False)
                or ally.direct_effects_blocked()
                or ally.skill_non_damage_effects_blocked()):
            return []
        origin = ally.position
        if any(not status.allows_unit_position(battle, actor, origin)
               for status in actor.statuses):
            return []
        result: list[Position] = []
        for cell in battle.reachable_positions(
                ally, max_distance=1, exact_distance=1,
                straight_only=True):
            ally.position = cell
            try:
                can_replace = battle.can_place_unit(actor, origin, ignore=actor, mover=actor)
            finally:
                ally.position = origin
            if can_replace:
                result.append(cell)
        return sorted(set(result), key=lambda cell: (cell.y, cell.x))

    def eligible_allies(self, battle: Battle, actor: Unit,
                        queued: QueuedAction) -> list[Unit]:
        if queued.source_player_id == actor.player_id or queued.action_type not in {
                "attack", "skill", "skill_effect"}:
            return []
        affected = battle.reaction_affected_units(queued)
        return [unit for unit in affected if unit.player_id == actor.player_id
                and unit.position is not None and self._in_neighborhood(battle, actor, unit)
                and self.landings(battle, actor, unit)]

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        return ((True, "") if self.eligible_allies(battle, actor, queued_action)
                else (False, "周围9×9没有能移动一格的受影响友军。"))

    def execute(self, battle: Battle, actor: Unit,
                payload: dict[str, Any]) -> None:
        raise ActionError("防御水银只能在敌方攻击或技能连锁时使用。")

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: QueuedAction) -> dict[str, Any]:
        allies = self.eligible_allies(battle, actor, queued_action)
        cells = {cell for ally in allies for cell in self.landings(battle, actor, ally)}
        return {"cells": positions_to_dict(sorted(cells,
                key=lambda cell: (cell.y, cell.x))),
                "target_unit_ids": [unit.unit_id for unit in allies],
                "secondary_cells": positions_to_dict(battle.unit_cells(actor)),
                "requires_target": False, "choice_after_cast": True}

    def ai_reaction_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return [dict(context.base_payload)] if self.eligible_allies(
            context.battle, context.actor, context.queued_action) else []

    def ai_lightweight_reaction_score(self, battle: Battle, actor: Unit,
                                      queued_action: QueuedAction,
                                      payload: dict[str, Any]) -> float:
        allies = self.eligible_allies(battle, actor, queued_action)
        allies = [unit for unit in allies if unit is not actor]
        if not allies:
            return -1000.0
        return max(32.0 + (35.0 if battle.queued_action_would_damage_unit(
            queued_action, unit) else 0.0)
            + 25.0 * (1.0 - unit.current_hp / max(1.0, unit.max_health))
            for unit in allies)

    def ai_reaction_score(self, context: Any) -> float:
        return self.ai_lightweight_reaction_score(context.battle, context.actor,
                                                  context.queued_action, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if context.get("mercury_defense") != actor.unit_id:
            return None
        if context.get("stage") == "ally":
            ally = battle.units.get(choice)
            if ally is None:
                return -1000.0
            if ally is actor:
                return -1000.0
            return 10.0 + 40.0 * (1.0 - ally.current_hp / max(1.0, ally.max_health))
        if context.get("stage") == "landing":
            try:
                x, y = (int(part) for part in choice.split(",", 1))
            except ValueError:
                return -1000.0
            cell = Position(x, y)
            queued = battle.resolving_action
            target_cells = set(queued.target_cells) if queued is not None else set()
            return 20.0 if cell not in target_cells else 1.0
        return None

    def react(self, battle: Battle, actor: Unit,
              payload: dict[str, Any], queued_action: QueuedAction) -> None:
        allies = self.eligible_allies(battle, actor, queued_action)
        if not allies:
            return
        ids = [unit.unit_id for unit in allies]
        selected = battle.optional_position_choice(
            actor, ids, action_name="防御水银：选择受影响友军",
            kind="required_unit_selection",
            choice_context={"source_unit_id": actor.unit_id,
                            "mercury_defense": actor.unit_id, "stage": "ally"},
        )
        ally = battle.units.get(selected) if selected in ids else allies[0]
        if ally is None or ally.position is None:
            return
        cells = self.landings(battle, actor, ally)
        if not cells:
            return
        options = [f"{cell.x},{cell.y}" for cell in cells]
        chosen = battle.optional_position_choice(
            actor, options, action_name=f"防御水银：选择 {ally.name} 的一步落格",
            kind="required_placement",
            choice_context={"source_unit_id": actor.unit_id,
                            "mercury_defense": actor.unit_id, "stage": "landing",
                            "protected_unit_id": ally.unit_id},
        )
        if chosen not in options:
            chosen = options[0]
        x, y = (int(part) for part in chosen.split(",", 1))
        original = ally.position
        moved = battle.move_unit(
            ally, Position(x, y), via_skill=True, forced=True,
            triggered_by_reaction=True, max_distance=1,
            tags={self.code, "allied_rescue"},
        )
        if moved.cancelled or ally.position == original or not actor.alive:
            return
        teleported = battle.move_unit(
            actor, original, via_skill=True, allow_anywhere=True,
            triggered_by_reaction=True, tags={self.code, "mercury_teleport"},
        )
        if not teleported.cancelled:
            battle.log_public_event(
                f"{actor.name} 用防御水银移开 {ally.name} 并瞬移至其原格；原行动继续。",
                source=actor, target=ally,
            )
