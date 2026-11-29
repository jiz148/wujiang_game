"""R155 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.chainsaw_rose import (
    ChainsawRoseTrait, ChainsawStormSkill, StormSelfImmunityTrait, StormShiftSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r155",
        skills={
            "电锯风暴": ChainsawStormSkill,
            "风暴移动": StormShiftSkill,
        },
        traits={
            "不受到“电锯风暴”的影响": StormSelfImmunityTrait,
            "此单位在“电锯风暴”区域内不受到技能伤害，攻2次，普攻吸血（大）": ChainsawRoseTrait,
        },
    ))
