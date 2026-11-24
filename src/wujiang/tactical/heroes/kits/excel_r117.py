"""Exact source-row assembly for R117 雷伊."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.element_hunter import RendingSkill
from wujiang.tactical.heroes.rei import (
    ReiCrossingResetTrait, ReiEvilGazeSkill, ReiKillerPowerSkill,
    ReiMurderStepSkill, ReiWhirlSkill, ReiWoundedPierceTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r117",
        skills={"回旋": ReiWhirlSkill, "邪恶视线": ReiEvilGazeSkill,
                "杀人鬼之力": ReiKillerPowerSkill, "杀人微步": ReiMurderStepSkill},
        skill_fragments={"￥撕裂": RendingSkill},
        traits={"穿过对方单位后重置“撕裂”": ReiCrossingResetTrait,
                "此单位对血量为1/2以下的单位普攻破魔": ReiWoundedPierceTrait},
    ))
