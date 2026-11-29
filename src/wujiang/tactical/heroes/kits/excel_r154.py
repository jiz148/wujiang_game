"""Exact source-row assembly for R154 giant dragon."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.giant_dragon import (
    DragonGuardRoarSkill, GiantFreeBreath, GiantProtectionTrait,
    GiantRegenerationSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r154",
        skills={"远程龙息": GiantFreeBreath, "龙吼": DragonGuardRoarSkill,
                "超强再生能力": GiantRegenerationSkill},
        traits={"此单位周围的己方单位每回合可以额外不费魔使用一次“保护”": GiantProtectionTrait},
        attributes={"footprint_width": 2, "footprint_height": 2},
    ))
