"""Exact source-row assembly for R161 应龙."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.yinglong import (
    YinglongNoMove, YinglongRage, YinglongRageSkill, YinglongRemoteBreath, YinglongScaleNoiseSkill,
    YinglongStationaryBreath, YinglongTwinShot,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r161",
        skills={"远程龙息": YinglongRemoteBreath, "暴怒": YinglongRageSkill,
                "鳞片噪音": YinglongScaleNoiseSkill},
        traits={
            "攻击双方向": YinglongTwinShot,
            "不位移的回合可以不费魔使用2次远程龙息": YinglongStationaryBreath,
            "激活上个特性的回合不能位移": YinglongNoMove,
        },
        extra_trait_factories=(YinglongRage,),
    ))
