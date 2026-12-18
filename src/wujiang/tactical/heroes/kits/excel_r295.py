"""Exact source-row assembly for R295 败者的信徒。吉娜."""

from wujiang.tactical.heroes.gina import (
    GinaDefenseTrait, GinaMassesSkill, GinaMortalGiftSkill, GinaRescueTrait,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r295",
        skills={"凡人的施舍": GinaMortalGiftSkill, "人海战术": GinaMassesSkill},
        traits={
            "场上所有点数在2以下的己方武将被受到被破坏的伤害时将被瞬移到此单位周围并且恢复满状态": GinaRescueTrait,
            "此单位的守+此单位周围9*9内己方等级2以下武将的数量": GinaDefenseTrait,
        },
    ))
