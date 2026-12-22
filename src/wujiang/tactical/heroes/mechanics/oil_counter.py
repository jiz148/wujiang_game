"""Stacking oil counters and the action checks shared by their holders."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, MoveContext, QueuedAction, StatusEffect, Unit
from wujiang.tactical.prediction import forecasting_active


class OilCounter(StatusEffect):
    negative_effect = True
    sides = 6

    def __init__(self, points: int = 1) -> None:
        super().__init__("泼油计数点")
        self.points = points
        self.description = f"当前{self.points}点，每次行动掷六面骰，点数大于{self.points}才成功。"

    @property
    def ai_action_success_probability(self) -> float:
        return max(0, self.sides - self.points) / self.sides

    def _fails(self, battle: Battle, action_name: str) -> bool:
        # Candidate scores already include this probability. Never spend a
        # live die or open a reroll prompt while evaluating those candidates.
        if forecasting_active() or getattr(battle, "_ai_probe_active", False):
            return self.points >= self.sides
        rolled = battle.roll_die(
            self.sides, action_name=f"泼油判定（{action_name}，需大于{self.points}）",
            beneficiary_player_id=self.owner.player_id, success_above=self.points,
        )
        failed = rolled <= self.points
        battle.log_public_event(
            f"{self.owner.name} 行动【{action_name}】时有{self.points}个泼油计数点，"
            f"掷出{rolled}，判定{'失败' if failed else '成功'}。", source=self.owner,
        )
        return failed

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        # Only the original declaration rolls. Follow-up hits, previews and
        # the notification copy for a prepaid reaction are not new actions.
        action = getattr(battle, "_currently_declaring_action", None)
        if (action is not None and action.payload is payload and action_type in {"attack", "skill"}
                and self._fails(battle, action.display_name)):
            payload["action_failed_by_effect"] = self.name

    def on_before_normal_move(self, battle: Battle, ctx: MoveContext) -> None:
        action = battle.resolving_action
        if action is not None and (action.action_type != "move" or action.actor_id != ctx.unit.unit_id):
            return
        if self._fails(battle, "移动"):
            ctx.cancelled = True
            ctx.tags.add("spend_steps_on_cancel")
            ctx.reason = f"{ctx.unit.name} 因【{self.name}】移动失败，留在原格。"

    def blocks_reaction_resolution(self, battle: Battle, queued_action: QueuedAction) -> bool:
        return self._fails(battle, queued_action.display_name)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        return {**super().to_public_dict(battle), "points": self.points}


def oil_count(unit: Unit) -> int:
    status = unit.get_status("泼油计数点")
    return status.points if isinstance(status, OilCounter) else 0


def add_oil(battle: Battle, target: Unit, source: Unit) -> None:
    # A stack is a new negative application, including for immunity and
    # reaction previews. Keep the old count if the new application is blocked.
    old = target.get_status("泼油计数点")
    status = OilCounter(oil_count(target) + 1)
    target.add_status(status, source=source)
    if status not in target.statuses:
        return
    if isinstance(old, OilCounter):
        target.remove_status(old)
    battle.log_public_event(f"{target.name} 获得1个泼油计数点，共{status.points}点。",
                            source=source, target=target)


def remove_oil(battle: Battle, target: Unit) -> int:
    status = target.get_status("泼油计数点")
    if not isinstance(status, OilCounter):
        return 0
    target.remove_status(status, battle)
    return status.points
