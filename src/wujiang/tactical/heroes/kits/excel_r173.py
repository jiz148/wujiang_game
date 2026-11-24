"""R173 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.blazing_fire import (
    BlazeBreathSkill, BlazingChargeSkill, FireVortexSkill, SunnyManaTrait,
)
from wujiang.tactical.heroes.mechanics.sunny_weather import SkyFireSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r173",
        skills={
            "爆炎": BlazeBreathSkill,
            "天火": SkyFireSkill,
            "烈炎冲击": BlazingChargeSkill,
            "火焰漩涡": FireVortexSkill,
        },
        traits={
            "“烈日”天气下自然回魔": SunnyManaTrait,
        },
    ))
