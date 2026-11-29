"""Exact source-fragment assembly for R088 Backlight Moon Hunter."""

from wujiang.tactical.heroes.backlight_moon_hunter import (
    MoonBladeSlideSkill, MoonLockOnSkill, MoonMissileNeedleSkill,
    MoonSpikedShieldSkill, MoonTransformSkill,
)
from wujiang.tactical.heroes.f_warrior import FLargeManaDrainSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r088",
        skills={
            "导弹针": MoonMissileNeedleSkill,
            "利刃滑行": MoonBladeSlideSkill,
            "锁定": MoonLockOnSkill,
            "变形": MoonTransformSkill,
            "尖刺护盾": MoonSpikedShieldSkill,
        },
        skill_fragments={"吸魔（大）": FLargeManaDrainSkill},
    ))
