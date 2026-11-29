"""Exact source-row assembly for R285 毒蛇。响尾蛇."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.rattlesnake import (
    CounterFang, RattlesnakeManaTrade, RattlesnakeSkillReach,
    RattlesnakeSpray, SnakeAttackCadence,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r285",
        skills={"毒液喷射": RattlesnakeSpray, "反击的毒牙": CounterFang},
        traits={
            "此效果只能在己方回合开始时使用，将一个毒蛇计数点从此单位身上拿掉，回复1个魔": RattlesnakeManaTrade,
            "此单位技能对9*9范围内所有单位都可以施放": RattlesnakeSkillReach,
            "攻击次数+包括此单位的此单位周围单位上的毒蛇计数点次数": SnakeAttackCadence,
        },
    ))
