"""Exact source-row assembly for R182 六武冢。火门."""

from wujiang.tactical.heroes.firegate import (
    FiregateBombWhip, FiregateChainBlast, FiregateClanTrait,
    FiregateDivineFire, FiregateFocusBlast, FiregateHeavyBomb,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r182",
        skills={
            "重磅炸弹": FiregateHeavyBomb,
            "炸弹鞭": FiregateBombWhip,
            "六武冢的神火": FiregateDivineFire,
            "六武冢的连锁爆破": FiregateChainBlast,
            "六武冢的集中爆破": FiregateFocusBlast,
        },
        traits={
            "此单位在”紫炎的霞城“天气中自然回魔，守+1，如果周围11*11‘之内有名字里带有“六武冢”“紫炎”的单位，魔+1，受到被破坏的伤害时，此单位可代替受到伤害": FiregateClanTrait,
        },
    ))
