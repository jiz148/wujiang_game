"""Exact source-row assembly for R204 龙族三兄弟。矛星."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.spear_dragon import DragonRushSkill, SpearDragonRageSkill, StationaryRushTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r204",
        skills={"DRDUSH": DragonRushSkill, "龙怒": SpearDragonRageSkill},
        traits={"不移动的回合可以不费魔使用一次“DRDUSH”": StationaryRushTrait},
    ))
