"""Exact source-row assembly for R203 龙族三兄弟。锤星."""

from wujiang.tactical.heroes.hammer_dragon import (
    DragonSmashSkill, HammerAreaAttack, HammerDragonRoarSkill, StationarySmashTrait,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r203",
        skills={"DRSMASH": DragonSmashSkill, "龙吼": HammerDragonRoarSkill},
        traits={"攻击2次，攻击范围为2*2": HammerAreaAttack,
                "不移动的回合可以不费魔使用一次“DRSMASH”": StationarySmashTrait},
    ))
