"""Exact row 211 assembly for 黄金之轮。吕村."""

from wujiang.tactical.heroes.golden_wheel_lucun import (
    SkySacrificeWall, SunFestival, SunWheelSummon, WheelDamageTransfer,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r211",
        skills={"祭天之盾": SkySacrificeWall, "日轮": SunWheelSummon,
                "太阳祭祀": SunFestival},
        traits={"此单位在己方“日轮”周围7*7内时伤害可以让日轮承受": WheelDamageTransfer},
    ))
