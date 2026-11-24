"""R083 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.dark_dragon_rider import (
    DragonRiderFollowupTrait, DragonRiderSplitSkill, EvilDragonCurseSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r083",
        skills={"分裂": DragonRiderSplitSkill, "恶龙诅咒": EvilDragonCurseSkill},
        traits={"攻击此单位召唤的召唤物或己方同名单位同回合攻击过的单位时普攻破魔":
                DragonRiderFollowupTrait},
    ))
