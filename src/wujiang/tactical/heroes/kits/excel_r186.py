"""Exact source-row assembly for R186 装傻的负鼠."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.opossum import OpossumDeathSmile, OpossumMobility, OpossumSmileSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r186",
        skills={"弱者的微笑": OpossumSmileSkill},
        traits={
            "此单位的移动不会被无效化，此单位的速不会降低": OpossumMobility,
            "此单位被破坏时可以使用“弱者的微笑”": OpossumDeathSmile,
        },
    ))
