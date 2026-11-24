"""Exact source-row kit for 地狱的银角."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hell_horns import HellSilverRebirthTrait, HellSilverRockSkill, HellSilverSpearSkill
from wujiang.tactical.heroes.mechanics.hell_core import HellPressureSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r108",
        skills={
            "魔压": HellPressureSkill,
            "魔枪": HellSilverSpearSkill,
            # The source parser splits the English possessive into ¥Hell's / Rock.
            "Hell's": HellSilverRockSkill,
        },
        traits={
            "此单位被技能破坏后，下个对方回合结束时以魔0的状态召唤到任意单位的周围": HellSilverRebirthTrait,
        },
        extra_skill_factories=(lambda: HellPressureSkill(free=True),
                               lambda: HellSilverSpearSkill(free=True)),
    ))
