"""R141 exact source-fragment assembly."""

from wujiang.tactical.heroes.blue_bird import (
    BirdSixClonesSkill, FeatherChainSkill, ThornCannonSkill, ThornWeatherAnchorTrait,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r141",
        skill_fragments={
            "分身*6": BirdSixClonesSkill,
            "荆棘炮（2轮一次；3*6；给予伤害，并且将范围内的天气改为“荆棘”）": ThornCannonSkill,
            "羽毛锁链（2轮一次；没有伤害；破魔，被击中单位尽量直线移动到此单位周围）": FeatherChainSkill,
        },
        extra_trait_factories=(ThornWeatherAnchorTrait,),
    ))
