"""Exact source-row assembly for R241 地狱的军神。XILWA."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hell_warlord import (
    HellFeastSkill, WarlordOrbSkill, WarlordRebirthTrait,
)
from wujiang.tactical.heroes.mechanics.hell_core import HellPressureSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r241",
        skills={
            "魔动球": WarlordOrbSkill,
            "魔压": HellPressureSkill,
            "地狱界的盛会": HellFeastSkill,
        },
        traits={
            "此单位被己方单位的技能破坏后下个对方回合结束时以魔0的状态召唤到任意单位的周围，并且将周围7*7范围内一个单位移动7格，此效果对魔免单位无效": WarlordRebirthTrait,
        },
        extra_skill_factories=(
            lambda: WarlordOrbSkill(free=True),
            lambda: HellPressureSkill(free=True),
        ),
    ))
