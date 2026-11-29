"""The source-row name 飞越 for the established three-cell 飞跃 action."""

from wujiang.tactical.heroes.common import DashMoveSkill


def source_named_flyover() -> DashMoveSkill:
    return DashMoveSkill(
        "fly_leap", "飞越", "费1魔，每本人轮一次，直线飞行恰好3格。",
        max_distance=3, exact_distance=3, mana_cost=1,
        max_uses_per_turn=1, straight_only=True, ignore_units=True,
    )
