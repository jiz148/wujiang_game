"""R288 exact source-fragment kit."""

from wujiang.tactical.heroes.anubis import GoldenCabinetSkill, SkySandstormSkill
from wujiang.tactical.heroes.common import DashMoveSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def _flyover() -> DashMoveSkill:
    return DashMoveSkill("fly_leap", "飞越", "费1魔，每本人轮一次，直线飞行恰好3格。",
                         max_distance=3, exact_distance=3, mana_cost=1,
                         max_uses_per_turn=1, straight_only=True, ignore_units=True)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r288",
        skills={"飞越": _flyover,
                "阿奴比斯的黄金柜": GoldenCabinetSkill,
                "天神的狂沙": SkySandstormSkill},
    ))
