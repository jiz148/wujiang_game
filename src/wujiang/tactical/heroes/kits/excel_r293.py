"""Exact source-fragment assembly for R293 Kamui."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.kamui import (
    KamuiBondTrait, KamuiClawSkill, KamuiHawkSkill, KamuiKillPointTrait,
    KamuiLetterSkill, KamuiYashaSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r293",
        skills={
            "熏风之来信": KamuiLetterSkill,
            "熏风之使者": KamuiHawkSkill,
            "夜叉": KamuiYashaSkill,
            "熏风之爪": KamuiClawSkill,
        },
        traits={"每破坏一个对方单位，此单位的魔力点+2": KamuiKillPointTrait},
        extra_trait_factories=(KamuiBondTrait,),
    ))
