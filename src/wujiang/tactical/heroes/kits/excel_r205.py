"""Exact source-row assembly for R205 龙族三兄弟。魔星."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.magic_dragon import DragonMarkSkill, DragonPlushSkill, StationaryPlushTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r205",
        skills={"DRPLUSH": DragonPlushSkill, "龙纹": DragonMarkSkill},
        skill_fragments={"加魔": r.AddManaSkill},
        traits={"不移动的回合可以不费魔使用一次“DRPLUSH”": StationaryPlushTrait},
    ))
