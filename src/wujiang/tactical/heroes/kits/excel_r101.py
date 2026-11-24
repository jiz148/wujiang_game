"""Exact source-row assembly for R101 Hill Guardian."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hill_guardian import (
    HillCrossingTrait, HillDamageCellsTrait, HillGiantLeapSkill,
    HillGrowthTrait, HillLifestealTrait, HillRockfallSkill,
    HillRockWindSkill, HillUltimateResetTrait, LargeHardenSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r101",
        skills={"巨型飞跃": HillGiantLeapSkill, "硬化": LargeHardenSkill,
                "岩崩": HillRockfallSkill, "岩石风": HillRockWindSkill},
        traits={"在自己回合不攻击时攻+1，最高到6": HillGrowthTrait,
                "最高受到2格伤害": HillDamageCellsTrait,
                "普攻吸血": HillLifestealTrait,
                "破坏一个对方武将后大招重置": HillUltimateResetTrait,
                "可穿人，穿人造成此单位守的伤害": HillCrossingTrait},
        attributes={"footprint_width": 3, "footprint_height": 3,
                    "entry_footprint_width": 3, "entry_footprint_height": 3},
    ))
